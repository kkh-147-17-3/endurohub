from django.core.files.uploadedfile import UploadedFile
from PIL import Image

# MPO is how Pillow reports JPEGs from phones that embed a second frame.
IMAGE_EXTENSIONS = {'JPEG': '.jpg', 'MPO': '.jpg', 'PNG': '.png', 'GIF': '.gif', 'WEBP': '.webp'}


def image_extension(file: UploadedFile) -> str | None:
    """Return the extension for the file's actual image format, or None if it is not a supported image.

    The name and content type come from the client, so neither may decide how the file is stored.
    """
    try:
        file.seek(0)
        image = Image.open(file, formats=('JPEG', 'PNG', 'GIF', 'WEBP'))
        image_format = image.format or ''
        image.verify()
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        return None
    finally:
        file.seek(0)
    return IMAGE_EXTENSIONS.get(image_format)
