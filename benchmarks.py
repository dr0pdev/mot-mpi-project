#!/usr/bin/env python3
"""Run non-interactive MPI benchmarks across 1, 2, or 3 nodes and print Markdown table."""

from __future__ import annotations

import argparse
from src.mpi_cluster import ClusterCoordinator, ClusterWorker, get_comm


def main() -> int:
    parser = argparse.ArgumentParser(description="COMP 410 MPI Cluster Benchmark Runner")
    parser.add_argument("--db-dir", default="./db", help="Relative SQLite shard directory")
    args = parser.parse_args()

    comm = get_comm()
    rank = comm.Get_rank()
    if rank != 0:
        ClusterWorker(comm=comm, db_dir=args.db_dir).run_loop()
        return 0

    coordinator = ClusterCoordinator(comm=comm, db_dir=args.db_dir, cache_path=None)
    try:
        metrics = coordinator.ping()
        print(f"\n### MPI Benchmark Run (`world_size={len(metrics)}`)")
        for m in metrics:
            print(
                f"- **Rank {m.rank}** (`{m.hostname}`, `{m.ip}`): "
                f"{m.test_count:,} tests, {m.vehicle_count:,} vehicles ({m.db_size_mb:.2f} MB)"
            )

        rows = coordinator.run_benchmark()
        print("\n| Query / Workload | Nodes | Rank 0 Shard (ms) | Cluster Total (ms) | Total Matches |")
        print("| :--- | :---: | :---: | :---: | :---: |")
        for r in rows:
            print(
                f"| {r['benchmark']} | {r['world_size']} | "
                f"{r['rank0_shard_ms']:.2f} | {r['cluster_total_ms']:.2f} | {r['matches']:,} |"
            )
    finally:
        coordinator.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
