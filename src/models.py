"""OOP domain models, MPI response envelopes, and LRU/Pickle query cache."""

from __future__ import annotations

import json
import os
import pickle
from collections import OrderedDict
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class Vehicle:
    """Represents a row in the Vehicle table (Figure 1 ER schema)."""

    vehicle_id: int
    make: str = ""
    model: str = ""
    colour: str = ""
    fuel_type: str = ""
    cylinder_capacity: Optional[int] = None
    first_use_date: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Vehicle":
        return cls(
            vehicle_id=int(data["vehicle_id"]),
            make=str(data.get("make") or ""),
            model=str(data.get("model") or ""),
            colour=str(data.get("colour") or ""),
            fuel_type=str(data.get("fuel_type") or ""),
            cylinder_capacity=data.get("cylinder_capacity"),
            first_use_date=data.get("first_use_date"),
        )


@dataclass
class MOTTest:
    """Represents a row in the Test table joined optionally with Vehicle."""

    test_id: int
    vehicle_id: int
    test_type: str = ""
    test_class: str = ""
    test_date: Optional[str] = None
    test_mileage: Optional[int] = None
    test_result: str = ""
    postcode_area: str = ""
    vehicle: Optional[Vehicle] = None

    def to_flat_dict(self) -> Dict[str, Any]:
        """Return all 14 MOT fields in a single flat dictionary for display/MPI."""
        v = self.vehicle
        return {
            "test_id": self.test_id,
            "vehicle_id": self.vehicle_id,
            "test_date": self.test_date or "",
            "test_class": self.test_class or "",
            "test_type": self.test_type or "",
            "test_result": self.test_result or "",
            "test_mileage": self.test_mileage,
            "postcode_area": self.postcode_area or "",
            "make": v.make if v else "",
            "model": v.model if v else "",
            "colour": v.colour if v else "",
            "fuel_type": v.fuel_type if v else "",
            "cylinder_capacity": v.cylinder_capacity if v else None,
            "first_use_date": (v.first_use_date or "") if v else "",
        }

    @classmethod
    def from_flat_dict(cls, data: Dict[str, Any]) -> "MOTTest":
        vehicle = Vehicle(
            vehicle_id=int(data["vehicle_id"]),
            make=str(data.get("make") or ""),
            model=str(data.get("model") or ""),
            colour=str(data.get("colour") or ""),
            fuel_type=str(data.get("fuel_type") or ""),
            cylinder_capacity=data.get("cylinder_capacity"),
            first_use_date=data.get("first_use_date") or None,
        )
        return cls(
            test_id=int(data["test_id"]),
            vehicle_id=int(data["vehicle_id"]),
            test_type=str(data.get("test_type") or ""),
            test_class=str(data.get("test_class") or ""),
            test_date=data.get("test_date") or None,
            test_mileage=data.get("test_mileage"),
            test_result=str(data.get("test_result") or ""),
            postcode_area=str(data.get("postcode_area") or ""),
            vehicle=vehicle,
        )


@dataclass
class QueryCriteria:
    """Filter specification for distributed MOT search queries."""

    make: Optional[str] = None
    model: Optional[str] = None
    first_use_year: Optional[int] = None
    min_mileage: Optional[int] = None
    max_mileage: Optional[int] = None
    max_mileage_strict: bool = False
    exact_match: bool = True
    limit: int = 500

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "QueryCriteria":
        return cls(
            make=data.get("make") or None,
            model=data.get("model") or None,
            first_use_year=data.get("first_use_year"),
            min_mileage=data.get("min_mileage"),
            max_mileage=data.get("max_mileage"),
            max_mileage_strict=bool(data.get("max_mileage_strict", False)),
            exact_match=bool(data.get("exact_match", True)),
            limit=int(data.get("limit", 500)),
        )

    def cache_key(self) -> str:
        return "SEARCH:" + json.dumps(self.to_dict(), sort_keys=True)


@dataclass
class NodeMetrics:
    """Per-MPI-node execution telemetry and shard inventory."""

    rank: int
    hostname: str
    ip: str
    elapsed_ms: float = 0.0
    row_count: int = 0
    vehicle_count: int = 0
    test_count: int = 0
    db_size_mb: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "NodeMetrics":
        return cls(**data)


@dataclass
class SearchResponse:
    """Aggregated distributed search response returned to GUI/CLI."""

    rows: List[Dict[str, Any]] = field(default_factory=list)
    total_matches: int = 0
    total_elapsed_ms: float = 0.0
    node_metrics: List[NodeMetrics] = field(default_factory=list)
    from_cache: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rows": self.rows,
            "total_matches": self.total_matches,
            "total_elapsed_ms": self.total_elapsed_ms,
            "node_metrics": [nm.to_dict() for nm in self.node_metrics],
            "from_cache": self.from_cache,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SearchResponse":
        return cls(
            rows=list(data.get("rows", [])),
            total_matches=int(data.get("total_matches", 0)),
            total_elapsed_ms=float(data.get("total_elapsed_ms", 0.0)),
            node_metrics=[NodeMetrics.from_dict(nm) for nm in data.get("node_metrics", [])],
            from_cache=bool(data.get("from_cache", False)),
        )


@dataclass
class AnalyticsResponse:
    """Aggregated distributed pass-rate analytics response."""

    make: str
    model: str
    mode: str  # "age" or "mileage"
    buckets: List[int] = field(default_factory=list)
    labels: List[str] = field(default_factory=list)
    pass_rates: List[float] = field(default_factory=list)
    strict_pass_rates: List[float] = field(default_factory=list)
    counts: List[int] = field(default_factory=list)
    total_tests: int = 0
    total_elapsed_ms: float = 0.0
    node_metrics: List[NodeMetrics] = field(default_factory=list)
    from_cache: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "make": self.make,
            "model": self.model,
            "mode": self.mode,
            "buckets": self.buckets,
            "labels": self.labels,
            "pass_rates": self.pass_rates,
            "strict_pass_rates": self.strict_pass_rates,
            "counts": self.counts,
            "total_tests": self.total_tests,
            "total_elapsed_ms": self.total_elapsed_ms,
            "node_metrics": [nm.to_dict() for nm in self.node_metrics],
            "from_cache": self.from_cache,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AnalyticsResponse":
        return cls(
            make=str(data.get("make", "")),
            model=str(data.get("model", "")),
            mode=str(data.get("mode", "age")),
            buckets=list(data.get("buckets", [])),
            labels=list(data.get("labels", [])),
            pass_rates=list(data.get("pass_rates", [])),
            strict_pass_rates=list(data.get("strict_pass_rates", [])),
            counts=list(data.get("counts", [])),
            total_tests=int(data.get("total_tests", 0)),
            total_elapsed_ms=float(data.get("total_elapsed_ms", 0.0)),
            node_metrics=[NodeMetrics.from_dict(nm) for nm in data.get("node_metrics", [])],
            from_cache=bool(data.get("from_cache", False)),
        )


class LRUCache:
    """In-memory LRU cache backed by OrderedDict with optional pickle persistence."""

    def __init__(self, max_size: int = 128, cache_path: Optional[str] = None) -> None:
        self.max_size = max(1, max_size)
        self.cache_path = cache_path
        self._store: OrderedDict[str, Any] = OrderedDict()
        if self.cache_path:
            self.load_pickle(self.cache_path)

    def get(self, key: str) -> Optional[Any]:
        if key not in self._store:
            return None
        self._store.move_to_end(key)
        return self._store[key]

    def put(self, key: str, value: Any) -> None:
        if key in self._store:
            self._store.move_to_end(key)
        self._store[key] = value
        while len(self._store) > self.max_size:
            self._store.popitem(last=False)

    def clear(self) -> None:
        self._store.clear()

    def __len__(self) -> int:
        return len(self._store)

    def save_pickle(self, path: Optional[str] = None) -> None:
        target = path or self.cache_path
        if not target:
            return
        parent = os.path.dirname(target)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(target, "wb") as fh:
            pickle.dump(self._store, fh, protocol=pickle.HIGHEST_PROTOCOL)

    def load_pickle(self, path: Optional[str] = None) -> bool:
        target = path or self.cache_path
        if not target or not os.path.exists(target):
            return False
        try:
            with open(target, "rb") as fh:
                loaded = pickle.load(fh)
            if isinstance(loaded, OrderedDict):
                self._store = loaded
                while len(self._store) > self.max_size:
                    self._store.popitem(last=False)
                return True
        except Exception:
            self._store.clear()
        return False
