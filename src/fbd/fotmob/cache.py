"""On-disk raw-payload cache + a tiny in-memory LRU.

The disk cache is the debugging breadcrumb the plan calls for: every fetch
writes the raw JSON to data/raw/fotmob/<UTC timestamp>/<method>__<params>.json.
The memory cache avoids refetching the same (method, params) within a run.
"""

from __future__ import annotations

import json
import logging
import re
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_MISS = object()


def _safe(v: Any) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", str(v))


class DiskCache:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def save(self, method: str, params: dict[str, Any], payload: Any) -> Path:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        safe = "_".join(f"{k}-{_safe(v)}" for k, v in sorted(params.items())) or "default"
        path = self.root / stamp / f"{method}__{safe}.json"
        try:
            text = json.dumps(payload, ensure_ascii=False)
        except TypeError as exc:
            logger.warning(
                "skipping disk cache write for %s: payload not serializable: %s",
                method,
                exc,
            )
            return path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        logger.debug("cached %s -> %s", method, path)
        return path


class MemoryCache:
    def __init__(self, max_size: int = 64) -> None:
        self._data: OrderedDict[tuple, Any] = OrderedDict()
        self._max = max_size

    def get(self, key: tuple) -> Any:
        if key in self._data:
            self._data.move_to_end(key)
            return self._data[key]
        return _MISS

    def put(self, key: tuple, value: Any) -> None:
        self._data[key] = value
        self._data.move_to_end(key)
        while len(self._data) > self._max:
            self._data.popitem(last=False)