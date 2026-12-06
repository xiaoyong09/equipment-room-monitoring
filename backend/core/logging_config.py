"""
Logging helpers for delivery deployments.
"""

import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path


_ACTIVE_SIGNATURE: tuple[str, str, int, int, bool] | None = None


class StructuredLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_application_logging(
    log_dir: str = "./logs",
    level: str = "INFO",
    max_mb: int = 10,
    backup_count: int = 10,
    structured: bool = False,
) -> Path:
    global _ACTIVE_SIGNATURE

    resolved_log_dir = Path(log_dir).resolve()
    normalized_level = str(level or "INFO").upper()
    normalized_max_mb = max(1, int(max_mb or 10))
    normalized_backup_count = max(1, int(backup_count or 10))
    normalized_structured = bool(structured)
    signature = (
        str(resolved_log_dir),
        normalized_level,
        normalized_max_mb,
        normalized_backup_count,
        normalized_structured,
    )

    if _ACTIVE_SIGNATURE == signature:
        return resolved_log_dir

    resolved_log_dir.mkdir(parents=True, exist_ok=True)

    formatter = StructuredLogFormatter() if normalized_structured else logging.Formatter(
        "%(asctime)s %(levelname)s [%(name)s] %(message)s"
    )

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)

    file_handler = RotatingFileHandler(
        resolved_log_dir / "application.log",
        maxBytes=normalized_max_mb * 1024 * 1024,
        backupCount=normalized_backup_count,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)

    logging.basicConfig(
        level=getattr(logging, normalized_level, logging.INFO),
        handlers=[console_handler, file_handler],
        force=True,
    )
    logging.captureWarnings(True)

    for logger_name in ("uvicorn", "uvicorn.access", "uvicorn.error"):
        logger = logging.getLogger(logger_name)
        logger.handlers.clear()
        logger.propagate = True

    _ACTIVE_SIGNATURE = signature
    return resolved_log_dir
