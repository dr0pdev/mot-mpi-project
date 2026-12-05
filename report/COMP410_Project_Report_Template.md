# COMP 410 Parallel and Distributed Computing — Fall 2026
## Semester Project Report: Distributed Data Visualization for UK MOT Database

**Team Members (Equal 33% Contribution Each):**
- **Member A:** `<Name / Roll No>` — MPI Cluster Architecture, Tailscale Mesh Setup, Distributed Coordinator/Worker Protocol, Benchmarking
- **Member B:** `<Name / Roll No>` — CSV Ingestion & Cleaning Pipeline, SQLite Relational Schema, B-Tree Indexing, Sharding Logic
- **Member C:** `<Name / Roll No>` — OOP Domain Models, Pass-Rate Partial Reducer, Tkinter Desktop GUI, Matplotlib Charts, Video & Presentation

**Cluster Demo Video Link:** `<INSERT UNLISTED YOUTUBE / GOOGLE DRIVE LINK>`

---

## 1. Introduction & System Overview
Brief summary of the UK Department for Transport **2021 MOT Testing Data Results** (~3 GB CSV files) and the goal of building a distributed Python desktop application using **MPI (`mpi4py` + OpenMPI)**, **SQLite**, **Tkinter (+2 ABS Bonus)**, and a **3-computer remote cluster (+2 ABS Bonus)**.

---

## 2. (a) MPI Architecture & Remote Multi-Home Cluster
- **SPMD Master–Worker Model:** Rank 0 (`ClusterCoordinator`) hosts the Tkinter UI and coordinates execution while also querying its own Rank 0 shard; Ranks 1 and 2 (`ClusterWorker`) run remotely on teammates' home machines via **Tailscale (`100.64.0.0/10`)** + **OpenMPI 4.1.6**.
- **Collective Communication Primitives Used:**
  - `comm.bcast(...)`: Coordinator broadcasts compact JSON-serializable query dictionaries (`PING`, `SEARCH`, `ANALYTICS`, `SHUTDOWN`) to all workers simultaneously.
  - `comm.gather(...)`: Workers return either bounded top-K search rows + match counts + node telemetry, or ~1 KB partial bucket aggregates for analytics.
- **Mixed OS Interoperability Solution:** Explain why running uniform Ubuntu 24.04 (WSL2 mirrored networking on Windows + Parallels Desktop VM on macOS) over Tailscale resolved OpenMPI ABI mismatches and home-router NAT traversal.

---

## 3. (b) Decomposition & Mapping Techniques
- **Data Decomposition (Horizontal Sharding):**
  - When `len(csv_files) >= world_size`, CSV files are mapped round-robin (`file_idx % world_size == rank`); otherwise rows are sharded modulo `world_size` (`row_idx % world_size == rank`).
  - Each home PC downloads the dataset locally and persists only its disjoint **~1/3 shard** (`./db/mot_shard_rank{r}.db`), avoiding 3 GB cross-home network transfers.
- **Task / Functional Decomposition:**
  - Local indexed SQLite search and local `GROUP BY` aggregation execute in parallel across all 3 CPUs/disks.
  - Coordinator performs lightweight merge-sort (for search) and algebraic reduction (for pass-rate analytics).
- **Mapping onto Hardware:** Static 1-rank-per-host mapping via `hostfile` (`slots=1` per home PC).

---

## 4. (c) Model / Algorithm & Data Structures
- **Relational ER Model (Figure 1):** `Vehicle` (`vehicle_id` PK, `make`, `model`, `colour`, `fuel_type`, `cylinder_capacity`, `first_use_date`) joined 1-to-N with `Test` (`test_id` PK, `vehicle_id` FK, `test_type`, `test_class`, `test_date`, `test_mileage`, `test_result`, `postcode_area`).
- **Distributed Search Algorithm:**
  1. Broadcast `QueryCriteria` via `MPI.bcast`.
  2. Each node runs parameterized SQLite `COUNT(*)` + bounded `ORDER BY test_id LIMIT K` using B-Tree indices.
  3. Gather `(rows, count, NodeMetrics)` via `MPI.gather`, merge-sort top `K` rows on Rank 0, sum exact `total_matches`.
- **Distributed Partial-Aggregation Algorithm (Analytics):**
  - Instead of transmitting raw test rows across WAN, each node computes local `(P, PRS, F, total)` counts per integer age year (`test_year - first_use_year`) or 10,000-mile bin (`(test_mileage // 10000) * 10000`).
  - Rank 0 reduces partials: $\text{Pass Rate} = \frac{\sum P + \sum PRS}{\sum \text{Total}} \times 100\%$.
- **Data Cleaning Policy:** Explain `csv.reader(..., quotechar='"', escapechar='\\')` for embedded commas and `\"` escapes, whitespace normalization, and sanitization of negative mileages (`< 0`) and invalid future dates (`> 2021`).

---

## 5. (d) Optimizations & Experimental Benchmarks
1. **WAN Bandwidth Reduction (Partial Aggregation):** Reduces network payload for analytics from tens of megabytes of raw rows to `< 2 KB` per worker.
2. **Bulk SQLite Ingestion:** `PRAGMA synchronous = OFF`, `WAL` mode, 10,000-row batched `executemany()`, and **post-load B-Tree index creation** + `ANALYZE`.
3. **Index-Friendly Date Range Queries:** Using `first_use_date >= 'YYYY-01-01' AND first_use_date < 'YYYY+1-01-01'` instead of `substr()` so SQLite uses `idx_vehicle_first_use`.
4. **LRU + Pickle Cache:** `OrderedDict` LRU cache persisted via `pickle` (`./cache/query_cache.pkl`) for instant repeat queries.

### Measured Benchmark Table (Fill in from `benchmarks.py` runs)
| Query / Workload | 1 Node (ms) | 2 Nodes (ms) | 3 Nodes (ms) | Speedup (1 vs 3 Nodes) |
| :--- | :---: | :---: | :---: | :---: |
| Search: BMW 3 SERIES | | | | |
| Search: VW 100k–120k mi | | | | |
| Analytics: PEUGEOT 207 (Age) | | | | |
| Analytics: FERRARI 458 (Mileage) | | | | |

---

## 6. Screenshots & Verification Summary
Reference all 9 screenshots stored in `screenshots/`:
1. `01_search_bmw_3_series.png`
2. `02_search_ford_focus_2014.png`
3. `03_search_volkswagen_100k_120k_miles.png`
4. `04_search_first_used_2015_under_2k_miles.png`
5. `05_search_under_neg1_miles.png`
6. `06_search_first_used_2055.png`
7. `07_report_peugeot_207_pass_rate_by_age.png`
8. `08_report_kia_rio_pass_rate_by_age.png`
9. `09_report_ferrari_458_pass_rate_by_mileage.png`

---

## 7. Team Contribution Breakdown
| Task | Member A | Member B | Member C |
| :--- | :---: | :---: | :---: |
| MPI & Remote Tailscale Cluster | 80% | 10% | 10% |
| Data Cleaning, Sharding & SQLite Indices | 10% | 80% | 10% |
| Tkinter GUI, Matplotlib & Video/Report | 10% | 10% | 80% |
| **Overall Contribution** | **33.3%** | **33.3%** | **33.3%** |
