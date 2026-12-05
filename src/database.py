"""SQLite relational shard storage, bulk-load optimization, and indexed queries."""

from __future__ import annotations

import os
import sqlite3
import time
from typing import Any, Dict, List, Sequence, Tuple

from src.data_cleaner import TestRow, VehicleRow, normalize_text
from src.models import QueryCriteria

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS Vehicle (
    vehicle_id        INTEGER PRIMARY KEY,
    make              TEXT,
    model             TEXT,
    colour            TEXT,
    fuel_type         TEXT,
    cylinder_capacity INTEGER,
    first_use_date    TEXT
);

CREATE TABLE IF NOT EXISTS Test (
    test_id       INTEGER PRIMARY KEY,
    vehicle_id    INTEGER NOT NULL,
    test_type     TEXT,
    test_class    TEXT,
    test_date     TEXT,
    test_mileage  INTEGER,
    test_result   TEXT,
    postcode_area TEXT,
    FOREIGN KEY (vehicle_id) REFERENCES Vehicle(vehicle_id)
);
"""

INDEX_SQL = [
    "CREATE INDEX IF NOT EXISTS idx_vehicle_make_model ON Vehicle(make, model);",
    "CREATE INDEX IF NOT EXISTS idx_vehicle_first_use ON Vehicle(first_use_date);",
    "CREATE INDEX IF NOT EXISTS idx_test_vehicle_id ON Test(vehicle_id);",
    "CREATE INDEX IF NOT EXISTS idx_test_mileage ON Test(test_mileage);",
    "CREATE INDEX IF NOT EXISTS idx_test_result ON Test(test_result);",
]


class MOTDatabase:
    """Manages one local SQLite database shard following Figure 1 ER schema."""

    def __init__(self, db_path: str, read_only: bool = False) -> None:
        self.db_path = db_path
        self.read_only = read_only
        parent = os.path.dirname(db_path)
        if parent and not read_only:
            os.makedirs(parent, exist_ok=True)
        if read_only and os.path.exists(db_path):
            uri = f"file:{os.path.abspath(db_path)}?mode=ro"
            self.conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        else:
            self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        if not read_only:
            self.conn.executescript(SCHEMA_SQL)
            self.conn.commit()
        else:
            self.conn.execute("PRAGMA cache_size = -64000;")
            self.conn.execute("PRAGMA temp_store = MEMORY;")

    def close(self) -> None:
        if self.conn is not None:
            self.conn.close()
            self.conn = None  # type: ignore[assignment]

    def __enter__(self) -> "MOTDatabase":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def begin_bulk_load(self) -> None:
        """Apply SQLite write optimizations for high-throughput bulk CSV ingestion."""
        self.conn.execute("PRAGMA synchronous = OFF;")
        self.conn.execute("PRAGMA journal_mode = WAL;")
        self.conn.execute("PRAGMA temp_store = MEMORY;")
        self.conn.execute("PRAGMA cache_size = -128000;")

    def insert_batch(self, vehicles: Sequence[VehicleRow], tests: Sequence[TestRow]) -> None:
        """Insert a batch of Vehicle and Test rows in a single atomic transaction."""
        with self.conn:
            if vehicles:
                self.conn.executemany(
                    """
                    INSERT OR IGNORE INTO Vehicle (
                        vehicle_id, make, model, colour, fuel_type, cylinder_capacity, first_use_date
                    ) VALUES (?, ?, ?, ?, ?, ?, ?);
                    """,
                    vehicles,
                )
            if tests:
                self.conn.executemany(
                    """
                    INSERT OR IGNORE INTO Test (
                        test_id, vehicle_id, test_type, test_class, test_date,
                        test_mileage, test_result, postcode_area
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    tests,
                )

    def create_indexes(self) -> None:
        """Build B-Tree secondary indices after bulk loading completes."""
        for stmt in INDEX_SQL:
            self.conn.execute(stmt)
        self.conn.commit()

    def end_bulk_load(self) -> None:
        """Finalize bulk load: build indices, gather planner stats, restore safe sync."""
        self.create_indexes()
        self.conn.execute("ANALYZE;")
        self.conn.execute("PRAGMA synchronous = NORMAL;")
        self.conn.commit()

    def get_shard_stats(self) -> Dict[str, Any]:
        """Return row counts and file size in MB for this local shard."""
        vehicle_count = self.conn.execute("SELECT COUNT(*) FROM Vehicle;").fetchone()[0]
        test_count = self.conn.execute("SELECT COUNT(*) FROM Test;").fetchone()[0]
        size_bytes = os.path.getsize(self.db_path) if os.path.exists(self.db_path) else 0
        return {
            "vehicle_count": int(vehicle_count),
            "test_count": int(test_count),
            "db_size_mb": round(size_bytes / (1024.0 * 1024.0), 2),
        }

    @staticmethod
    def _build_search_where(criteria: QueryCriteria) -> Tuple[str, List[Any]]:
        clauses: List[str] = []
        params: List[Any] = []

        make = normalize_text(criteria.make)
        model = normalize_text(criteria.model)

        if make:
            if criteria.exact_match:
                clauses.append("v.make = ?")
                params.append(make)
            else:
                clauses.append("v.make LIKE ?")
                params.append(f"%{make}%")

        if model:
            if criteria.exact_match:
                clauses.append("v.model = ?")
                params.append(model)
            else:
                clauses.append("v.model LIKE ?")
                params.append(f"%{model}%")

        if criteria.first_use_year is not None:
            year = int(criteria.first_use_year)
            # Index-friendly range predicate on ISO-8601 TEXT column
            clauses.append("v.first_use_date >= ? AND v.first_use_date < ?")
            params.append(f"{year:04d}-01-01")
            params.append(f"{year + 1:04d}-01-01")

        if criteria.min_mileage is not None:
            clauses.append("t.test_mileage >= ?")
            params.append(int(criteria.min_mileage))

        if criteria.max_mileage is not None:
            op = "<" if criteria.max_mileage_strict else "<="
            clauses.append(f"t.test_mileage {op} ?")
            params.append(int(criteria.max_mileage))

        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        return where_sql, params

    def search_tests(self, criteria: QueryCriteria) -> Tuple[List[Dict[str, Any]], int, float]:
        """Execute indexed search query on local shard, returning (rows, total_matches, ms)."""
        t0 = time.perf_counter()
        where_sql, params = self._build_search_where(criteria)
        limit = max(1, int(criteria.limit))

        count_sql = f"""
            SELECT COUNT(*)
            FROM Test t
            INNER JOIN Vehicle v ON t.vehicle_id = v.vehicle_id
            {where_sql};
        """
        total_matches = int(self.conn.execute(count_sql, params).fetchone()[0])

        rows: List[Dict[str, Any]] = []
        if total_matches > 0:
            select_sql = f"""
                SELECT
                    t.test_id,
                    t.vehicle_id,
                    t.test_date,
                    t.test_class,
                    t.test_type,
                    t.test_result,
                    t.test_mileage,
                    t.postcode_area,
                    v.make,
                    v.model,
                    v.colour,
                    v.fuel_type,
                    v.cylinder_capacity,
                    v.first_use_date
                FROM Test t
                INNER JOIN Vehicle v ON t.vehicle_id = v.vehicle_id
                {where_sql}
                ORDER BY t.test_id ASC
                LIMIT ?;
            """
            cursor = self.conn.execute(select_sql, [*params, limit])
            rows = [dict(r) for r in cursor.fetchall()]

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return rows, total_matches, elapsed_ms

    def compute_local_pass_rate_partials(
        self, make: str, model: str, mode: str
    ) -> Tuple[Dict[int, List[int]], float]:
        """Aggregate local (P, PRS, F, total) counts per age year or 10k-mile bucket."""
        t0 = time.perf_counter()
        norm_make = normalize_text(make)
        norm_model = normalize_text(model)
        if not norm_make or not norm_model:
            return {}, 0.0

        if mode == "age":
            sql = """
                SELECT
                    (CAST(substr(t.test_date, 1, 4) AS INTEGER) -
                     CAST(substr(v.first_use_date, 1, 4) AS INTEGER)) AS bucket,
                    SUM(CASE WHEN t.test_result = 'P' THEN 1 ELSE 0 END) AS p_cnt,
                    SUM(CASE WHEN t.test_result = 'PRS' THEN 1 ELSE 0 END) AS prs_cnt,
                    SUM(CASE WHEN t.test_result = 'F' THEN 1 ELSE 0 END) AS f_cnt,
                    COUNT(*) AS total_cnt
                FROM Test t
                INNER JOIN Vehicle v ON t.vehicle_id = v.vehicle_id
                WHERE v.make = ?
                  AND v.model = ?
                  AND t.test_date IS NOT NULL
                  AND v.first_use_date IS NOT NULL
                  AND t.test_result IN ('P', 'PRS', 'F')
                  AND (CAST(substr(t.test_date, 1, 4) AS INTEGER) -
                       CAST(substr(v.first_use_date, 1, 4) AS INTEGER)) BETWEEN 0 AND 60
                GROUP BY bucket
                ORDER BY bucket ASC;
            """
        elif mode == "mileage":
            sql = """
                SELECT
                    (t.test_mileage / 10000) * 10000 AS bucket,
                    SUM(CASE WHEN t.test_result = 'P' THEN 1 ELSE 0 END) AS p_cnt,
                    SUM(CASE WHEN t.test_result = 'PRS' THEN 1 ELSE 0 END) AS prs_cnt,
                    SUM(CASE WHEN t.test_result = 'F' THEN 1 ELSE 0 END) AS f_cnt,
                    COUNT(*) AS total_cnt
                FROM Test t
                INNER JOIN Vehicle v ON t.vehicle_id = v.vehicle_id
                WHERE v.make = ?
                  AND v.model = ?
                  AND t.test_mileage IS NOT NULL
                  AND t.test_mileage BETWEEN 0 AND 500000
                  AND t.test_result IN ('P', 'PRS', 'F')
                GROUP BY bucket
                ORDER BY bucket ASC;
            """
        else:
            raise ValueError(f"Unsupported analytics mode: {mode}")

        partials: Dict[int, List[int]] = {}
        for row in self.conn.execute(sql, (norm_make, norm_model)).fetchall():
            bucket = int(row["bucket"])
            partials[bucket] = [
                int(row["p_cnt"]),
                int(row["prs_cnt"]),
                int(row["f_cnt"]),
                int(row["total_cnt"]),
            ]

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return partials, elapsed_ms
