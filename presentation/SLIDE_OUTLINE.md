# In-Class Presentation & 4-Minute Cluster Video Script

## 10-Slide Deck Outline (Evenly Split Across 3 Presenters)

1. **Title & Team Overview** *(All)* — COMP 410 MOT Distributed Visualization, 3-Home Remote Cluster, Bonus Features (Tkinter GUI + 3-Computer MPI).
2. **Problem Statement & 2021 MOT Dataset** *(Member B)* — ~3 GB CSVs, 14 columns, embedded commas & backslash-escaped quotes edge cases.
3. **Data Cleaning & ER Relational Database** *(Member B)* — Figure 1 `Vehicle` & `Test` tables, `escapechar='\\'`, whitespace normalization, negative mileage/future date handling.
4. **Decomposition & Sharding Strategy** *(Member B)* — Horizontal file/row modulo sharding across 3 homes (~1/3 DB per node), zero 3 GB transfers.
5. **MPI Architecture Across 3 Homes** *(Member A)* — Tailscale mesh (`100.64.0.0/10`), uniform Ubuntu 24.04 (WSL2 + Parallels) solving mixed macOS/Windows OpenMPI mismatch.
6. **Communication Protocol (`bcast` / `gather`)** *(Member A)* — Sequence diagram of Coordinator Rank 0 + Workers Rank 1 & 2.
7. **Distributed Algorithms & Optimizations** *(Member A)* — Partial bucket reduction (<2 KB network payload), post-load B-Tree indexing, SQLite `WAL`/`ANALYZE`, LRU+Pickle cache.
8. **Benchmark Results (1 vs 2 vs 3 Nodes)** *(Member A)* — Timing table & speedup chart.
9. **Tkinter Desktop GUI & Live/Video Demo** *(Member C)* — Search + 14-field Detail Panel + Matplotlib Pass-Rate charts (Peugeot 207, Kia Rio, Ferrari 458).
10. **Conclusion, Challenges & Equal Contribution** *(All)* — Lessons learned from remote distributed debugging + Q&A.

---

## 4-Minute Multi-Computer Cluster Video Shot-List (Record on Discord / Google Meet)
1. **0:00 – 0:45 (Proof of 3 Separate Computers):** Show all 3 team members on voice/video call, run `tailscale status` and `mpirun --hostfile hostfile -np 3 ... hostname` printing 3 different home computer hostnames.
2. **0:45 – 1:30 (Distributed Import / Shards):** Show each member's local shard DB size (`ls -lh db/`) and import progress log (`every 1,000 rows`).
3. **1:30 – 3:00 (Live GUI Queries Across Cluster):** Launch `./run_cluster.sh`, show Tab 3 (all 3 nodes online), run `BMW 3 SERIES` and `VW 100k–120k` pointing out the bottom timing bar showing `Rank 0`, `Rank 1`, `Rank 2` latencies, then generate `Peugeot 207 by Age` and `Ferrari 458 by Mileage` charts.
4. **3:00 – 4:00 (Speedup Benchmark):** Run `benchmarks.py` on 1 node vs 3 nodes and summarize the speedup.
