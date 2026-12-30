"""Фотографии, которые присылают люди."""
import io
import warnings

from django.core.files.base import ContentFile
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

register_heif_opener()  # фото с iPhone (HEIC), браузеры их не показывают

PHOTO_MAX_SIDE = 2000


def to_jpeg(upload, max_side=PHOTO_MAX_SIDE):
    """Любое фото, включая HEIC, превращаем в обычный JPEG: ровный, без геометки, разумного размера.

    ValueError, если это не фото.
    """
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            image = Image.open(upload)
            image.draft("RGB", (max_side, max_side))  # большой JPEG сразу читаем уменьшенным
            profile = image.info.get("icc_profile")
            image = ImageOps.exif_transpose(image)
            image.thumbnail((max_side, max_side))
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise ValueError("Не получилось открыть фото") from error

    if image.mode != "RGB":
        # Прозрачный фон в JPEG стал бы чёрным
        rgba = image.convert("RGBA")
        image = Image.new("RGB", rgba.size, "white")
        image.paste(rgba, mask=rgba.getchannel("A"))
        profile = None
    out = io.BytesIO()
    image.save(out, "JPEG", quality=88, icc_profile=profile, exif=b"")
    return ContentFile(out.getvalue(), name="photo.jpg")
