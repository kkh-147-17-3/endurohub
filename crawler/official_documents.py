"""Read bounded public race guides from memory, without office automation or external links."""

from collections.abc import Iterable, Iterator
from contextlib import closing
from io import BytesIO
from math import isfinite
import re
from struct import error as StructError, pack, unpack_from
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile
import zlib

from defusedxml import ElementTree
import olefile
from PIL import Image
import pypdfium2 as pdfium


_MAX_FILE = 8 * 1024 * 1024
_MAX_EXPANDED = 24 * 1024 * 1024
_MAX_TEXT = 28_000
_MAX_SECTIONS = 64
_MAX_IMAGES = 2

# Hancom also packages these empty macro templates in ordinary race guides.
# Compare only the exact shipped bytes. Never load a script or run an office application.
_HWPX_DEFAULTS = {
    'Scripts/headerScripts.js': 'var Documents = XHwpDocuments;\r\n'
                                'var Document = Documents.Active_XHwpDocument;\r\n'.encode('utf-16le'),
    'Scripts/sourceScripts.js': 'function OnDocument_New()\r\n{\r\n\t//todo : \r\n}\r\n'.encode('utf-16le'),
}


def _text(parts: Iterable[str]) -> str:
    lines = []
    length = 0
    for part in parts:
        line = part.strip()
        if not line:
            continue
        length += len(line) + bool(lines)
        if length > _MAX_TEXT:
            raise ValueError('대회요강 본문 판독 한도 초과')
        lines.append(line)
    return '\n'.join(lines)


def _image(body: bytes) -> bytes:
    # Pillow's header verification and pixel decoding catch different kinds of corruption.
    formats = ('JPEG', 'PNG', 'WEBP')
    with Image.open(BytesIO(body), formats=formats) as image:
        if image.width * image.height > 20_000_000 or getattr(image, 'is_animated', False):
            raise ValueError('대용량 또는 애니메이션 이미지')
        image.verify()
    with Image.open(BytesIO(body), formats=formats) as image:
        image.load()
    return body


def _pdf(body: bytes) -> tuple[str, tuple[bytes, ...]]:
    if not body.startswith(b'%PDF-') or b'%%EOF' not in body[-1024:]:
        raise ValueError('불완전한 PDF')
    texts, images = [], []
    with pdfium.PdfDocument(body) as doc:
        if (not 1 <= len(doc) <= 24 or pdfium.raw.FPDF_GetSecurityHandlerRevision(doc) != -1
                or pdfium.raw.FPDFDoc_GetJavaScriptActionCount(doc) or doc.count_attachments()):
            raise ValueError('PDF 페이지 한도 초과 또는 보호되거나 첨부물이 포함된 문서')
        for index in range(len(doc)):
            with closing(doc[index]) as page:
                width, height = page.get_size()
                if not all(isfinite(side) and 0 < side <= 14400 for side in (width, height)):
                    raise ValueError('비정상 PDF 용지 크기')
                with closing(page.get_textpage()) as layer:
                    if not 0 <= layer.count_chars() <= _MAX_TEXT:
                        raise ValueError('PDF 본문 판독 한도 초과')
                    text = layer.get_text_bounded(errors='strict').strip()
                texts.append(text)
                # A scanned guide can still have a short searchable header or page number.
                if len(text) >= 180 or (text and not any(page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE]))):
                    continue
                if not text and not any(page.get_objects()):
                    continue
                if len(images) >= _MAX_IMAGES:
                    raise ValueError('PDF 이미지 판독 페이지 한도 초과')
                scale = min(2.0, 1800 / max(width, height))
                with closing(page.render(scale=scale, may_draw_forms=False)) as bitmap, bitmap.to_pil() as image:
                    output = BytesIO()
                    image.save(output, format='PNG')
                    if output.tell() > _MAX_FILE:
                        raise ValueError('PDF 판독 이미지 크기 초과')
                    images.append(output.getvalue())
    return _text(texts), tuple(images)


def _sections(names: list[str], pattern: str) -> list[str]:
    numbered = sorted((int(match[1]), name) for name in names if (match := re.fullmatch(pattern, name)))
    if not 1 <= len(numbered) <= _MAX_SECTIONS or [n for n, _ in numbered] != list(range(len(numbered))):
        raise ValueError('문서 본문 구역 누락 또는 중복')
    return [name for _, name in numbered]


def _hwpx_text(body: bytes) -> Iterator[str]:
    if not body.startswith(b'PK\x03\x04'):
        raise ValueError('잘못된 HWPX 헤더')
    with ZipFile(BytesIO(body)) as archive:
        entries = archive.infolist()
        names = archive.namelist()
        if (len(entries) > 512 or len(set(names)) != len(names)
                or sum(entry.file_size for entry in entries) > _MAX_EXPANDED):
            raise ValueError('HWPX 압축 해제 한도 초과 또는 경로 중복')
        for entry in entries:
            if (entry.flag_bits & 1 or entry.compress_type not in (ZIP_DEFLATED, ZIP_STORED)
                    or entry.filename.startswith('/') or '\\' in entry.filename
                    or '..' in entry.filename.split('/')):
                raise ValueError('허용되지 않은 HWPX 구성')
            if entry.filename.lower().startswith('scripts/'):
                default = _HWPX_DEFAULTS.get(entry.filename)
                if not default or entry.file_size != len(default) or archive.read(entry) != default:
                    raise ValueError('사용자 스크립트가 포함된 HWPX')
        if 'mimetype' in names and archive.read('mimetype').strip() != b'application/hwp+zip':
            raise ValueError('HWPX 문서 형식 불일치')
        names = _sections(names, r'Contents/section([0-9]{1,3})\.xml')
        if 'META-INF/manifest.xml' in archive.namelist():
            names.insert(0, 'META-INF/manifest.xml')
        nodes = depth = 0
        for name in names:
            line = []
            with archive.open(name) as stream:
                for event, elem in ElementTree.iterparse(stream, events=('start', 'end'), forbid_dtd=True):
                    tag = elem.tag.rsplit('}', 1)[-1]
                    if event == 'start':
                        depth += 1
                        nodes += 1
                        if depth > 128 or nodes > 160_000 or tag in ('encryption-data', 'script'):
                            raise ValueError('HWPX 문서 구조 확인 필요')
                        continue
                    depth -= 1
                    if tag == 't' and name.startswith('Contents/'):
                        line.append(''.join(elem.itertext()))
                    elif tag == 'p' and line:
                        yield ''.join(line)
                        line.clear()
                    if tag in ('p', 't'):
                        elem.clear()
            if line:
                yield ''.join(line)


def _paragraph(record: bytes) -> str:
    if len(record) % 2:
        raise ValueError('HWP 문단 길이 오류')
    # Inline and extended HWP controls occupy eight UTF-16 code units, including their payload.
    pos = start = 0
    chunks = []
    while pos < len(record):
        code = unpack_from('<H', record, pos)[0]
        if code >= 32:
            pos += 2
            continue
        chunks.append(record[start:pos].decode('utf-16le'))
        chunks.append('\n' if code in (10, 13) else ' ')
        pos += 2 if code in (0, 10, 13, 24, 30, 31) else 16
        if pos > len(record):
            raise ValueError('HWP 제어문자 길이 오류')
        start = pos
    chunks.append(record[start:].decode('utf-16le'))
    return ''.join(chunks)


def _hwp_records(data: bytes) -> Iterator[str]:
    offset = 0
    records = 0
    while offset < len(data):
        records += 1
        if records > 160_000:
            raise ValueError('HWP 레코드 개수 초과')
        if len(data) - offset < 4:
            raise ValueError('HWP 레코드 헤더 누락')
        header = unpack_from('<I', data, offset)[0]
        offset += 4
        size = header >> 20
        if size == 0xFFF:
            if len(data) - offset < 4:
                raise ValueError('HWP 레코드 크기 누락')
            size = unpack_from('<I', data, offset)[0]
            offset += 4
        if size > len(data) - offset:
            raise ValueError('불완전한 HWP 레코드')
        if header & 0x3FF == 67:  # HWPTAG_PARA_TEXT
            if size > 256 * 1024:
                raise ValueError('HWP 문단 크기 초과')
            yield _paragraph(data[offset:offset + size])
        offset += size


def _hwp_text(body: bytes) -> Iterator[str]:
    with olefile.OleFileIO(BytesIO(body), raise_defects=olefile.DEFECT_INCORRECT) as doc:
        if doc.get_size('FileHeader') != 256:
            raise ValueError('HWP 헤더 크기 오류')
        header = doc.openstream('FileHeader').read()
        if header[:32].rstrip(b'\0') != b'HWP Document File' or header[35] != 5:
            raise ValueError('HWP 5 문서만 지원합니다.')
        flags = unpack_from('<I', header, 36)[0]
        # Reject password protection, distribution mode, scripts, DRM and certificate encryption.
        if flags & 0x051E:
            raise ValueError('보호되거나 스크립트가 포함된 HWP')
        names = ['/'.join(name) for name in doc.listdir()]
        if len(names) > 512 or any(name.startswith('ViewText/') for name in names):
            raise ValueError('허용되지 않은 HWP 구성')
        remaining = _MAX_EXPANDED
        for name in _sections(names, r'BodyText/Section([0-9]{1,3})'):
            size = doc.get_size(name)
            if not 0 < size <= _MAX_FILE:
                raise ValueError('HWP 구역 크기 초과')
            data = doc.openstream(name).read()
            if len(data) != size:
                raise ValueError('불완전한 HWP 구역')
            if flags & 1:
                decoder = zlib.decompressobj(-zlib.MAX_WBITS)
                data = decoder.decompress(data, remaining + 1)
                # Some HWP 5 writers append the standard gzip CRC32 and original byte count
                # to the raw DEFLATE stream. Accept only this exact, verified trailer.
                if (not decoder.eof or decoder.unconsumed_tail
                        or decoder.unused_data not in (b'', pack('<II', zlib.crc32(data), len(data)))):
                    raise ValueError('HWP 압축 구역 확인 필요')
            remaining -= len(data)
            if remaining < 0:
                raise ValueError('HWP 압축 해제 한도 초과')
            yield from _hwp_records(data)


def read_document(kind: str, body: bytes) -> tuple[str, tuple[bytes, ...]]:
    """Return official text and model-ready images, or fail the whole document for review."""
    if not isinstance(body, bytes) or not 0 < len(body) <= _MAX_FILE:
        raise ValueError('대회요강 파일 크기 확인 필요')
    try:
        if kind == 'image':
            return '', (_image(body),)
        if kind == 'pdf':
            text, images = _pdf(body)
        elif kind in ('hwp', 'hwpx'):
            text, images = _text(_hwp_text(body) if kind == 'hwp' else _hwpx_text(body)), ()
        else:
            raise ValueError('지원하지 않는 첨부파일 형식')
        if not text and not images:
            raise ValueError('판독 가능한 대회요강이 없습니다.')
        return text, images
    except (ValueError, OSError, RuntimeError, SyntaxError, BadZipFile, zlib.error,
            Image.DecompressionBombError, LookupError, EOFError, TypeError, StructError, OverflowError) as exc:
        raise ValueError('대회요강 파일의 형식 또는 판독 한도 확인 필요') from exc
