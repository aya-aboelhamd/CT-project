# file_utils.py — Owner: Member 4
# أدوات الملفات: SHA-256 + التحقق من الأسماء + المسارات الآمنة + قائمة الملفات.
# مفيش شبكة هنا خالص، فتتجرّب لوحدها من غير server أو client.
#
# مين بيستخدمه:
#   server.py        -> ensure_folders, is_valid_filename, is_valid_sha256,
#                       safe_path, sha256_of_file, list_server_files
#   file_transfer.py -> verify_hash
#   commands.py      -> list_server_files

import hashlib
import re
from pathlib import Path

from config import SERVER_FILES_DIR, DOWNLOADS_DIR, HASH_CHUNK_SIZE

# قواعد اسم الملف (من PROTOCOL.md): حروف إنجليزي وأرقام و . _ - ، من 1 لـ 100 حرف،
# ومايبدأش بنقطة. يعني ممنوع / و \ و .. ومسافات و |
FILENAME_RE = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]{0,99}")
SHA256_RE = re.compile(r"[0-9a-f]{64}")

# أسماء محجوزة في Windows (CON, NUL...) ممكن تعمل مشاكل لو اتحفظت كملفات
WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL"}
WINDOWS_RESERVED |= {f"COM{i}" for i in range(1, 10)}
WINDOWS_RESERVED |= {f"LPT{i}" for i in range(1, 10)}


def ensure_folders():
    """بتعمل server_files/ و downloads/ لو مش موجودين (Git مابيرفعش الفولدرات الفاضية)."""
    Path(SERVER_FILES_DIR).mkdir(parents=True, exist_ok=True)
    Path(DOWNLOADS_DIR).mkdir(parents=True, exist_ok=True)


# ---------- التحقق من المدخلات ----------
def is_valid_filename(name):
    """True لو الاسم مطابق لقواعد البروتوكول."""
    if not isinstance(name, str) or not FILENAME_RE.fullmatch(name):
        return False
    if name.lower().endswith(".part"):          # .part معناها ملف مؤقت أثناء النقل
        return False
    if name.endswith("."):                      # Windows بيشيل النقطة الأخيرة فيحصل لخبطة
        return False
    if name.split(".")[0].upper() in WINDOWS_RESERVED:
        return False
    return True


def is_valid_sha256(value):
    """True لو القيمة 64 حرف hex بحروف صغيرة."""
    return isinstance(value, str) and SHA256_RE.fullmatch(value) is not None


# ---------- المسارات الآمنة ----------
def safe_path(folder, name):
    """
    بترجّع المسار الكامل للملف جوه folder، أو ترفع ValueError لو الاسم مش آمن.
    حماية مضاعفة: (1) فحص الاسم بالـ whitelist (2) التأكد إن المسار النهائي جوه الفولدر.
    """
    if not is_valid_filename(name):
        raise ValueError("Invalid file name")
    base = Path(folder).resolve()
    target = (base / name).resolve()
    if target.parent != base:                   # يمسك أي محاولة هروب (حتى symlink)
        raise ValueError("Path is outside the allowed folder")
    return target


# ---------- SHA-256 ----------
def sha256_of_file(path, chunk_size=HASH_CHUNK_SIZE):
    """بتحسب SHA-256 للملف على أجزاء (من غير ما تحمّله كله في الذاكرة)."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def verify_hash(path, expected_hash):
    """
    بتحسب hash الملف المحفوظ وتقارنه بالمتوقع.
    بترجّع (match, actual) عشان نقدر نعرض الاتنين وقت الـ demo.
    """
    actual = sha256_of_file(path)
    return actual == str(expected_hash).lower(), actual


# ---------- قائمة الملفات ----------
def list_server_files(folder=None):
    """بترجّع [(name, size), ...] مرتبة بالاسم. بتتجاهل الملفات المؤقتة وأي اسم مش صالح."""
    folder = Path(folder) if folder is not None else Path(SERVER_FILES_DIR)
    if not folder.is_dir():
        return []
    files = []
    for item in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
        if item.is_file() and is_valid_filename(item.name):
            files.append((item.name, item.stat().st_size))
    return files