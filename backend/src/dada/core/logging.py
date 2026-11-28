import logging
import sys

FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


class _BelowWarning(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return record.levelno < logging.WARNING


def setup_logging(level: int = logging.INFO) -> None:
    """INFO a stdout i WARNING o més a stderr: les plataformes (Railway) classifiquen la severitat pel flux de sortida."""
    formatter = logging.Formatter(FORMAT, datefmt="%H:%M:%S")
    out = logging.StreamHandler(sys.stdout)
    out.addFilter(_BelowWarning())
    err = logging.StreamHandler(sys.stderr)
    err.setLevel(logging.WARNING)
    for handler in (out, err):
        handler.setFormatter(formatter)
    logging.basicConfig(level=level, handlers=[out, err])
