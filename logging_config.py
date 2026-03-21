"""Structured logging configuration using loguru."""
import sys
from pathlib import Path
from loguru import logger

from config import Config

# Remove default handler
logger.remove()

# Console output - concise format
logger.add(
    sys.stderr,
    format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan> - <level>{message}</level>",
    level="INFO",
    colorize=True,
)

# File output - detailed with rotation
LOG_DIR = Config.LOG_DIR
LOG_DIR.mkdir(parents=True, exist_ok=True)

logger.add(
    str(LOG_DIR / "app_{time:YYYY-MM-DD}.log"),
    rotation="10 MB",
    retention=f"{Config.MAX_LOG_FILES} days",
    format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {name}:{function}:{line} - {message}",
    level="DEBUG",
    encoding="utf-8",
)


def get_logger(name: str):
    """Get a named logger instance."""
    return logger.bind(name=name)
