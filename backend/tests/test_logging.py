import logging

from fastapi.testclient import TestClient

from app.core.logging import LOG_FORMAT, UVICORN_LOGGERS, configure_logging
from app.main import app


class CollectingHandler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.records = []

    def emit(self, record):
        self.records.append(record)


def test_configure_logging_installs_one_console_handler():
    configure_logging()

    root = logging.getLogger()

    assert root.level == logging.INFO
    assert len(root.handlers) == 1
    assert root.handlers[0].formatter._fmt == LOG_FORMAT


def test_configure_logging_is_idempotent():
    configure_logging()
    first_handlers = list(logging.getLogger().handlers)

    configure_logging()
    second_handlers = list(logging.getLogger().handlers)

    assert len(first_handlers) == 1
    assert len(second_handlers) == 1
    assert second_handlers[0] is not first_handlers[0]


def test_uvicorn_loggers_use_console_handler_without_propagation():
    configure_logging()

    for name in UVICORN_LOGGERS:
        logger = logging.getLogger(name)

        assert logger.level == logging.INFO
        assert logger.propagate is False
        assert len(logger.handlers) == 1


def test_lifespan_logs_startup_and_shutdown():
    logger = logging.getLogger("app.main")
    handler = CollectingHandler()
    logger.addHandler(handler)

    try:
        with TestClient(app):
            pass
    finally:
        logger.removeHandler(handler)

    messages = [record.getMessage() for record in handler.records]

    assert any("starting" in message.lower() for message in messages)
    assert any("stopped" in message.lower() for message in messages)
