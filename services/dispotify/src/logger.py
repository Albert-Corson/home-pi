"""Logging configuration for Dispotify bot"""

import logging
import logging.handlers
import os
from pathlib import Path
from .config import Config


def setup_logger(name="dispotify"):
    """
    Setup logging with console output and file rotation.

    Console output integrates with systemd journal.
    File rotation prevents disk fill on Raspberry Pi.

    Args:
        name: Logger name (default: "dispotify")

    Returns:
        logging.Logger: Configured logger instance
    """
    logger = logging.getLogger(name)
    logger.setLevel(getattr(logging, Config.LOG_LEVEL.upper()))

    # Prevent duplicate handlers if called multiple times
    if logger.handlers:
        return logger

    # Create formatter
    formatter = logging.Formatter(
        "[%(asctime)s] %(levelname)s - %(message)s", datefmt="%Y-%m-%d %H:%M:%S"
    )

    # Console handler (for systemd journal)
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    # File handler with rotation (10MB max, 3 backups)
    # Only add if logs directory exists (won't exist during testing)
    logs_dir = Path("logs")
    if logs_dir.exists() or os.environ.get("CREATE_LOGS_DIR"):
        logs_dir.mkdir(exist_ok=True)
        file_handler = logging.handlers.RotatingFileHandler(
            logs_dir / "dispotify.log",
            maxBytes=10 * 1024 * 1024,  # 10MB
            backupCount=3,
        )
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    return logger
