#!/usr/bin/env python3
"""Deliverable 2: Distributed MOT Database & Visualization Application (Tkinter GUI + CLI)."""

from __future__ import annotations

import argparse
import os
import sys
from typing import Any, List, Optional

from src.analytics import PassRateAnalyzer
from src.models import QueryCriteria
from src.mpi_cluster import (
    ClusterBridgeServer,
    ClusterCoordinator,
    ClusterWorker,
    RemoteBridgeClient,
    get_comm,
)


def _prompt_optional_int(label: str) -> Optional[int]:
    raw = input(f"  {label} (blank for any): ").strip()
    if not raw:
        return None
    return int(raw)


def run_cli(coordinator: Any) -> int:
    """Interactive CLI fallback using the exact same distributed backend."""
    last_rows: List[dict] = []
    try:
        while True:
            print("\n=== COMP 410 Distributed MOT Application (CLI) ===")
            print("1) Cluster Ping & Node Inventory")
            print("2) Basic Search & Display")
            print("3) View Full Details of a Result Row")
            print("4) Analysis & Reporting (Pass Rate by Age / Mileage)")
            print("5) Run Local vs Cluster Benchmark")
            print("0) Exit")
            try:
                choice = input("Select option: ").strip()
            except EOFError:
                break

            if choice == "0":
                break
            elif choice == "1":
                metrics = coordinator.ping()
                for m in metrics:
                    print(
                        f"  Rank {m.rank} | {m.hostname} ({m.ip}) | "
                        f"Vehicles={m.vehicle_count:,} | Tests={m.test_count:,} | DB={m.db_size_mb:.2f} MB"
                    )
            elif choice == "2":
                make = input("  Make (blank for any): ").strip() or None
                model = input("  Model (blank for any): ").strip() or None
                try:
                    year = _prompt_optional_int("First Use Year")
                    min_mi = _prompt_optional_int("Min Mileage")
                    max_mi = _prompt_optional_int("Max Mileage")
                except ValueError:
                    print("  Invalid integer input.")
                    continue
                strict = False
                if max_mi is not None:
                    strict = input("  Strict '<' max mileage? (y/N): ").strip().lower() == "y"
                resp = coordinator.search(
                    QueryCriteria(
                        make=make,
                        model=model,
                        first_use_year=year,
                        min_mileage=min_mi,
                        max_mileage=max_mi,
                        max_mileage_strict=strict,
                        limit=50,
                    )
                )
                last_rows = resp.rows
                print(
                    f"\n  Found {resp.total_matches:,} matching tests across cluster "
                    f"(showing {len(resp.rows)}, {resp.total_elapsed_ms:.2f} ms)"
                )
                for m in resp.node_metrics:
                    print(f"    - Rank {m.rank} ({m.hostname}): {m.row_count:,} matches in {m.elapsed_ms:.2f} ms")
                for idx, r in enumerate(resp.rows[:15]):
                    print(
                        f"  [{idx}] test_id={r['test_id']} | {r['make']} {r['model']} | "
                        f"first_use={r['first_use_date']} | mi={r['test_mileage']} | res={r['test_result']}"
                    )
                if resp.rows:
                    print("\n  --- First Result Selected (Full Details) ---")
                    for k, v in resp.rows[0].items():
                        print(f"    {k}: {v}")
            elif choice == "3":
                if not last_rows:
                    print("  Run a search first (option 2).")
                    continue
                try:
                    idx = int(input(f"  Row index (0..{len(last_rows)-1}): ").strip())
                    row = last_rows[idx]
                except (ValueError, IndexError):
                    print("  Invalid row index.")
                    continue
                for k, v in row.items():
                    print(f"    {k}: {v}")
            elif choice == "4":
                make = input("  Make: ").strip()
                model = input("  Model: ").strip()
                mode = input("  Mode ('age' or 'mileage') [age]: ").strip().lower() or "age"
                if mode not in {"age", "mileage"}:
                    print("  Invalid mode.")
                    continue
                resp = coordinator.analytics(make, model, mode)
                print(
                    f"\n  {resp.make} {resp.model} Pass Rate by {mode} "
                    f"(Total valid tests={resp.total_tests:,}, {resp.total_elapsed_ms:.2f} ms)"
                )
                for lbl, rate, strict_rate, cnt in zip(
                    resp.labels, resp.pass_rates, resp.strict_pass_rates, resp.counts
                ):
                    print(f"    {lbl:<12} | Pass={rate:6.2f}% (P-only={strict_rate:6.2f}%) | n={cnt:,}")
                save_png = input("  Save Matplotlib PNG chart? (y/N): ").strip().lower() == "y"
                if save_png:
                    try:
                        import matplotlib
                        matplotlib.use("Agg")
                        import matplotlib.pyplot as plt

                        os.makedirs("./screenshots", exist_ok=True)
                        fig, ax = plt.subplots(figsize=(9, 5), dpi=150)
                        PassRateAnalyzer.render_chart(ax, resp)
                        fig.tight_layout()
                        slug = f"{resp.make}_{resp.model}_{resp.mode}".lower().replace(" ", "_")
                        out_path = os.path.join(".", "screenshots", f"report_{slug}.png")
                        fig.savefig(out_path)
                        plt.close(fig)
                        print(f"  Saved PNG chart to {out_path}")
                    except Exception as err:
                        print(f"  Could not render PNG: {err}")
            elif choice == "5":
                for row in coordinator.run_benchmark():
                    print(
                        f"  {row['benchmark']} | nodes={row['world_size']} | "
                        f"rank0={row['rank0_shard_ms']} ms | cluster={row['cluster_total_ms']} ms | "
                        f"matches={row['matches']:,}"
                    )
            else:
                print("  Invalid option.")
    finally:
        coordinator.shutdown()
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="COMP 410 Distributed MOT Database & Visualization App"
    )
    parser.add_argument("--cli", action="store_true", help="Run interactive CLI instead of Tkinter GUI")
    parser.add_argument("--db-dir", default="./db", help="Relative SQLite shard directory (default: ./db)")
    parser.add_argument("--server", action="store_true", help="Expose Rank 0 MPI Coordinator via TCP bridge")
    parser.add_argument("--port", type=int, default=5055, help="TCP bridge port (default: 5055)")
    parser.add_argument("--connect", default="", help="Connect GUI/CLI to remote bridge host:port")
    args = parser.parse_args(argv)

    if args.connect:
        if ":" in args.connect:
            host, port_s = args.connect.rsplit(":", 1)
            port = int(port_s)
        else:
            host, port = args.connect, args.port
        coordinator: Any = RemoteBridgeClient(host=host, port=port)
    else:
        comm = get_comm()
        rank = comm.Get_rank()
        if rank != 0:
            worker = ClusterWorker(comm=comm, db_dir=args.db_dir)
            worker.run_loop()
            return 0
        coordinator = ClusterCoordinator(comm=comm, db_dir=args.db_dir)

    if args.server:
        bridge = ClusterBridgeServer(coordinator=coordinator, port=args.port)
        bridge.serve_forever()
        return 0

    if args.cli:
        return run_cli(coordinator)

    try:
        from src.gui import MOTAppGUI
    except Exception as err:
        print(
            f"Tkinter GUI unavailable ({err}). Falling back to --cli mode.",
            file=sys.stderr,
        )
        return run_cli(coordinator)

    gui = MOTAppGUI(coordinator)
    gui.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
