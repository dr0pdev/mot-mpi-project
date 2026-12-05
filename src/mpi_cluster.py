"""MPI SPMD Coordinator/Worker protocol, single-node fallback, and optional TCP UI bridge."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import time
from typing import Any, Dict, List, Optional

from src.analytics import PassRateAnalyzer
from src.data_cleaner import normalize_text
from src.database import MOTDatabase
from src.models import (
    AnalyticsResponse,
    LRUCache,
    NodeMetrics,
    QueryCriteria,
    SearchResponse,
)

try:
    from mpi4py import MPI  # type: ignore

    HAS_MPI = True
except Exception:
    MPI = None  # type: ignore
    HAS_MPI = False


class _FallbackComm:
    """Drop-in single-node communicator when mpi4py is absent or not launched via mpirun."""

    def Get_rank(self) -> int:
        return 0

    def Get_size(self) -> int:
        return 1

    def bcast(self, obj: Any, root: int = 0) -> Any:
        return obj

    def gather(self, obj: Any, root: int = 0) -> List[Any]:
        return [obj]

    def Barrier(self) -> None:
        return None


def get_comm() -> Any:
    """Return MPI.COMM_WORLD if available, otherwise a single-node fallback."""
    if HAS_MPI and MPI is not None:
        return MPI.COMM_WORLD
    return _FallbackComm()


def get_node_ip() -> str:
    """Prefer Tailscale CGNAT IP (100.64.0.0/10) if present, else local socket IP."""
    try:
        out = subprocess.check_output(
            ["tailscale", "ip", "-4"], stderr=subprocess.DEVNULL, text=True, timeout=1.5
        ).strip()
        if out:
            return out.splitlines()[0].strip()
    except Exception:
        pass

    try:
        hostname_ips = socket.gethostbyname_ex(socket.gethostname())[2]
        for ip in hostname_ips:
            if ip.startswith("100."):
                return ip
        for ip in hostname_ips:
            if not ip.startswith("127."):
                return ip
    except Exception:
        pass

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("100.64.0.1", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


def shard_db_path(db_dir: str, rank: int) -> str:
    """Resolve relative SQLite shard path for a given rank."""
    return os.path.join(db_dir, f"mot_shard_rank{rank}.db")


def open_node_database(db_dir: str, rank: int) -> MOTDatabase:
    """Open the rank's shard DB, falling back cleanly if absent."""
    path = shard_db_path(db_dir, rank)
    if os.path.exists(path):
        return MOTDatabase(path, read_only=True)
    # Create an empty schema DB if the rank hasn't imported yet so queries return 0 rows cleanly
    return MOTDatabase(path, read_only=False)


class ClusterWorker:
    """Runs on MPI Ranks 1..N-1, executing local shard queries on bcast commands."""

    def __init__(self, comm: Any, db_dir: str = "./db") -> None:
        self.comm = comm
        self.rank = comm.Get_rank()
        self.hostname = socket.gethostname()
        self.ip = get_node_ip()
        self.db = open_node_database(db_dir, self.rank)

    def run_loop(self) -> None:
        """Wait for Coordinator broadcasts until SHUTDOWN is received."""
        try:
            while True:
                cmd = self.comm.bcast(None, root=0)
                if not isinstance(cmd, dict):
                    continue
                action = cmd.get("action")
                if action == "SHUTDOWN":
                    break
                if action == "PING":
                    stats = self.db.get_shard_stats()
                    metric = NodeMetrics(
                        rank=self.rank,
                        hostname=self.hostname,
                        ip=self.ip,
                        vehicle_count=stats["vehicle_count"],
                        test_count=stats["test_count"],
                        db_size_mb=stats["db_size_mb"],
                    ).to_dict()
                    self.comm.gather(metric, root=0)
                elif action == "SEARCH":
                    criteria = QueryCriteria.from_dict(cmd["criteria"])
                    rows, total_matches, elapsed_ms = self.db.search_tests(criteria)
                    metric = NodeMetrics(
                        rank=self.rank,
                        hostname=self.hostname,
                        ip=self.ip,
                        elapsed_ms=round(elapsed_ms, 2),
                        row_count=total_matches,
                    ).to_dict()
                    self.comm.gather((rows, total_matches, metric), root=0)
                elif action == "ANALYTICS":
                    partials, elapsed_ms = self.db.compute_local_pass_rate_partials(
                        cmd["make"], cmd["model"], cmd["mode"]
                    )
                    total_local = sum(v[3] for v in partials.values())
                    metric = NodeMetrics(
                        rank=self.rank,
                        hostname=self.hostname,
                        ip=self.ip,
                        elapsed_ms=round(elapsed_ms, 2),
                        row_count=total_local,
                    ).to_dict()
                    self.comm.gather((partials, metric), root=0)
        finally:
            self.db.close()


class ClusterCoordinator:
    """Runs on MPI Rank 0, coordinating queries across all nodes + local Rank 0 shard."""

    def __init__(
        self,
        comm: Optional[Any] = None,
        db_dir: str = "./db",
        cache_path: Optional[str] = "./cache/query_cache.pkl",
    ) -> None:
        self.comm = comm if comm is not None else get_comm()
        self.rank = self.comm.Get_rank()
        self.world_size = self.comm.Get_size()
        self.hostname = socket.gethostname()
        self.ip = get_node_ip()
        self.db_dir = db_dir
        self.db = open_node_database(db_dir, self.rank)
        self.cache = LRUCache(max_size=128, cache_path=cache_path)
        self._closed = False

    def ping(self) -> List[NodeMetrics]:
        """Gather shard inventory and network identity from every MPI rank."""
        self.comm.bcast({"action": "PING"}, root=0)
        stats = self.db.get_shard_stats()
        local_metric = NodeMetrics(
            rank=self.rank,
            hostname=self.hostname,
            ip=self.ip,
            vehicle_count=stats["vehicle_count"],
            test_count=stats["test_count"],
            db_size_mb=stats["db_size_mb"],
        ).to_dict()
        gathered = self.comm.gather(local_metric, root=0)
        metrics = [NodeMetrics.from_dict(m) for m in gathered]
        metrics.sort(key=lambda m: m.rank)
        return metrics

    def search(self, criteria: QueryCriteria, use_cache: bool = True) -> SearchResponse:
        """Broadcast a Search query across all MPI ranks and aggregate sorted results."""
        key = criteria.cache_key()
        if use_cache:
            cached = self.cache.get(key)
            if isinstance(cached, SearchResponse):
                return SearchResponse(
                    rows=cached.rows,
                    total_matches=cached.total_matches,
                    total_elapsed_ms=0.1,
                    node_metrics=cached.node_metrics,
                    from_cache=True,
                )

        t0 = time.perf_counter()
        self.comm.bcast({"action": "SEARCH", "criteria": criteria.to_dict()}, root=0)
        local_rows, local_total, local_ms = self.db.search_tests(criteria)
        local_metric = NodeMetrics(
            rank=self.rank,
            hostname=self.hostname,
            ip=self.ip,
            elapsed_ms=round(local_ms, 2),
            row_count=local_total,
        ).to_dict()

        gathered = self.comm.gather((local_rows, local_total, local_metric), root=0)

        merged_rows: List[Dict[str, Any]] = []
        total_matches = 0
        metrics: List[NodeMetrics] = []
        for rows, count, m_dict in gathered:
            merged_rows.extend(rows)
            total_matches += int(count)
            metrics.append(NodeMetrics.from_dict(m_dict))

        merged_rows.sort(key=lambda r: int(r["test_id"]))
        merged_rows = merged_rows[: max(1, criteria.limit)]
        metrics.sort(key=lambda m: m.rank)
        total_elapsed_ms = (time.perf_counter() - t0) * 1000.0

        resp = SearchResponse(
            rows=merged_rows,
            total_matches=total_matches,
            total_elapsed_ms=round(total_elapsed_ms, 2),
            node_metrics=metrics,
            from_cache=False,
        )
        if use_cache:
            self.cache.put(key, resp)
            self.cache.save_pickle()
        return resp

    def analytics(
        self, make: str, model: str, mode: str, use_cache: bool = True
    ) -> AnalyticsResponse:
        """Compute global pass-rate curves via distributed partial aggregation."""
        norm_make = normalize_text(make)
        norm_model = normalize_text(model)
        key = f"ANALYTICS:{norm_make}:{norm_model}:{mode}"
        if use_cache:
            cached = self.cache.get(key)
            if isinstance(cached, AnalyticsResponse):
                return AnalyticsResponse(
                    make=cached.make,
                    model=cached.model,
                    mode=cached.mode,
                    buckets=cached.buckets,
                    labels=cached.labels,
                    pass_rates=cached.pass_rates,
                    strict_pass_rates=cached.strict_pass_rates,
                    counts=cached.counts,
                    total_tests=cached.total_tests,
                    total_elapsed_ms=0.1,
                    node_metrics=cached.node_metrics,
                    from_cache=True,
                )

        t0 = time.perf_counter()
        self.comm.bcast(
            {"action": "ANALYTICS", "make": norm_make, "model": norm_model, "mode": mode},
            root=0,
        )
        local_partials, local_ms = self.db.compute_local_pass_rate_partials(
            norm_make, norm_model, mode
        )
        local_metric = NodeMetrics(
            rank=self.rank,
            hostname=self.hostname,
            ip=self.ip,
            elapsed_ms=round(local_ms, 2),
            row_count=sum(v[3] for v in local_partials.values()),
        ).to_dict()

        gathered = self.comm.gather((local_partials, local_metric), root=0)
        partials_list = [p for p, _ in gathered]
        metrics = [NodeMetrics.from_dict(m) for _, m in gathered]
        metrics.sort(key=lambda m: m.rank)
        total_elapsed_ms = (time.perf_counter() - t0) * 1000.0

        resp = PassRateAnalyzer.merge_partials(
            make=norm_make,
            model=norm_model,
            mode=mode,
            partials_list=partials_list,
            total_elapsed_ms=total_elapsed_ms,
            node_metrics=metrics,
        )
        if use_cache:
            self.cache.put(key, resp)
            self.cache.save_pickle()
        return resp

    def run_benchmark(self) -> List[Dict[str, Any]]:
        """Compare Rank 0 local shard execution vs full MPI cluster execution (uncached)."""
        benchmarks = [
            ("Search: BMW 3 SERIES", "search", QueryCriteria(make="BMW", model="3 SERIES", limit=200)),
            ("Search: VW 100k-120k mi", "search", QueryCriteria(make="VOLKSWAGEN", min_mileage=100000, max_mileage=120000, limit=200)),
            ("Analytics: PEUGEOT 207 (Age)", "analytics", ("PEUGEOT", "207", "age")),
            ("Analytics: FERRARI 458 (Mileage)", "analytics", ("FERRARI", "458", "mileage")),
        ]
        results: List[Dict[str, Any]] = []
        for label, kind, payload in benchmarks:
            t0 = time.perf_counter()
            if kind == "search":
                _rows, _cnt, _ms = self.db.search_tests(payload)  # type: ignore[arg-type]
                local_only_ms = (time.perf_counter() - t0) * 1000.0
                dist_resp = self.search(payload, use_cache=False)  # type: ignore[arg-type]
                cluster_ms = dist_resp.total_elapsed_ms
                rows_found = dist_resp.total_matches
            else:
                mk, md, mode = payload  # type: ignore[misc]
                _p, _ms = self.db.compute_local_pass_rate_partials(mk, md, mode)
                local_only_ms = (time.perf_counter() - t0) * 1000.0
                dist_resp_a = self.analytics(mk, md, mode, use_cache=False)
                cluster_ms = dist_resp_a.total_elapsed_ms
                rows_found = dist_resp_a.total_tests

            results.append(
                {
                    "benchmark": label,
                    "world_size": self.world_size,
                    "rank0_shard_ms": round(local_only_ms, 2),
                    "cluster_total_ms": round(cluster_ms, 2),
                    "matches": rows_found,
                }
            )
        return results

    def shutdown(self) -> None:
        """Broadcast SHUTDOWN to all workers and close local Rank 0 resources."""
        if self._closed:
            return
        self._closed = True
        try:
            self.comm.bcast({"action": "SHUTDOWN"}, root=0)
        except Exception:
            pass
        self.cache.save_pickle()
        self.db.close()


# ---------------------------------------------------------------------------
# Lightweight TCP JSON Bridge (optional native macOS GUI -> Ubuntu MPI Rank 0)
# ---------------------------------------------------------------------------

def _recv_line(conn: socket.socket) -> Optional[str]:
    chunks: List[bytes] = []
    while True:
        data = conn.recv(65536)
        if not data:
            break
        nl_idx = data.find(b"\n")
        if nl_idx != -1:
            chunks.append(data[:nl_idx])
            return b"".join(chunks).decode("utf-8")
        chunks.append(data)
    if chunks:
        return b"".join(chunks).decode("utf-8")
    return None


class ClusterBridgeServer:
    """Exposes ClusterCoordinator over TCP JSON lines for remote Tkinter clients."""

    def __init__(
        self, coordinator: ClusterCoordinator, host: str = "0.0.0.0", port: int = 5055
    ) -> None:
        self.coordinator = coordinator
        self.host = host
        self.port = port
        self._server_sock: Optional[socket.socket] = None

    def serve_forever(self) -> None:
        self._server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server_sock.bind((self.host, self.port))
        self._server_sock.listen(8)
        actual_port = self._server_sock.getsockname()[1]
        print(
            f"[BridgeServer] Listening on {self.host}:{actual_port} "
            f"(MPI world_size={self.coordinator.world_size})",
            flush=True,
        )
        try:
            while True:
                client, _addr = self._server_sock.accept()
                with client:
                    line = _recv_line(client)
                    if not line:
                        continue
                    req = json.loads(line)
                    op = req.get("op")
                    if op == "PING":
                        metrics = [m.to_dict() for m in self.coordinator.ping()]
                        resp: Any = {"ok": True, "metrics": metrics}
                    elif op == "SEARCH":
                        criteria = QueryCriteria.from_dict(req["criteria"])
                        sr = self.coordinator.search(
                            criteria, use_cache=bool(req.get("use_cache", True))
                        )
                        resp = {"ok": True, "data": sr.to_dict()}
                    elif op == "ANALYTICS":
                        ar = self.coordinator.analytics(
                            req["make"],
                            req["model"],
                            req["mode"],
                            use_cache=bool(req.get("use_cache", True)),
                        )
                        resp = {"ok": True, "data": ar.to_dict()}
                    elif op == "BENCHMARK":
                        resp = {"ok": True, "data": self.coordinator.run_benchmark()}
                    elif op == "SHUTDOWN":
                        client.sendall((json.dumps({"ok": True}) + "\n").encode("utf-8"))
                        break
                    else:
                        resp = {"ok": False, "error": f"Unknown op: {op}"}
                    client.sendall((json.dumps(resp) + "\n").encode("utf-8"))
        finally:
            self.close()

    def close(self) -> None:
        if self._server_sock is not None:
            try:
                self._server_sock.close()
            except Exception:
                pass
            self._server_sock = None
        self.coordinator.shutdown()


class RemoteBridgeClient:
    """Drop-in ClusterCoordinator proxy connecting a local GUI/CLI to --server."""

    def __init__(self, host: str = "127.0.0.1", port: int = 5055) -> None:
        self.host = host
        self.port = port
        self.world_size = 1

    def _call(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        with socket.create_connection((self.host, self.port), timeout=120.0) as sock:
            sock.sendall((json.dumps(payload) + "\n").encode("utf-8"))
            raw = _recv_line(sock)
        if not raw:
            raise ConnectionError("Empty response from cluster bridge server")
        data = json.loads(raw)
        if not data.get("ok"):
            raise RuntimeError(data.get("error", "Unknown bridge error"))
        return data

    def ping(self) -> List[NodeMetrics]:
        res = self._call({"op": "PING"})
        metrics = [NodeMetrics.from_dict(m) for m in res["metrics"]]
        self.world_size = len(metrics)
        return metrics

    def search(self, criteria: QueryCriteria, use_cache: bool = True) -> SearchResponse:
        res = self._call({"op": "SEARCH", "criteria": criteria.to_dict(), "use_cache": use_cache})
        return SearchResponse.from_dict(res["data"])

    def analytics(
        self, make: str, model: str, mode: str, use_cache: bool = True
    ) -> AnalyticsResponse:
        res = self._call(
            {"op": "ANALYTICS", "make": make, "model": model, "mode": mode, "use_cache": use_cache}
        )
        return AnalyticsResponse.from_dict(res["data"])

    def run_benchmark(self) -> List[Dict[str, Any]]:
        res = self._call({"op": "BENCHMARK"})
        return list(res["data"])

    def shutdown(self) -> None:
        # Leave remote cluster server running unless explicitly terminated on server
        return None
