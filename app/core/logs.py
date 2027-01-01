"""One JSON object per log line, tagged with the run it belongs to."""
import json
import logging
from contextvars import ContextVar
from datetime import datetime, timezone

from app.graph import RUN_ID


REQUEST_ID: ContextVar[str] = ContextVar("request_id", default="-")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {"time": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
                 "level": record.levelname, "logger": record.name,
                 "run_id": RUN_ID.get(), "request_id": REQUEST_ID.get(),
                 "message": record.getMessage()}
        if record.exc_info and record.exc_info[0]:
            entry["error"] = record.exc_info[0].__name__  # the message may quote file rows
        return json.dumps(entry)


def setup():
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=logging.INFO, handlers=[handler])
