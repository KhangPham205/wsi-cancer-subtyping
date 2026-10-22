"""Thread-safe in-memory caches for explainability renders (Phase 10, D-10, D-17).

The FastAPI app serves requests from a thread pool, so every cache here guards each operation with a
``threading.Lock``. Cached renders are immutable ``bytes`` (and read-only thumbnails), so concurrent readers
get identical bodies. The cache keys (inference_id, kind, params, ``HEATMAP_RENDERER_VERSION``, D-12) are built by
the services only after request validation, so a caller cannot grow the cache with arbitrary keys.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Callable, Hashable
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

from app.core.config import Settings

V = TypeVar("V")

#: Default object-cache capacity of the attention and manifest caches (D-10).
OBJECT_CACHE_ENTRIES = 8


def _bytes_len(value: Any) -> int:
    return len(value)


def _ndarray_nbytes(value: Any) -> int:
    return int(value.nbytes)


class ByteLRU(Generic[V]):
    """Least-recently-used cache bounded by the summed ``sizeof`` of its values.

    A value larger than ``max_bytes`` is refused (``put`` returns ``False``) instead of evicting everything, so one
    oversize render cannot flush the cache or exceed the budget.
    """

    def __init__(self, max_bytes: int, sizeof: Callable[[V], int] = _bytes_len) -> None:
        self.max_bytes = max(int(max_bytes), 0)
        self._sizeof = sizeof
        self._items: OrderedDict[Hashable, tuple[V, int]] = OrderedDict()
        self._total = 0
        self._lock = threading.Lock()

    def get(self, key: Hashable) -> V | None:
        with self._lock:
            entry = self._items.get(key)
            if entry is None:
                return None
            self._items.move_to_end(key)
            return entry[0]

    def put(self, key: Hashable, value: V) -> bool:
        size = int(self._sizeof(value))
        with self._lock:
            old = self._items.pop(key, None)
            if old is not None:
                self._total -= old[1]
            if size > self.max_bytes:
                return False
            self._items[key] = (value, size)
            self._total += size
            while self._total > self.max_bytes and self._items:
                _, (_, evicted) = self._items.popitem(last=False)
                self._total -= evicted
            return True

    @property
    def total_bytes(self) -> int:
        with self._lock:
            return self._total

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)


class ObjectLRU(Generic[V]):
    """Least-recently-used cache bounded by entry count (for parsed attention and manifest objects)."""

    def __init__(self, max_entries: int) -> None:
        self.max_entries = max(int(max_entries), 1)
        self._items: OrderedDict[Hashable, V] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: Hashable) -> V | None:
        with self._lock:
            if key not in self._items:
                return None
            self._items.move_to_end(key)
            return self._items[key]

    def put(self, key: Hashable, value: V) -> None:
        with self._lock:
            self._items[key] = value
            self._items.move_to_end(key)
            while len(self._items) > self.max_entries:
                self._items.popitem(last=False)

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)


@dataclass(frozen=True)
class ExplainCaches:
    """The caches of the explainability services, sized from ``Settings.explain_cache_bytes`` (D-17)."""

    rendered: ByteLRU[bytes]
    thumbnails: ByteLRU[Any]
    attention: ObjectLRU[Any]
    manifests: ObjectLRU[Any]

    @classmethod
    def from_settings(cls, settings: Settings) -> ExplainCaches:
        budget = max(int(settings.explain_cache_bytes), 0)
        rendered_budget = budget * 3 // 4
        return cls(
            rendered=ByteLRU(rendered_budget),
            thumbnails=ByteLRU(budget - rendered_budget, sizeof=_ndarray_nbytes),
            attention=ObjectLRU(OBJECT_CACHE_ENTRIES),
            manifests=ObjectLRU(OBJECT_CACHE_ENTRIES),
        )
