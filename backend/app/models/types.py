import json
from typing import Any

from sqlalchemy.types import Text, TypeDecorator


class JSONText(TypeDecorator):
    """
    JSON stored as TEXT (SQLite-friendly). Accepts dicts/lists/scalars on write and returns
    parsed Python values on read. Already-serialized strings are stored verbatim.
    """

    impl = Text
    cache_ok = True

    def __init__(self, empty: Any = None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._empty = empty

    def _empty_value(self):
        if isinstance(self._empty, (dict, list)):
            return type(self._empty)()
        return self._empty

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, str):
            return value
        return json.dumps(value, default=str)

    def process_result_value(self, value, dialect):
        if value is None or value == "":
            return self._empty_value()
        try:
            return json.loads(value)
        except (TypeError, ValueError):
            return self._empty_value()
