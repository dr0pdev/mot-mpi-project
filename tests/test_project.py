"""Comprehensive unit and integration tests for COMP 410 MOT Distributed Project."""

from __future__ import annotations

import os
import shutil
import tempfile
import threading
import unittest

from import_data import import_csv_shard
from scripts.generate_sample_csv import generate_dataset
from src.analytics import PassRateAnalyzer
from src.data_cleaner import CleaningStats, iter_csv_rows, parse_row
from src.database import MOTDatabase
from src.models import LRUCache, QueryCriteria
from src.mpi_cluster import ClusterBridgeServer, ClusterCoordinator, RemoteBridgeClient, _FallbackComm


class MOTProjectTestSuite(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.mkdtemp(prefix="mot_test_")
        self.csv_dir = os.path.join(self.tmp_dir, "csv")
        self.db_dir = os.path.join(self.tmp_dir, "db")
        self.cache_path = os.path.join(self.tmp_dir, "cache", "query_cache.pkl")
        self.csv_files = generate_dataset(self.csv_dir, rows_per_file=300, num_files=3)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_csv_quoted_commas_and_escaped_quotes(self) -> None:
        csv_path = os.path.join(self.csv_dir, "edge_cases.csv")
        with open(csv_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(
                "test_id,vehicle_id,test_date,test_class_id,test_type,test_result,"
                "test_mileage,postcode_area,make,model,colour,fuel_type,cylinder_capacity,first_use_date\n"
            )
            fh.write(
                '101,202,2021-05-12,4,NT,P,45000,E,"ROVER, MG","TF \\"LIMITED\\" EDITION",SILVER,PE,1796,2006-04-01\n'
            )
            fh.write(
                '102,203,2021-05-12,4,NT,P,-10,E,BMW,3   SERIES,BLACK,PE,1998,2055-01-01\n'
            )

        rows = list(iter_csv_rows(csv_path))
        self.assertEqual(len(rows), 2)
        stats = CleaningStats()
        parsed0 = parse_row(rows[0], stats=stats)
        self.assertIsNotNone(parsed0)
        v0, t0 = parsed0  # type: ignore[misc]
        self.assertEqual(v0[1], "ROVER, MG")
        self.assertEqual(v0[2], 'TF "LIMITED" EDITION')
        self.assertEqual(t0[3], "4")

        parsed1 = parse_row(rows[1], stats=stats, keep_dirty=False)
        self.assertIsNotNone(parsed1)
        v1, t1 = parsed1  # type: ignore[misc]
        self.assertEqual(v1[2], "3 SERIES")  # collapsed whitespace
        self.assertIsNone(t1[5])  # sanitized negative mileage
        self.assertIsNone(v1[6])  # sanitized 2055 future date
        self.assertEqual(stats.sanitized_negative_mileage, 1)
        self.assertEqual(stats.sanitized_invalid_date, 1)

    def test_import_schema_indexes_and_required_queries(self) -> None:
        db_path = os.path.join(self.db_dir, "mot_shard_rank0.db")
        stats, _elapsed = import_csv_shard(
            csv_files=self.csv_files,
            db_path=db_path,
            rank=0,
            world_size=1,
            row_limit=100_000,
            batch_size=100,
        )
        self.assertEqual(stats.skipped_malformed, 1)
        self.assertGreater(stats.rows_valid, 800)

        with MOTDatabase(db_path, read_only=True) as db:
            v_cols = [r["name"] for r in db.conn.execute("PRAGMA table_info(Vehicle);")]
            t_cols = [r["name"] for r in db.conn.execute("PRAGMA table_info(Test);")]
            self.assertEqual(
                v_cols,
                ["vehicle_id", "make", "model", "colour", "fuel_type", "cylinder_capacity", "first_use_date"],
            )
            self.assertEqual(
                t_cols,
                ["test_id", "vehicle_id", "test_type", "test_class", "test_date", "test_mileage", "test_result", "postcode_area"],
            )
            idx_names = {r["name"] for r in db.conn.execute("PRAGMA index_list(Vehicle);")} | {
                r["name"] for r in db.conn.execute("PRAGMA index_list(Test);")
            }
            self.assertIn("idx_vehicle_make_model", idx_names)
            self.assertIn("idx_vehicle_first_use", idx_names)
            self.assertIn("idx_test_mileage", idx_names)

            # All 6 required search queries
            rows, cnt, _ = db.search_tests(QueryCriteria(make="BMW", model="3 SERIES"))
            self.assertGreater(cnt, 0)
            self.assertEqual(len(rows[0]), 14)

            _r2, c2, _ = db.search_tests(QueryCriteria(make="FORD", model="FOCUS", first_use_year=2014))
            self.assertGreater(c2, 0)

            _r3, c3, _ = db.search_tests(QueryCriteria(make="VOLKSWAGEN", min_mileage=100000, max_mileage=120000))
            self.assertGreater(c3, 0)

            _r4, c4, _ = db.search_tests(QueryCriteria(first_use_year=2015, max_mileage=2000, max_mileage_strict=True))
            self.assertGreater(c4, 0)

            # Dirty values sanitized -> clean 0-result handling
            r5, c5, _ = db.search_tests(QueryCriteria(max_mileage=-1, max_mileage_strict=True))
            self.assertEqual(c5, 0)
            self.assertEqual(r5, [])

            r6, c6, _ = db.search_tests(QueryCriteria(first_use_year=2055))
            self.assertEqual(c6, 0)
            self.assertEqual(r6, [])

    def test_sharded_partial_aggregation_matches_single_db(self) -> None:
        # Import all 3 CSVs into one full DB
        full_db_path = os.path.join(self.db_dir, "full.db")
        import_csv_shard(self.csv_files, full_db_path, rank=0, world_size=1, batch_size=100)

        # Import same 3 CSVs across 3 disjoint shards
        partials_all = []
        for r in range(3):
            shard_path = os.path.join(self.db_dir, f"shard_{r}.db")
            import_csv_shard(self.csv_files, shard_path, rank=r, world_size=3, batch_size=100)
            with MOTDatabase(shard_path, read_only=True) as sdb:
                p, _ = sdb.compute_local_pass_rate_partials("PEUGEOT", "207", "age")
                partials_all.append(p)

        with MOTDatabase(full_db_path, read_only=True) as fdb:
            full_partials, _ = fdb.compute_local_pass_rate_partials("PEUGEOT", "207", "age")

        merged_resp = PassRateAnalyzer.merge_partials("PEUGEOT", "207", "age", partials_all)
        single_resp = PassRateAnalyzer.merge_partials("PEUGEOT", "207", "age", [full_partials])
        self.assertGreater(single_resp.total_tests, 0)
        self.assertEqual(merged_resp.total_tests, single_resp.total_tests)
        self.assertEqual(merged_resp.buckets, single_resp.buckets)
        self.assertEqual(merged_resp.pass_rates, single_resp.pass_rates)

    def test_lru_pickle_cache_and_tcp_bridge(self) -> None:
        # LRU + Pickle persistence
        cache = LRUCache(max_size=2, cache_path=self.cache_path)
        cache.put("k1", {"v": 1})
        cache.put("k2", {"v": 2})
        cache.get("k1")
        cache.put("k3", {"v": 3})  # evicts k2
        self.assertIsNone(cache.get("k2"))
        cache.save_pickle()
        reloaded = LRUCache(max_size=2, cache_path=self.cache_path)
        self.assertEqual(reloaded.get("k1"), {"v": 1})

        # Coordinator + TCP Bridge Server/Client roundtrip
        shard0 = os.path.join(self.db_dir, "mot_shard_rank0.db")
        import_csv_shard(self.csv_files, shard0, rank=0, world_size=1, batch_size=100)
        coord = ClusterCoordinator(comm=_FallbackComm(), db_dir=self.db_dir, cache_path=self.cache_path)
        bridge = ClusterBridgeServer(coordinator=coord, host="127.0.0.1", port=0)
        thread = threading.Thread(target=bridge.serve_forever, daemon=True)
        thread.start()
        port = 0
        for _ in range(200):
            if bridge._server_sock is not None:
                try:
                    port = bridge._server_sock.getsockname()[1]
                    if port > 0:
                        break
                except OSError:
                    pass
            threading.Event().wait(0.01)
        self.assertGreater(port, 0)

        client = RemoteBridgeClient(host="127.0.0.1", port=port)
        metrics = client.ping()
        self.assertEqual(len(metrics), 1)
        sr = client.search(QueryCriteria(make="BMW", model="3 SERIES"))
        self.assertGreater(sr.total_matches, 0)
        ar = client.analytics("FERRARI", "458", "mileage")
        self.assertGreater(ar.total_tests, 0)

        # Clean shutdown via bridge
        client._call({"op": "SHUTDOWN"})
        thread.join(timeout=3.0)


if __name__ == "__main__":
    unittest.main()
