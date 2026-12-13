"""Small in-memory guide fixtures, including a real OLE mini-stream and a mixed PDF."""

from io import BytesIO
from struct import pack, pack_into
import unittest
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile
import zlib

from PIL import Image

from crawler.official_documents import read_document


def _pdf(*pages: bytes) -> bytes:
    objects = [
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Count %d /Kids [' % len(pages)
        + b' '.join(b'%d 0 R' % (5 + i * 2) for i in range(len(pages))) + b'] >>',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
        b'<< /Type /XObject /Subtype /Image /Width 1 /Height 1 /BitsPerComponent 8 '
        b'/ColorSpace /DeviceRGB /Length 3 >>\nstream\n\x16\x78\xba\nendstream',
    ]
    for content in pages:
        objects.append(
            b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] '
            b'/Resources << /Font << /F1 3 0 R >> /XObject << /Im1 4 0 R >> >> '
            b'/Contents %d 0 R >>' % (len(objects) + 2)
        )
        objects.append(b'<< /Length %d >>\nstream\n' % len(content) + content + b'\nendstream')
    data = bytearray(b'%PDF-1.6\n')
    xref = bytearray(b'xref\n0 %d\n0000000000 65535 f \n' % (len(objects) + 1))
    for index, obj in enumerate(objects, 1):
        xref.extend(b'%010d 00000 n \n' % len(data))
        data.extend(b'%d 0 obj\n' % index + obj + b'\nendobj\n')
    return bytes(data + xref + b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n'
                 % (len(objects) + 1, len(data)))


def _hwpx(files: dict[str, str | bytes]) -> bytes:
    output = BytesIO()
    with ZipFile(output, 'w', compression=ZIP_DEFLATED) as archive:
        archive.writestr('mimetype', 'application/hwp+zip')
        for path, xml in files.items():
            archive.writestr(path, xml)
    return output.getvalue()


def _hwp(data: bytes, flags: int = 1, trailer: bytes = b'') -> bytes:
    # Four 512-byte sectors: allocation table, directory, mini FAT, mini stream.
    end, free = 0xFFFFFFFE, 0xFFFFFFFF
    if flags & 1:
        data = zlib.compress(data, wbits=-15) + trailer
    if not 0 < len(data) <= 256:
        raise ValueError('Fixture must fit in the mini stream')

    def directory(name: str, kind: int, *, child: int = free, left: int = free,
                  sector: int = 0, size: int = 0) -> bytes:
        label = (name + '\0').encode('utf-16le')
        return pack('<64sHBBIII36xIQ', label, len(label), kind, 1, left, free, child, sector, size)

    header = pack(
        '<8s16x5H6x9I109I', bytes.fromhex('d0cf11e0a1b11ae1'), 62, 3, 0xFFFE, 9, 6,
        0, 1, 1, 0, 4096, 2, 1, end, 0, 0, *([free] * 108),
    )
    fat = pack('<128I', 0xFFFFFFFD, end, end, end, *([free] * 124))
    entries = (
        directory('Root Entry', 5, child=1, sector=3, size=512)
        + directory('FileHeader', 2, left=2, size=256)
        + directory('BodyText', 1, child=3)
        + directory('Section0', 2, sector=4, size=len(data))
    )
    chain = [1, 2, 3, end, *range(5, 5 + (len(data) - 1) // 64), end]
    mini_fat = pack('<128I', *chain, *([free] * (128 - len(chain))))
    info = bytearray(256)
    pack_into('<32sII', info, 0, b'HWP Document File', 0x05000302, flags)
    return header + fat + entries + mini_fat + info + data.ljust(256, b'\0')


class OfficialDocumentTests(unittest.TestCase):
    def test_hwp_compressed_uncompressed_and_extended_records(self):
        text = '접수 기간'.encode('utf-16le') + pack('<H14s', 9, b'control') + '2027.04.03\r'.encode('utf-16le')
        second = '동호인 누구나'.encode('utf-16le')
        records = pack('<I', 66) + pack('<I', 67 | len(text) << 20) + text
        records += pack('<II', 67 | 0xFFF << 20, len(second)) + second
        for flags in (0, 1):
            with self.subTest(flags=flags):
                self.assertEqual(read_document('hwp', _hwp(records, flags)), ('접수 기간 2027.04.03\n동호인 누구나', ()))

    def test_hwp_optional_section_checksum_must_match(self):
        record = pack('<IH', 67 | 2 << 20, ord('한'))
        trailer = pack('<II', zlib.crc32(record), len(record))
        self.assertEqual(read_document('hwp', _hwp(record, trailer=trailer)), ('한', ()))
        for bad in (b'garbage', trailer[:-1], trailer[:4] + b'xxxx', b'xxxx' + trailer[4:]):
            with self.assertRaises(ValueError):
                read_document('hwp', _hwp(record, trailer=bad))

    def test_hwp_protection_broken_records_and_expansion_limit(self):
        record = pack('<IH', 67 | 2 << 20, ord('한'))
        for flags in (2, 4, 8, 16, 256, 1024):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                read_document('hwp', _hwp(record, flags))
        for data in (record[:-1], pack('<I', 67 | 0xFFF << 20), pack('<IH', 67 | 2 << 20, 9)):
            with self.assertRaises(ValueError):
                read_document('hwp', _hwp(data))
        with patch('crawler.official_documents._MAX_EXPANDED', 5), self.assertRaises(ValueError):
            read_document('hwp', _hwp(record))

    def test_hwpx_reads_only_section_text_in_numeric_order(self):
        section = '<sec xmlns:hp="urn:test"><hp:p><hp:run><hp:t>제주 </hp:t><hp:t>수영</hp:t></hp:run></hp:p></sec>'
        data = _hwpx({'Contents/section1.xml': section.replace('제주', '생활체육'),
                      'Contents/section0.xml': section, 'Preview/PrvText.txt': '작년 안내'})
        self.assertEqual(read_document('hwpx', data), ('제주 수영\n생활체육 수영', ()))

    def test_hwpx_accepts_only_unchanged_empty_hancom_macro_templates(self):
        files = {
            'Contents/section0.xml': '<sec><p><t>수영</t></p></sec>',
            'Scripts/headerScripts.js': 'var Documents = XHwpDocuments;\r\n'
                                        'var Document = Documents.Active_XHwpDocument;\r\n'.encode('utf-16le'),
            'Scripts/sourceScripts.js': 'function OnDocument_New()\r\n{\r\n\t//todo : \r\n}\r\n'.encode('utf-16le'),
        }
        self.assertEqual(read_document('hwpx', _hwpx(files)), ('수영', ()))
        for path, template in files.items():
            if isinstance(template, bytes):
                with self.assertRaises(ValueError):
                    read_document('hwpx', _hwpx({**files, path: b'x' + template[1:]}))

    def test_hwpx_no_entities_traversal_encrypted_or_incomplete_body(self):
        first = 'Contents/section0.xml'
        valid = '<sec><p><t>수영</t></p></sec>'
        for files in (
            {first: '<!DOCTYPE x [<!ENTITY a "local">]><sec><t>&a;</t></sec>'},
            {first: '<?xml version="1.0" encoding="unknown"?><sec/>'},
            {first: valid, '../outside': 'not extracted'}, {first: valid, 'Contents/section2.xml': valid},
            {first: valid, 'META-INF/manifest.xml': '<manifest><encryption-data/></manifest>'},
            {first: valid, 'Scripts/default.js': 'ignored'}, {first: '<sec></sec>'},
            {first: valid.replace('수영', '문' * 28001)}, {first: valid, 'Contents/section1.xml': '<bad'},
        ):
            with self.assertRaises(ValueError):
                read_document('hwpx', _hwpx(files))
        with patch('crawler.official_documents._MAX_EXPANDED', 20), self.assertRaises(ValueError):
            read_document('hwpx', _hwpx({first: valid}))

    def test_pdf_keeps_text_and_renders_scanned_page_even_with_a_header(self):
        title = b'BT /F1 13 Tf 10 175 Td (Open swim 2027) Tj ET'
        scan = b'q 180 0 0 120 10 10 cm /Im1 Do Q'
        text, images = read_document('pdf', _pdf(title, scan, title + b' ' + scan))
        self.assertEqual(text.count('Open swim 2027'), 2)
        self.assertEqual(len(images), 2)
        with Image.open(BytesIO(images[0])) as rendered:
            self.assertEqual(rendered.format, 'PNG')
            self.assertEqual(rendered.size, (400, 400))
            self.assertEqual(rendered.convert('RGB').getpixel((200, 200)), (22, 120, 186))

    def test_pdf_limits_fail_instead_of_omitting_pages(self):
        scan = b'q 180 0 0 120 10 10 cm /Im1 Do Q'
        for data in (_pdf(*([scan] * 3)), _pdf(*([b''] * 25)), _pdf(b''), _pdf(scan)[:-20]):
            with self.assertRaises(ValueError):
                read_document('pdf', data)

    def test_only_verified_static_supported_images(self):
        for kind in ('PNG', 'JPEG', 'WEBP'):
            output = BytesIO()
            Image.new('RGB', (12, 12), 'blue').save(output, format=kind)
            body = output.getvalue()
            self.assertEqual(read_document('image', body), ('', (body,)))
            with self.assertRaises(ValueError):
                read_document('image', body[:15])
        for kind in ('PNG', 'GIF'):
            output = BytesIO()
            Image.new('RGB', (4, 4), 'red').save(output, format=kind, save_all=True,
                                                  append_images=[Image.new('RGB', (4, 4), 'blue')])
            with self.assertRaises(ValueError):
                read_document('image', output.getvalue())

    def test_unsupported_empty_invalid_and_oversized(self):
        for kind in ('image', 'hwp', 'hwpx', 'pdf', 'unknown'):
            for body in (b'', b'<html>error</html>', b'X' * (8 * 1024 * 1024 + 1)):
                with self.assertRaises(ValueError):
                    read_document(kind, body)
