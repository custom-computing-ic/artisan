"""Artisan's console messages go through the standard 'artisan' logger (quiet by default)."""
import logging

logger = logging.getLogger("artisan")
logger.addHandler(logging.NullHandler())

_handler = None


def verbose(on=True):
    """Prints Artisan's progress messages (loading, cloning, committing) to stderr."""
    global _handler
    if on:
        if _handler is None:
            _handler = logging.StreamHandler()
            _handler.setFormatter(logging.Formatter("[artisan] %(message)s"))
            logger.addHandler(_handler)
        logger.setLevel(logging.INFO)
    else:
        if _handler is not None:
            logger.removeHandler(_handler)
            _handler = None
        logger.setLevel(logging.WARNING)
