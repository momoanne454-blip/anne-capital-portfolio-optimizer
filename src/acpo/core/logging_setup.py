"""Journalisation : fichier rotatif UTF-8 + console. Idempotent."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOGGER_NAME = "acpo"
_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
_HANDLER_TAG = "_acpo_handler"


def setup_logging(log_dir: Path, level: str = "INFO", *, console: bool = True,
                  max_bytes: int = 5 * 1024 * 1024, backup_count: int = 5) -> logging.Logger:
    """Configure le logger ``acpo`` (n'altère pas le logger racine)."""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(level)
    logger.propagate = False
    for h in list(logger.handlers):
        if getattr(h, _HANDLER_TAG, False):
            logger.removeHandler(h)
            h.close()

    formatter = logging.Formatter(_FORMAT)
    log_dir.mkdir(parents=True, exist_ok=True)
    fh = RotatingFileHandler(log_dir / "acpo.log", maxBytes=max_bytes,
                             backupCount=backup_count, encoding="utf-8")
    fh.setFormatter(formatter)
    setattr(fh, _HANDLER_TAG, True)
    logger.addHandler(fh)

    if console and sys.stderr is not None:  # pas de console dans l'exécutable fenêtré
        ch = logging.StreamHandler(sys.stderr)
        ch.setFormatter(formatter)
        setattr(ch, _HANDLER_TAG, True)
        logger.addHandler(ch)

    logging.captureWarnings(True)
    return logger


def install_excepthook(logger: logging.Logger | None = None) -> None:
    """Journalise toute exception non interceptée (utile pour l'exécutable fenêtré)."""
    lg = logger or logging.getLogger(LOGGER_NAME)
    previous = sys.excepthook

    def hook(exc_type, exc, tb):  # type: ignore[no-untyped-def]
        if not issubclass(exc_type, KeyboardInterrupt):
            lg.critical("Exception non interceptée", exc_info=(exc_type, exc, tb))
        previous(exc_type, exc, tb)

    sys.excepthook = hook
