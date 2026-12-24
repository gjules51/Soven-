"""SOVEN's logger for commerce, with every line redacted before it is written."""

import logging

from soven.commerce.redaction import redact_text
from soven.logger import get_logger


class RedactingFilter(logging.Filter):

    def filter(self, record):
        record.msg, record.args = redact_text(record.getMessage()), None
        if record.exc_info:
            # Formatters reuse exc_text when set, so the raw traceback
            # (whose message may hold a token) is never printed.
            record.exc_text = redact_text(
                logging.Formatter().formatException(record.exc_info))
        return True


def commerce_logger(area: str = "") -> logging.Logger:
    logger = get_logger("soven.commerce" + (f".{area}" if area else ""))
    if not any(isinstance(f, RedactingFilter) for f in logger.filters):
        logger.addFilter(RedactingFilter())
    return logger
