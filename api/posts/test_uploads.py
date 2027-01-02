import tempfile
from io import BytesIO
from pathlib import Path
from typing import Any

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image
from rest_framework.test import APITestCase

from posts.models import Post

INLINE_URL = '/api/v1/posts/upload-image/'
POSTS_URL = '/api/v1/posts/'
HTML = b'<!doctype html><script>alert(1)</script>'


def image_bytes(image_format: str) -> bytes:
    output = BytesIO()
    image = Image.new('RGB', (4, 4), 'red')
    extra: dict[str, Any] = {'save_all': True, 'append_images': [image.copy()]} if image_format == 'MPO' else {}
    image.save(output, image_format, **extra)
    return output.getvalue()


def upload(name: str, content: bytes, content_type: str = 'image/png') -> SimpleUploadedFile:
    return SimpleUploadedFile(name, content, content_type=content_type)


class PostImageUploadTests(APITestCase):
    def setUp(self) -> None:
        cache.clear()
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        self.media = Path(media.name)
        override = override_settings(MEDIA_ROOT=media.name)
        override.enable()
        self.addCleanup(override.disable)

    def stored(self) -> list[Path]:
        return [path for path in self.media.rglob('*') if path.is_file()]

    def body(self, *files: SimpleUploadedFile) -> dict[str, object]:
        return {'title': '제목', 'content': '<p>본문</p>', 'nickname': '글쓴이', 'password': 'pass1234',
                'images': list(files)}

    def test_inline_upload_rejects_files_that_only_claim_to_be_images(self) -> None:
        truncated = image_bytes('PNG')[:20]
        for name, content in (('page.html', HTML), ('photo.png', HTML), ('icon.svg', b'<svg onload="alert(1)"/>'),
                              ('broken.png', truncated)):
            with self.subTest(name=name):
                response = self.client.post(INLINE_URL, {'image': upload(name, content)}, format='multipart')
                self.assertEqual(response.status_code, 400)
                self.assertEqual(self.stored(), [])

    def test_inline_upload_names_the_file_after_its_actual_format(self) -> None:
        for name, image_format, extension in (('photo.html', 'PNG', '.png'), ('photo.png', 'JPEG', '.jpg'),
                                              ('photo.PNG', 'GIF', '.gif'), ('photo', 'WEBP', '.webp'),
                                              ('phone.jpg', 'MPO', '.jpg')):
            with self.subTest(name=name, image_format=image_format):
                content = image_bytes(image_format)
                response = self.client.post(INLINE_URL, {'image': upload(name, content)}, format='multipart')
                self.assertEqual(response.status_code, 201)
                url = response.json()['url']
                self.assertTrue(url.endswith(extension), url)
                self.assertEqual((self.media / url.removeprefix('/storage/')).read_bytes(), content)

    def test_post_attachments_reject_disguised_files_without_creating_a_post(self) -> None:
        files = (upload('ok.png', image_bytes('PNG')), upload('page.html', HTML))
        response = self.client.post(POSTS_URL, self.body(*files), format='multipart')
        self.assertEqual(response.status_code, 422)
        self.assertIn('images', response.json()['errors'])
        self.assertFalse(Post.objects.exists())
        self.assertEqual(self.stored(), [])

    def test_post_attachment_ignores_the_client_extension(self) -> None:
        name = 'x.png" onerror="alert(1)'
        response = self.client.post(POSTS_URL, self.body(upload(name, image_bytes('PNG'))), format='multipart')
        self.assertEqual(response.status_code, 201)
        post = Post.objects.get()
        assert post.images is not None
        self.assertRegex(post.images[0], rf'^posts/{post.pk}/[0-9a-f]{{12}}\.png$')
        self.assertTrue((self.media / post.images[0]).is_file())
