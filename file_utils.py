import hashlib
import os
import re
from pathlib import Path

from config import (
    SERVER_FILES_DIR,
    DOWNLOADS_DIR,
    LOG_FILE,
    HASH_CHUNK_SIZE,
)

FILENAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def ensure_folders():
    """إنشاء المجلدات الأساسية وملف اللوج إذا لم تكن موجودة."""
    SERVER_FILES_DIR.mkdir(parents=True, exist_ok=True)
    DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not LOG_FILE.exists():
        LOG_FILE.touch()


def is_valid_filename(name):
    """التحقق من أن اسم الملف آمن ولا يحتوي على مسارات أو رموز خطيرة."""
    if not isinstance(name, str) or not name:
        return False
    if name in (".", ".."):
        return False
    if "/" in name or "\\" in name or ".." in name:
        return False
    return bool(FILENAME_RE.fullmatch(name))


def is_valid_sha256(digest):
    """التحقق من أن قيمة SHA-256 مكونة من 64 حرف hex صغيرة."""
    if not isinstance(digest, str):
        return False
    return bool(SHA256_RE.fullmatch(digest.strip().lower()))


def safe_path(base_dir, filename):
    """إرجاع مسار آمن داخل base_dir ومنع الخروج عنه (Path Traversal)."""
    if not is_valid_filename(filename):
        raise ValueError("Invalid filename")

    base_resolved = Path(base_dir).resolve()
    target_resolved = (base_resolved / filename).resolve()

    if os.path.commonpath([str(base_resolved), str(target_resolved)]) != str(base_resolved):
        raise ValueError("Path escapes base directory")

    return target_resolved


def sha256_of_file(path):
    """حساب SHA-256 لملف على أجزاء (chunks) لتوفير الذاكرة مع الملفات الكبيرة."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(HASH_CHUNK_SIZE)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def verify_hash(path, expected_hash):
    """مقارنة SHA-256 الفعلي لملف بالقيمة المتوقعة."""
    actual = sha256_of_file(path)
    expected = (expected_hash or "").strip().lower()
    return actual == expected, actual


def list_server_files():
    """إرجاع قائمة بالملفات الموجودة داخل server_files مع حجم كل ملف بالبايت."""
    ensure_folders()
    result = []
    for entry in sorted(SERVER_FILES_DIR.iterdir(), key=lambda p: p.name.lower()):
        if entry.is_file():
            result.append((entry.name, entry.stat().st_size))
    return result