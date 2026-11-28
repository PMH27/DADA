import logging

from dada.core.logging import setup_logging


def test_info_goes_to_stdout_and_warnings_to_stderr(capsys):
    root = logging.getLogger()
    saved = root.handlers[:]
    root.handlers.clear()
    try:
        setup_logging()
        log = logging.getLogger("dada.test")
        log.info("missatge informatiu")
        log.warning("avís")
        out, err = capsys.readouterr()
        assert "missatge informatiu" in out and "avís" not in out
        assert "avís" in err and "missatge informatiu" not in err
    finally:
        root.handlers[:] = saved
