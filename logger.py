import logging
from config import LOG_FILE, ENCODING


def setup_logger(name: str = "ct_project", level: int = logging.INFO) -> logging.Logger:
    """إعداد logger يكتب على ملف server.log وعلى الشاشة بدون تكرار الـ handlers."""
    logger = logging.getLogger(name)
    logger.setLevel(level)
    logger.propagate = False

    if logger.handlers:
        return logger

    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = logging.FileHandler(LOG_FILE, encoding=ENCODING)
    file_handler.setLevel(level)
    file_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(level)
    console_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    return logger


_default_logger = setup_logger()


def log_info(message: str, *args) -> None:
    _default_logger.info(message, *args)


def log_warning(message: str, *args) -> None:
    _default_logger.warning(message, *args)


def log_error(message: str, *args) -> None:
    _default_logger.error(message, *args)