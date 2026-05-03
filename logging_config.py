import logging
import os
from typing import Optional


def setup_logging(level: str | int = "INFO", log_file: Optional[str] = None) -> None:
    """Configure root logging for the project.

    - `level` may be a logging level name or int. If `LOG_LEVEL` env var
      is set it takes precedence.
    - If `log_file` is provided, logs will be written to that file as well.
    """
    env_level = os.getenv("LOG_LEVEL")
    if env_level:
        level = env_level

    numeric_level = level if isinstance(level, int) else getattr(logging, str(level).upper(), logging.INFO)

    handlers = [logging.StreamHandler()]
    if log_file:
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))

    logging.basicConfig(
        level=numeric_level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
    )


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
