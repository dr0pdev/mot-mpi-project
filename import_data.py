#!/usr/bin/env python3
"""Deliverable 1: Standalone & MPI-parallel MOT CSV-to-SQLite data importer."""

from __future__ import annotations

import argparse
import glob
import os
import socket
import sys
import time
from typing import List, Optional, Tuple

from src.data_cleaner import CleaningStats, TestRow, VehicleRow, iter_csv_rows, parse_row
from src.database import MOTDatabase
from src.mpi_cluster import get_comm, shard_db_path


def discover_csv_files(data_dir: str) -> List[str]:
    """Discover CSV files in CWD first (per spec), then fallback directory."""
    cwd_files = sorted(glob.glob(os.path.join(".", "*.csv")))
    if data_dir == "." and cwd_files:
        return cwd_files
    if data_dir != ".":
        explicit_files = sorted(glob.glob(os.path.join(data_dir, "*.csv")))
        if explicit_files:
            return explicit_files
    data_sub = sorted(glob.glob(os.path.join(".", "data", "*.csv")))
    if data_sub:
        return data_sub
    return cwd_files


def import_csv_shard(
    csv_files: List[str],
    db_path: str,
    rank: int,
    world_size: int,
    row_limit: int = 1_000_000,
    batch_size: int = 10_000,
    keep_dirty: bool = False,
) -> Tuple[CleaningStats, float]:
    """Import assigned CSV shard into SQLite with 1,000-row progress updates."""
    t_start = time.perf_counter()
    stats = CleaningStats()
    file_sharding = len(csv_files) >= world_size and world_size > 1

    db = MOTDatabase(db_path, read_only=False)
    db.begin_bulk_load()

    vehicle_batch: List[VehicleRow] = []
    test_batch: List[TestRow] = []

    try:
        for file_idx, csv_path in enumerate(csv_files):
            if file_sharding and (file_idx % world_size) != rank:
                continue

            print(
                f"[Rank {rank} | {socket.gethostname()}] START file: {csv_path} "
                f"(limit={row_limit if row_limit > 0 else 'ALL'})",
                flush=True,
            )
            file_rows_processed = 0
            file_t0 = time.perf_counter()

            for raw_idx, raw_row in enumerate(iter_csv_rows(csv_path)):
                if row_limit > 0 and raw_idx >= row_limit:
                    break
                # If fewer CSV files than MPI nodes, shard rows round-robin across nodes
                if not file_sharding and world_size > 1 and (raw_idx % world_size) != rank:
                    continue

                parsed = parse_row(raw_row, stats=stats, keep_dirty=keep_dirty)
                file_rows_processed += 1

                if parsed is not None:
                    v_row, t_row = parsed
                    vehicle_batch.append(v_row)
                    test_batch.append(t_row)

                if file_rows_processed % 1000 == 0:
                    print(
                        f"[Rank {rank}] {os.path.basename(csv_path)}: "
                        f"{file_rows_processed:,} rows processed "
                        f"(valid={stats.rows_valid:,}, skipped={stats.skipped_malformed:,})",
                        flush=True,
                    )

                if len(test_batch) >= batch_size:
                    db.insert_batch(vehicle_batch, test_batch)
                    vehicle_batch.clear()
                    test_batch.clear()

            if test_batch or vehicle_batch:
                db.insert_batch(vehicle_batch, test_batch)
                vehicle_batch.clear()
                test_batch.clear()

            file_elapsed = time.perf_counter() - file_t0
            print(
                f"[Rank {rank} | {socket.gethostname()}] END file: {csv_path} — "
                f"{file_rows_processed:,} shard rows in {file_elapsed:.2f}s",
                flush=True,
            )

        print(f"[Rank {rank}] Building B-Tree indices and running ANALYZE...", flush=True)
        db.end_bulk_load()
        shard_stats = db.get_shard_stats()
    finally:
        db.close()

    total_elapsed = time.perf_counter() - t_start
    print(
        f"[Rank {rank}] DONE in {total_elapsed:.2f}s | "
        f"Vehicles={shard_stats['vehicle_count']:,} | Tests={shard_stats['test_count']:,} | "
        f"DB={db_path} ({shard_stats['db_size_mb']} MB)",
        flush=True,
    )
    return stats, total_elapsed


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="COMP 410 MOT CSV Data Importer (Standalone & MPI-Parallel)"
    )
    parser.add_argument(
        "--data-dir",
        default=".",
        help="Relative directory to scan for *.csv files (default: CWD, fallback ./data)",
    )
    parser.add_argument(
        "--db-dir",
        default="./db",
        help="Relative output directory for SQLite shard(s) (default: ./db)",
    )
    limit_group = parser.add_mutually_exclusive_group()
    limit_group.add_argument(
        "--limit",
        type=int,
        default=1_000_000,
        help="Max rows to read per CSV file (default: 1,000,000 per spec)",
    )
    limit_group.add_argument(
        "--dev",
        action="store_true",
        help="Development mode: stop after 100,000 rows per CSV file",
    )
    limit_group.add_argument(
        "--all",
        action="store_true",
        help="Full dataset mode: import all rows from every CSV file",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=10_000,
        help="Rows per SQLite transaction batch (default: 10,000)",
    )
    parser.add_argument(
        "--keep-dirty",
        action="store_true",
        help="Preserve negative mileage and future (>2021) first_use_date rows instead of nulling",
    )

    args = parser.parse_args(argv)
    row_limit = 100_000 if args.dev else (0 if args.all else max(0, args.limit))

    comm = get_comm()
    rank = comm.Get_rank()
    world_size = comm.Get_size()

    csv_files = discover_csv_files(args.data_dir)
    if not csv_files:
        if rank == 0:
            print(
                f"ERROR: No *.csv files found in '{args.data_dir}' or './data'. "
                "Place the downloaded 2021 MOT test results CSV files in ./ or ./data/.",
                file=sys.stderr,
            )
        return 1

    if rank == 0:
        print(
            f"=== MOT Data Importer (MPI world_size={world_size}, "
            f"files={len(csv_files)}, limit_per_file={row_limit or 'ALL'}) ===",
            flush=True,
        )

    db_path = shard_db_path(args.db_dir, rank)
    stats, elapsed = import_csv_shard(
        csv_files=csv_files,
        db_path=db_path,
        rank=rank,
        world_size=world_size,
        row_limit=row_limit,
        batch_size=args.batch_size,
        keep_dirty=args.keep_dirty,
    )

    summary = {
        "rank": rank,
        "hostname": socket.gethostname(),
        "elapsed_s": round(elapsed, 2),
        "rows_read": stats.rows_read,
        "rows_valid": stats.rows_valid,
        "skipped_malformed": stats.skipped_malformed,
        "sanitized_negative_mileage": stats.sanitized_negative_mileage,
        "sanitized_invalid_date": stats.sanitized_invalid_date,
    }
    all_summaries = comm.gather(summary, root=0)
    if rank == 0:
        total_read = sum(s["rows_read"] for s in all_summaries)
        total_valid = sum(s["rows_valid"] for s in all_summaries)
        total_skipped = sum(s["skipped_malformed"] for s in all_summaries)
        total_neg_mi = sum(s["sanitized_negative_mileage"] for s in all_summaries)
        total_bad_dt = sum(s["sanitized_invalid_date"] for s in all_summaries)
        print("\n=== Global Import Summary ===", flush=True)
        for s in sorted(all_summaries, key=lambda x: x["rank"]):
            print(
                f"  Rank {s['rank']} ({s['hostname']}): read={s['rows_read']:,}, "
                f"valid={s['rows_valid']:,}, time={s['elapsed_s']}s",
                flush=True,
            )
        print(
            f"  TOTAL: read={total_read:,}, valid={total_valid:,}, "
            f"skipped_malformed={total_skipped:,}, "
            f"sanitized_neg_mileage={total_neg_mi:,}, "
            f"sanitized_invalid_dates={total_bad_dt:,}",
            flush=True,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
