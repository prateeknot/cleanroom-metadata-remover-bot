"""Shared constants that are not runtime-configurable."""

from __future__ import annotations

from bot import __product__, __version__

BRAND = "CLEANROOM"
PRODUCT = __product__
VERSION = __version__

# Formats the inspector can read and the cleaner can rebuild.
INSPECTABLE_FORMATS = ("JPEG", "PNG", "WEBP", "GIF", "BMP", "TIFF")

IMAGE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff",
}
CLEANABLE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
ZIP_EXTENSIONS = {".zip"}

IMAGE_MIME_TYPES = {
    "image/jpeg", "image/jpg", "image/png", "image/webp", "image/gif",
    "image/bmp", "image/x-ms-bmp", "image/tiff",
}
ZIP_MIME_TYPES = {"application/zip", "application/x-zip-compressed", "multipart/x-zip"}

FORMAT_EXTENSIONS = {
    "JPEG": ".jpg",
    "PNG": ".png",
    "WEBP": ".webp",
    "GIF": ".gif",
    "BMP": ".bmp",
    "TIFF": ".tiff",
}
FORMAT_MIME = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
    "GIF": "image/gif",
    "BMP": "image/bmp",
    "TIFF": "image/tiff",
}

# Callback-data namespaces (Telegram caps callback_data at 64 bytes).
CB_MENU = "menu"
CB_SET = "set"
CB_FORGET = "forget"
CB_NOOP = "noop"

# Pending-action keys stored in context.user_data.
PENDING_KEY = "pending_action"
PENDING_DEFAULT = "clean"

# Files inside the batch archive.
ZIP_CLEANED_DIR = "cleaned"
ZIP_REPORT_DIR = "report"
MANIFEST_NAME = "manifest.json"
HTML_REPORT_NAME = "report.html"

# Hard cap from the Bot API docs: getFile download is limited to 20 MB.
TELEGRAM_DOWNLOAD_LIMIT = 20 * 1024 * 1024
TELEGRAM_DOCUMENT_UPLOAD_LIMIT = 50 * 1024 * 1024
TELEGRAM_CAPTION_LIMIT = 1024
TELEGRAM_TEXT_LIMIT = 4096
