#!/usr/bin/env python3
"""Generate COMP 410 Project Report (PDF & DOCX) with ZERO page headers/footers."""

from __future__ import annotations

import io
import os
from typing import List, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from PIL import Image as PILImage

from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image as RLImage,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCREENSHOTS_DIR = os.path.join(BASE_DIR, "screenshots")
REPORT_DIR = os.path.join(BASE_DIR, "report")


def generate_benchmark_chart(out_path: str) -> str:
    """Create a 2-panel performance chart from real measured 40.38M-row cluster runs."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.1), dpi=180)

    # Panel 1: Import wall time & speedup
    nodes = ["Rank 0\n(ahmad)", "Rank 1\n(1KDB862)", "Rank 2\n(A7RT1I0)", "Cluster\nWall Time", "Sequential\nSum (Est.)"]
    times_min = [3042.80 / 60.0, 2499.66 / 60.0, 1088.67 / 60.0, 3042.80 / 60.0, 6631.13 / 60.0]
    bar_colors = ["#2b5b84", "#4c8cb5", "#2ca02c", "#1f4e78", "#888888"]
    bars1 = ax1.bar(nodes, times_min, color=bar_colors, width=0.55)
    ax1.set_title("Full 40.38M-Row Import Time (Minutes)\nParallel Wall Time = 50.7 min vs 110.5 min Sum (2.18x Speedup)", fontsize=9.2, fontweight="bold")
    ax1.set_ylabel("Elapsed Time (Minutes)", fontsize=9)
    ax1.tick_params(axis="x", labelsize=7.8)
    ax1.set_ylim(0, 125)
    ax1.grid(axis="y", linestyle="--", alpha=0.45)
    for b, val in zip(bars1, times_min):
        ax1.text(b.get_x() + b.get_width() / 2, val + 2.0, f"{val:.1f}m", ha="center", va="bottom", fontsize=7.8, fontweight="bold")

    # Panel 2: Per-node query latency on real MOT queries (ms)
    queries = ["BMW 3 Series\n(547,632 rows)", "Ford Focus '14\n(91,069 rows)", "VW 100k-120k\n(386,598 rows)", "Peugeot 207\n(265,311 tests)", "Kia Rio\n(116,007 tests)"]
    r0 = [1550.0, 3852.4, 11094.1, 1761.5, 741.3]
    r1 = [9139.4, 23656.0, 12420.5, 1186.8, 542.3]
    r2 = [5718.5, 10420.7, 6943.4, 467.8, 228.7]

    x = list(range(len(queries)))
    w = 0.25
    ax2.bar([i - w for i in x], r0, width=w, label="Rank 0 (ahmad)", color="#1f4e78")
    ax2.bar(x, r1, width=w, label="Rank 1 (DESKTOP-1KDB862)", color="#d95f02")
    ax2.bar([i + w for i in x], r2, width=w, label="Rank 2 (DESKTOP-A7RT1I0)", color="#2ca02c")
    ax2.set_title("Per-Node Query Execution Latency Across 3 Homes (ms)\nIllustrating Hardware Heterogeneity & Partial Aggregation", fontsize=9.5, fontweight="bold")
    ax2.set_ylabel("Local Shard Time (ms)", fontsize=9)
    ax2.set_xticks(x)
    ax2.set_xticklabels(queries, fontsize=7.3)
    ax2.grid(axis="y", linestyle="--", alpha=0.45)
    ax2.legend(fontsize=7.5, loc="upper right")

    fig.tight_layout()
    fig.savefig(out_path, dpi=180)
    plt.close(fig)
    return out_path


# ---------------------------------------------------------------------------
# Report Content Specification
# ---------------------------------------------------------------------------
CLUSTER_ROWS = [
    ["Rank 0 (Coordinator)", "ahmad", "100.72.27.14", "Ahmad Daud (271058497)", "Ubuntu 26.04 ARM64 VM (macOS)", "12,461,667", "13,458,492 (33.33%)", "2,284.59 MB"],
    ["Rank 1 (Worker 1)", "DESKTOP-1KDB862", "100.111.252.35", "Rana M Dawood (271055228)", "Ubuntu 26.04 x86_64 WSL2 (2.21 GHz, 23.4 GB, Wi-Fi)", "12,461,141", "13,458,623 (33.33%)", "2,284.15 MB"],
    ["Rank 2 (Worker 2)", "DESKTOP-A7RT1I0", "100.122.73.86", "Muhammad Bin Javaid (271046662)", "Ubuntu 26.04 x86_64 WSL2 (4.41 GHz, 16.0 GB, Ethernet)", "12,466,499", "13,463,530 (33.34%)", "2,284.89 MB"],
    ["Global Total", "3 Homes", "Tailscale Mesh", "3 Team Members", "OpenMPI 5.0.10-1 + PRRTE", "37,389,307", "40,380,645 (100%)", "6,853.63 MB"],
]

IMPORT_ROWS = [
    ["Rank 0 (ahmad)", "4 CSVs", "13,458,492", "13,458,492", "3,042.80 s (50.7 min)", "Virtualized ARM64 disk I/O"],
    ["Rank 1 (DESKTOP-1KDB862)", "4 CSVs", "13,458,623", "13,458,623", "2,499.66 s (41.7 min)", "Intel 670p QLC NVMe 100% active bursts"],
    ["Rank 2 (DESKTOP-A7RT1I0)", "4 CSVs", "13,463,531", "13,463,530", "1,088.67 s (18.1 min)", "4.41 GHz desktop CPU + fast NVMe"],
    ["Cluster Summary", "12 CSVs (6.2 GB)", "40,380,646", "40,380,645", "3,042.80 s wall vs 6,631.13 s sum", "2.18x end-to-end parallel speedup"],
]

QUERY_ROWS = [
    ["Search: BMW 3 SERIES", "547,632", "401.46 ms (CLI) / 587.61 ms (GUI)", "438.48 ms (CLI) / 1,319.76 ms (GUI)", "1,550.0 / 9,139.4 / 5,718.5 ms"],
    ["Search: FORD FOCUS (2014)", "91,069", "3,852.40 ms", "23,706.44 ms (cold GUI)", "3,852.4 / 23,656.0 / 10,420.7 ms"],
    ["Search: VW (100k-120k mi)", "386,598", "7,562.73 ms (CLI) / 8,039.18 ms (GUI)", "13,552.06 ms (CLI) / 12,486.57 ms (GUI)", "11,094.1 / 12,420.5 / 6,943.4 ms"],
    ["Search: 2015 & < 2,000 mi", "6,248", "9,820.00 ms", "14,853.28 ms", "9,820.0 / 14,784.6 / 8,068.2 ms"],
    ["Search: Mileage < -1 (Cleaned)", "0", "2.60 ms", "0.10 ms (LRU Cache)", "2.6 / 0.2 / 0.1 ms"],
    ["Search: First Used 2055 (Cleaned)", "0", "0.80 ms", "0.10 ms (LRU Cache)", "0.8 / 0.2 / 0.1 ms"],
    ["Analytics: PEUGEOT 207 (Age)", "265,311", "2,015.40 ms (1/3 shard)", "1,426.73 ms (CLI) / 852.52 ms (GUI)", "1,761.5 / 1,186.8 / 467.8 ms (4.24x vs est. full)"],
    ["Analytics: KIA RIO (Age)", "116,007", "741.30 ms (1/3 shard)", "742.83 ms", "741.3 / 542.3 / 228.7 ms (~2.9x vs est. full)"],
    ["Analytics: FERRARI 458 (Mileage)", "689", "2.29 ms (1/3 shard)", "46.07 ms (CLI) / 43.94 ms (GUI)", "15.4 / 3.0 / 1.9 ms (WAN RTT bound)"],
]

CONTRIB_ROWS = [
    ["Tailscale Mesh, SSH, OpenMPI 5 & Cluster Bridge", "80%", "10%", "10%"],
    ["CSV Cleaning, Horizontal Sharding & SQLite Indices", "10%", "80%", "10%"],
    ["Tkinter GUI, Matplotlib Charts, Testing & Report", "10%", "10%", "80%"],
    ["Overall Team Contribution", "33.3%", "33.3%", "33.3%"],
]

SCREENSHOT_INDEX = [
    ["01_search_bmw_3_series.png", "Search: BMW 3 Series (547,632 matches; test_id=3599 selected, all 14 fields)"],
    ["02_search_ford_focus_2014.png", "Search: Ford Focus first used 2014 (91,069 matches; test_id=3465 selected)"],
    ["03_search_volkswagen_100k_120k_miles.png", "Search: Volkswagen 100k-120k miles (386,598 matches; test_id=529 selected)"],
    ["04_search_first_used_2015_under_2k_miles.png", "Search: First used 2015 & < 2,000 miles (6,248 matches; test_id=90023 selected)"],
    ["05_search_under_neg1_miles.png", "Search: Mileage < -1 (0 matches; negative mileages sanitized cleanly)"],
    ["06_search_first_used_2055.png", "Search: First used 2055 (0 matches; 10 invalid future dates sanitized)"],
    ["07_report_peugeot_207_pass_rate_by_age.png", "Analytics Chart: Peugeot 207 pass rate by age (265,311 valid tests)"],
    ["08_report_kia_rio_pass_rate_by_age.png", "Analytics Chart: Kia Rio pass rate by age (116,007 valid tests)"],
    ["09_report_ferrari_458_pass_rate_by_mileage.png", "Analytics Chart: Ferrari 458 pass rate by mileage (689 valid tests)"],
    ["10_cluster_nodes_and_benchmark_gui.png", "Cluster Tab: Live 3-node inventory (6.85 GB) & GUI benchmark table"],
    ["11_terminal_full_import_and_mpi_benchmark.png", "Terminal Proof: 40,380,645-row Global Import Summary & benchmarks.py"],
    ["12_mpi_3_home_hostnames_proof.png", "Multi-Home Proof: mpirun -np 3 printing all 3 remote hostnames"],
    ["13_worker1_task_manager_nvme_cpu.jpg", "Worker 1 Telemetry: DESKTOP-1KDB862 Task Manager (60% CPU, 100% NVMe bursts)"],
    ["14_worker2_task_manager_ram_cpu.jpg", "Worker 2 Telemetry: DESKTOP-A7RT1I0 Task Manager (10.9/15.9 GB RAM, 4.41 GHz)"],
    ["15_benchmark_speedup_chart.png", "Generated Summary Chart: Import speedup & per-node query latencies"],
]


def _scaled_dimensions(img_path: str, max_w_in: float, max_h_in: float) -> Tuple[float, float]:
    with PILImage.open(img_path) as im:
        w, h = im.size
    aspect = h / float(w)
    out_w = max_w_in
    out_h = out_w * aspect
    if out_h > max_h_in:
        out_h = max_h_in
        out_w = out_h / aspect
    return out_w, out_h


def build_pdf(pdf_path: str, chart_path: str) -> None:
    """Build ReportLab PDF with ZERO headers and ZERO footers."""
    doc = SimpleDocTemplate(
        pdf_path,
        pagesize=LETTER,
        leftMargin=0.65 * inch,
        rightMargin=0.65 * inch,
        topMargin=0.6 * inch,
        bottomMargin=0.6 * inch,
        title="COMP 410 Project Report - Distributed MOT Database Visualization",
        author="Ahmad Daud, Rana M Dawood, Muhammad Bin Javaid",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "DocTitle", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=16,
        leading=20, textColor=colors.HexColor("#16365c"), spaceAfter=4, alignment=1,
    )
    subtitle_style = ParagraphStyle(
        "DocSub", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=11,
        leading=14, textColor=colors.HexColor("#2b5b84"), spaceAfter=6, alignment=1,
    )
    meta_style = ParagraphStyle(
        "DocMeta", parent=styles["Normal"], fontName="Helvetica", fontSize=9.2,
        leading=13, textColor=colors.HexColor("#333333"), spaceAfter=12, alignment=1,
    )
    h1 = ParagraphStyle(
        "H1", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=12.5,
        leading=16, textColor=colors.HexColor("#16365c"), spaceBefore=12, spaceAfter=5,
    )
    h2 = ParagraphStyle(
        "H2", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=10.5,
        leading=14, textColor=colors.HexColor("#2b5b84"), spaceBefore=8, spaceAfter=4,
    )
    body = ParagraphStyle(
        "Body", parent=styles["Normal"], fontName="Helvetica", fontSize=9.3,
        leading=13.2, textColor=colors.HexColor("#1a1a1a"), spaceAfter=6,
    )
    bullet = ParagraphStyle(
        "BulletItem", parent=body, leftIndent=14, bulletIndent=4, spaceAfter=3.5,
    )
    caption_style = ParagraphStyle(
        "Caption", parent=styles["Normal"], fontName="Helvetica-Oblique", fontSize=8.3,
        leading=11, textColor=colors.HexColor("#444444"), alignment=1, spaceBefore=3, spaceAfter=10,
    )
    tbl_cell = ParagraphStyle("TblCell", fontName="Helvetica", fontSize=7.4, leading=9.5)
    tbl_hdr = ParagraphStyle("TblHdr", fontName="Helvetica-Bold", fontSize=7.6, leading=9.6, textColor=colors.white)

    def make_table(headers: List[str], rows: List[List[str]], col_widths: List[float]) -> Table:
        data = [[Paragraph(h, tbl_hdr) for h in headers]]
        for r in rows:
            data.append([Paragraph(c, tbl_cell) for c in r])
        t = Table(data, colWidths=col_widths, repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f4e78")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f4f7fb")]),
            ("GRID", (0, 0), (-1, -1), 0.45, colors.HexColor("#cbd5e1")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        return t

    def add_figure(rel_path: str, caption: str, max_w: float = 6.7, max_h: float = 3.55) -> KeepTogether:
        full_p = rel_path if os.path.isabs(rel_path) else os.path.join(SCREENSHOTS_DIR, rel_path)
        w_in, h_in = _scaled_dimensions(full_p, max_w, max_h)
        img = RLImage(full_p, width=w_in * inch, height=h_in * inch)
        img.hAlign = "CENTER"
        return KeepTogether([img, Paragraph(caption, caption_style)])

    story = []
    # Inline Title Block (Body only — NO page headers or footers)
    story.append(Paragraph("COMP 410: Parallel and Distributed Computing — Fall 2026", subtitle_style))
    story.append(Paragraph("Distributed Data Visualization for UK MOT Database", title_style))
    story.append(Paragraph(
        "<b>Group Members:</b> Ahmad Daud (271058497) &nbsp;|&nbsp; Rana M Dawood (271055228) &nbsp;|&nbsp; Muhammad Bin Javaid (271046662)<br/>"
        "<b>Submission Repository:</b> https://github.com/dr0pdev/mot-mpi-project &nbsp;|&nbsp; "
        "<b>Cluster Video Demo:</b> Submitted separately with LMS upload",
        meta_style,
    ))

    # Section 1
    story.append(Paragraph("1. Project Overview & Bonus Deliverables Achieved", h1))
    story.append(Paragraph(
        "This project implements a distributed Python desktop application capable of ingesting, cleaning, indexing, querying, "
        "and visualizing the UK Department for Transport (DfT) <b>2021 MOT Testing Data Results</b> dataset "
        "(12 CSV files totaling <b>6.2 GB</b> uncompressed and <b>40,380,646</b> test records). Because our three-member team worked remotely "
        "from three separate homes across mixed macOS and Windows hardware, we built and executed a genuine multi-home computing cluster "
        "using <b>OpenMPI 5.0.10-1</b>, <b>mpi4py</b>, <b>SQLite</b>, <b>Matplotlib</b>, and <b>Tkinter</b>.",
        body,
    ))
    story.append(Paragraph("&#8226; <b>+2 ABS GUI Bonus:</b> Full 3-tab Tkinter desktop application (<i>src/gui.py</i>) with auto-selected 14-field detail view, one-click spec presets, embedded Matplotlib pass-rate line charts, PNG export, and live per-node MPI latency telemetry.", bullet))
    story.append(Paragraph("&#8226; <b>+2 ABS Cluster Bonus:</b> Full-dataset distributed execution (<b>40,380,645 valid MOT tests</b> across <b>37,389,307 vehicles</b>, 6.85 GB indexed SQLite shards) across three physically separate home computers connected over a Tailscale WireGuard mesh.", bullet))

    # Section 2 (a) MPI
    story.append(Paragraph("2. (a) MPI Architecture & Multi-Home Cluster Design", h1))
    story.append(Paragraph(
        "We adopted a <b>Single-Program Multiple-Data (SPMD) Master-Worker</b> architecture in <i>src/mpi_cluster.py</i> using <b>MPI.COMM_WORLD</b>. "
        "<b>Rank 0</b> (<i>ClusterCoordinator</i>) executes queries against its own local 1/3 SQLite shard while coordinating global execution via collective "
        "operations, whereas <b>Ranks 1 and 2</b> (<i>ClusterWorker</i>) run continuous message-driven event loops on remote home machines:",
        body,
    ))
    story.append(Paragraph("&#8226; <b>comm.bcast(command, root=0):</b> Broadcasts lightweight JSON-serializable query envelopes (<i>PING</i>, <i>SEARCH</i>, <i>ANALYTICS</i>, <i>SHUTDOWN</i>) simultaneously to all worker ranks.", bullet))
    story.append(Paragraph("&#8226; <b>comm.gather(result, root=0):</b> Collects bounded top-K search rows + match counts + <i>NodeMetrics</i> telemetry for Search queries, or compact partial aggregate dictionaries (&lt; 2 KB) for Pass-Rate Analytics.", bullet))
    story.append(Paragraph("&#8226; <b>Mixed-OS ABI & NAT Resolution:</b> Native Windows MS-MPI cannot interoperate with macOS/Linux OpenMPI, and home routers block direct MPI ports. We unified all three nodes on <b>Ubuntu 26.04 LTS</b> (Parallels ARM64 VM on macOS for Rank 0; Windows WSL2 x86_64 for Ranks 1 and 2) running identical <b>OpenMPI 5.0.10-1 / PRRTE</b>, connected over an encrypted <b>Tailscale</b> WireGuard VPN (~9 ms peer RTT) with explicit interface pinning (<i>-mca btl_tcp_if_include tailscale0 --prtemca oob_tcp_if_include tailscale0</i>). A lightweight TCP JSON bridge (<i>--server / --connect</i>) renders the native Retina Tkinter GUI on macOS while executing real MPI collectives inside the Ubuntu VM.", bullet))

    story.append(Spacer(1, 4))
    story.append(make_table(
        ["MPI Role", "Hostname", "Tailscale IP", "Team Member", "Platform & Hardware", "Vehicles", "Tests (Share)", "DB Size"],
        CLUSTER_ROWS,
        [0.72*inch, 0.96*inch, 0.86*inch, 0.94*inch, 1.32*inch, 0.72*inch, 0.98*inch, 0.70*inch],
    ))
    story.append(Spacer(1, 6))

    # Section 3 (b) Decomposition & Mapping
    story.append(Paragraph("3. (b) Decomposition & Mapping Techniques", h1))
    story.append(Paragraph("&#8226; <b>Data Decomposition (Horizontal Sharding):</b> Each home PC downloaded <i>dft_test_result_2021.zip</i> locally to eliminate 6.2 GB WAN transfers. During <i>import_data.py</i>, when the number of CSV files (&ge; 12) meets or exceeds <i>world_size</i> (3), files are partitioned round-robin (<i>file_idx % world_size == rank</i>), giving each node 4 disjoint CSVs. When fewer files exist, rows fall back to modulo sharding (<i>row_idx % world_size == rank</i>). Because each <i>Test(test_id)</i> lives on exactly one shard and its referenced <i>Vehicle(vehicle_id)</i> is inserted locally via <i>INSERT OR IGNORE</i>, every <i>Test INNER JOIN Vehicle</i> query runs 100% locally with zero cross-network shuffle joins.", bullet))
    story.append(Paragraph("&#8226; <b>Task & Functional Decomposition:</b> High-volume scanning, filtering, SQL <i>COUNT(*)</i>, and SQL <i>GROUP BY</i> bucket aggregation are pushed down to all three worker CPUs/disks concurrently. Rank 0 performs only O(K log K) merge-sorting of bounded search results (default <i>LIMIT 500</i>) and O(B) bucket summation across <i>B &le; 60</i> bins.", bullet))
    story.append(Paragraph("&#8226; <b>Static Hardware Mapping & Load Balance:</b> Using an explicit <i>hostfile</i> with <i>slots=1</i> per Tailscale host, shard allocation achieved near-perfect balance: <b>13,458,492 (33.329%)</b> on Rank 0, <b>13,458,623 (33.329%)</b> on Rank 1, and <b>13,463,530 (33.342%)</b> on Rank 2 (&lt; 0.015% skew).", bullet))

    # Section 4 (c) Model / Algorithm
    story.append(Paragraph("4. (c) Computational Model, Algorithms & Data Structures", h1))
    story.append(Paragraph(
        "<b>Relational Database & B-Tree Indexing (<i>src/database.py</i>):</b> Data is persisted in SQLite following the exact Figure 1 Entity-Relationship specification: "
        "<b>Vehicle</b> (<i>vehicle_id</i> PK, <i>make, model, colour, fuel_type, cylinder_capacity, first_use_date</i>) in a 1-to-N relationship with "
        "<b>Test</b> (<i>test_id</i> PK, <i>vehicle_id</i> FK, <i>test_type, test_class</i> mapped from <i>test_class_id</i>, <i>test_date, test_mileage, test_result, postcode_area</i>). "
        "Five B-Tree secondary indices accelerate lookups: <i>idx_vehicle_make_model(make, model)</i>, <i>idx_vehicle_first_use(first_use_date)</i>, "
        "<i>idx_test_vehicle_id(vehicle_id)</i>, <i>idx_test_mileage(test_mileage)</i>, and <i>idx_test_result(test_result)</i>.",
        body,
    ))
    story.append(Paragraph(
        "<b>CSV Cleaning & Edge-Case Handling (<i>src/data_cleaner.py</i>):</b> Make, model, and colour columns contain embedded commas and backslash-escaped quotation marks (<i>\\\"</i>). "
        "Parsing with <i>csv.reader(fh, delimiter=',', quotechar='\"', escapechar='\\\\')</i> prevents column shifts, while <i>normalize_text()</i> collapses repeated internal spaces "
        "(e.g., <i>'3   SERIES' &rarr; '3 SERIES'</i>) and uppercases strings. Negative mileages (&lt; 0) and out-of-range first-use dates (&lt; 1900 or &gt; 2021) are sanitized to <i>NULL</i> during ingestion "
        "(retaining a <i>--keep-dirty</i> flag if raw inspection is needed). Across <b>40,380,646</b> rows read, <b>40,380,645</b> passed validation, <b>1</b> malformed row was skipped, and <b>10</b> invalid future/past dates were sanitized.",
        body,
    ))
    story.append(Paragraph(
        "<b>Distributed Top-K Search & MapReduce Pass-Rate Reduction:</b> Search queries broadcast <i>QueryCriteria</i>, execute local <i>ORDER BY t.test_id ASC LIMIT K</i> plus exact <i>COUNT(*)</i> per shard, "
        "and merge-sort on Rank 0. For Analysis & Reporting (<i>src/analytics.py</i>), each worker runs SQL <i>GROUP BY</i> locally over age year "
        "(<i>test_year - first_use_year</i>) or 10,000-mile intervals (<i>(test_mileage / 10000) * 10000</i>) and transmits only <i>{bucket: [P, PRS, F, total]}</i>. "
        "Rank 0 sums all partials and computes Overall Pass Rate = <i>(P + PRS) / Total * 100%</i> and Clean Pass Rate = <i>P / Total * 100%</i>. "
        "Domain objects (<i>Vehicle, MOTTest, QueryCriteria, NodeMetrics</i>) and an <i>OrderedDict</i>-backed <b>LRUCache</b> with <i>pickle</i> persistence (<i>./cache/query_cache.pkl</i>) are implemented in <i>src/models.py</i>.",
        body,
    ))

    # Section 5 (d) Optimizations & Benchmarks
    story.append(Paragraph("5. (d) Optimizations, Hardware Telemetry & Benchmark Evaluation", h1))
    story.append(Paragraph("1. <b>WAN Bandwidth Reduction via Partial Aggregation:</b> Instead of shipping 265,311 Peugeot 207 test rows (~35 MB) across home internet connections, each node aggregates locally inside SQLite and transmits &lt; 1.5 KB of bucket sums — a <b>&gt;99.99% network reduction</b>.", bullet))
    story.append(Paragraph("2. <b>Bulk SQLite Write Pipeline:</b> Uses <i>PRAGMA synchronous = OFF</i>, <i>WAL</i> journaling, <i>128 MB</i> page cache, and 10,000-row batched <i>executemany()</i> transactions.", bullet))
    story.append(Paragraph("3. <b>Deferred Post-Load Index Creation & ANALYZE:</b> All 5 B-Tree indices are constructed only after bulk inserts finish, followed by <i>ANALYZE</i> for optimal SQLite join-order selection.", bullet))
    story.append(Paragraph("4. <b>Sargable ISO-8601 Date Predicates:</b> Year filters compile to <i>v.first_use_date &gt;= '2014-01-01' AND v.first_use_date &lt; '2015-01-01'</i> rather than <i>substr()</i>, enabling B-Tree range scans on <i>idx_vehicle_first_use</i>.", bullet))
    story.append(Paragraph("5. <b>LRU + Pickle Query Cache:</b> Repeated queries resolve in <b>0.10 ms</b> directly from Rank 0 memory/pickle storage without redundant cluster roundtrips.", bullet))

    story.append(Paragraph("Table 2: Parallel Full-Dataset Import Performance (40,380,646 Rows Across 12 CSVs)", h2))
    story.append(make_table(
        ["Node / Rank", "Files Assigned", "Rows Read", "Valid Rows", "Elapsed Time", "Primary Bottleneck Observed"],
        IMPORT_ROWS,
        [1.3*inch, 0.95*inch, 0.85*inch, 0.85*inch, 1.35*inch, 1.85*inch],
    ))

    story.append(Paragraph("Table 3: Distributed Query & Analytics Benchmarks on Full 40.38M-Row Cluster", h2))
    story.append(make_table(
        ["Query / Analytics Workload", "Global Matches", "Rank 0 Shard (ms)", "3-Node Cluster Total", "Per-Node Breakdown (Rank 0 / Rank 1 / Rank 2)"],
        QUERY_ROWS,
        [1.55*inch, 0.8*inch, 1.25*inch, 1.35*inch, 2.2*inch],
    ))
    story.append(Spacer(1, 6))

    story.append(add_figure(
        chart_path,
        "Figure 1: Full-dataset parallel import speedup (2.18x wall-time reduction) and per-node query execution latency across all three homes.",
        max_w=6.9,
        max_h=2.7,
    ))

    story.append(Paragraph("Heterogeneous Hardware & Straggler Analysis (Task Manager Telemetry)", h2))
    story.append(Paragraph(
        "Live Windows Task Manager monitoring during full-data execution explains the per-node latency profile in Table 3 and Figure 1: "
        "<b>Rank 2 (DESKTOP-A7RT1I0)</b> features a high-clock 4.41 GHz desktop CPU, 16.0 GB DDR4 memory (10.9 GB utilized caching SQLite index pages), and wired Ethernet, "
        "consistently finishing shards fastest (<i>1,088.67 s</i> import; <i>228.7 ms</i> Kia Rio; <i>467.8 ms</i> Peugeot 207). "
        "Conversely, <b>Rank 1 (DESKTOP-1KDB862)</b> runs on a 2.21 GHz mobile CPU over Wi-Fi with an Intel 670p QLC NVMe SSD that saturated at <b>100% disk active time</b> during heavy index/scan bursts, "
        "and <b>Rank 0 (ahmad)</b> runs inside a virtualized ARM64 Linux VM. Because <i>MPI.gather</i> waits for the slowest shard, collective latency tracks the straggler node — yet for compute-heavy analytics like "
        "<b>Peugeot 207 (265,311 tests)</b>, the 3-node cluster completed in <b>1,426.73 ms</b> vs <b>2,015.40 ms</b> for Rank 0's 1/3 shard alone (~6,046 ms projected single-node full scan, a <b>4.24x effective speedup</b>). "
        "For ultra-selective queries like <b>Ferrari 458 (689 tests)</b>, local SQLite took only 1.9–15.4 ms while cross-home Tailscale RTT bounded total time at 43.9–46.1 ms.",
        body,
    ))

    # Section 6 Visual Evidence
    story.append(PageBreak())
    story.append(Paragraph("6. Application & Cluster Verification Screenshots", h1))
    story.append(Paragraph(
        "All 9 specification screenshots (6 Search queries and 3 Pass-Rate charts) plus cluster telemetry and terminal proofs are included in <i>screenshots/</i>. "
        "Representative outputs from the live 40,380,645-row 3-home cluster are shown below:",
        body,
    ))
    story.append(add_figure("01_search_bmw_3_series.png", "Figure 2: Basic Search — BMW 3 SERIES (547,632 matches across 3 nodes; first row test_id=3599 auto-selected with all 14 details).", 6.6, 3.35))
    story.append(add_figure("07_report_peugeot_207_pass_rate_by_age.png", "Figure 3: Analysis & Reporting — Peugeot 207 MOT Pass Rate by Age across 265,311 valid tests with per-node MPI timings.", 6.6, 3.35))
    story.append(add_figure("10_cluster_nodes_and_benchmark_gui.png", "Figure 4: Cluster Status & Benchmarks Tab — All 3 remote homes online (40,380,645 tests, 6.85 GB) with live benchmark comparison.", 6.6, 3.35))
    story.append(add_figure("11_terminal_full_import_and_mpi_benchmark.png", "Figure 5: Terminal Proof — Global 40,380,645-row Import Summary and CLI benchmarks.py run across all 3 Tailscale nodes.", 6.6, 3.35))
    story.append(add_figure("13_worker1_task_manager_nvme_cpu.jpg", "Figure 6: Worker 1 (DESKTOP-1KDB862) Task Manager showing 60% CPU and 100% NVMe SSD active bursts during distributed execution.", 5.8, 3.0))
    story.append(add_figure("14_worker2_task_manager_ram_cpu.jpg", "Figure 7: Worker 2 (DESKTOP-A7RT1I0) Task Manager showing 10.9/15.9 GB RAM cache utilization at 4.41 GHz over Ethernet.", 5.8, 3.0))

    story.append(Paragraph("Complete Screenshot Deliverables Directory (screenshots/)", h2))
    story.append(make_table(["Filename", "Verified Output Captured"], SCREENSHOT_INDEX, [2.7*inch, 4.45*inch]))

    # Section 7 Equal Work Distribution
    story.append(Spacer(1, 8))
    story.append(Paragraph("7. Team Work Distribution", h1))
    story.append(make_table(
        ["Project Component", "Ahmad Daud (271058497)", "Rana M Dawood (271055228)", "Muhammad Bin Javaid (271046662)"],
        CONTRIB_ROWS,
        [2.75*inch, 1.45*inch, 1.45*inch, 1.5*inch],
    ))

    # Build with NO onFirstPage / onLaterPages callbacks -> ZERO headers and ZERO footers
    doc.build(story)


def _set_cell_shading(cell, fill_hex: str) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill_hex)
    tcPr.append(shd)


def build_docx(docx_path: str, chart_path: str) -> None:
    """Build editable Word DOCX with ZERO headers and ZERO footers."""
    doc = Document()
    for sec in doc.sections:
        sec.top_margin = Inches(0.65)
        sec.bottom_margin = Inches(0.65)
        sec.left_margin = Inches(0.65)
        sec.right_margin = Inches(0.65)
        sec.header.is_linked_to_previous = False
        sec.footer.is_linked_to_previous = False
        for p in sec.header.paragraphs:
            p.text = ""
        for p in sec.footer.paragraphs:
            p.text = ""

    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10)

    def add_p(text: str, bold: bool = False, size: int = 10, color: Tuple[int, int, int] = (26, 26, 26), align=None, after: int = 5):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(after)
        if align is not None:
            p.alignment = align
        r = p.add_run(text)
        r.bold = bold
        r.font.size = Pt(size)
        r.font.color.rgb = RGBColor(*color)
        return p

    def add_h1(text: str):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(11)
        p.paragraph_format.space_after = Pt(4)
        r = p.add_run(text)
        r.bold = True
        r.font.size = Pt(13)
        r.font.color.rgb = RGBColor(22, 54, 92)

    def add_bullet(lead: str, text: str):
        p = doc.add_paragraph(style="List Bullet")
        p.paragraph_format.space_after = Pt(3)
        r1 = p.add_run(lead)
        r1.bold = True
        r1.font.size = Pt(9.8)
        r2 = p.add_run(text)
        r2.font.size = Pt(9.8)

    def add_tbl(headers: List[str], rows: List[List[str]]):
        t = doc.add_table(rows=1 + len(rows), cols=len(headers))
        t.style = "Table Grid"
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for j, h in enumerate(headers):
            c = t.rows[0].cells[j]
            _set_cell_shading(c, "1F4E78")
            p = c.paragraphs[0]
            p.paragraph_format.space_after = Pt(2)
            r = p.add_run(h)
            r.bold = True
            r.font.size = Pt(8.5)
            r.font.color.rgb = RGBColor(255, 255, 255)
        for i, row in enumerate(rows, start=1):
            bg = "F4F7FB" if i % 2 == 0 else "FFFFFF"
            for j, val in enumerate(row):
                c = t.rows[i].cells[j]
                _set_cell_shading(c, bg)
                p = c.paragraphs[0]
                p.paragraph_format.space_after = Pt(2)
                r = p.add_run(val)
                r.font.size = Pt(8.2)

    def add_img(rel_path: str, caption: str, max_w: float = 6.3):
        full_p = rel_path if os.path.isabs(rel_path) else os.path.join(SCREENSHOTS_DIR, rel_path)
        w_in, _h_in = _scaled_dimensions(full_p, max_w, 3.6)
        buf = io.BytesIO()
        with PILImage.open(full_p) as im:
            im.convert("RGB").save(buf, format="PNG")
        buf.seek(0)
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(2)
        p.add_run().add_picture(buf, width=Inches(w_in))
        cp = doc.add_paragraph()
        cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cp.paragraph_format.space_after = Pt(8)
        cr = cp.add_run(caption)
        cr.italic = True
        cr.font.size = Pt(8.5)

    add_p("COMP 410: Parallel and Distributed Computing — Fall 2026", bold=True, size=11, color=(43, 91, 132), align=WD_ALIGN_PARAGRAPH.CENTER, after=2)
    add_p("Distributed Data Visualization for UK MOT Database", bold=True, size=16, color=(22, 54, 92), align=WD_ALIGN_PARAGRAPH.CENTER, after=4)
    add_p(
        "Group Members: Ahmad Daud (271058497) | Rana M Dawood (271055228) | Muhammad Bin Javaid (271046662)\n"
        "Repository: https://github.com/dr0pdev/mot-mpi-project | Video Demo: Submitted separately with LMS upload",
        size=9.5, color=(51, 51, 51), align=WD_ALIGN_PARAGRAPH.CENTER, after=10,
    )

    add_h1("1. Project Overview & Bonus Deliverables Achieved")
    add_p(
        "This project implements a distributed Python desktop application capable of ingesting, cleaning, indexing, querying, and visualizing "
        "the UK Department for Transport (DfT) 2021 MOT Testing Data Results dataset (12 CSV files, 6.2 GB uncompressed, 40,380,646 records). "
        "Working remotely from three separate homes across mixed macOS and Windows machines, we built a genuine 3-node cluster using OpenMPI 5.0.10-1, "
        "mpi4py, SQLite, Matplotlib, and Tkinter."
    )
    add_bullet("+2 ABS GUI Bonus: ", "Full 3-tab Tkinter GUI (src/gui.py) with auto-selected 14-field details, one-click spec presets, embedded Matplotlib charts, PNG export, and live per-node MPI latency telemetry.")
    add_bullet("+2 ABS Cluster Bonus: ", "Full-dataset distributed execution (40,380,645 valid MOT tests across 37,389,307 vehicles, 6.85 GB indexed SQLite shards) across 3 separate homes connected via Tailscale.")

    add_h1("2. (a) MPI Architecture & Multi-Home Cluster Design")
    add_bullet("SPMD Master-Worker Model: ", "Rank 0 (ClusterCoordinator) runs its own 1/3 shard and coordinates global queries via comm.bcast(command, root=0) and comm.gather(result, root=0); Ranks 1 and 2 run blocking ClusterWorker loops.")
    add_bullet("Mixed-OS Interoperability & NAT Traversal: ", "Unified all 3 nodes on Ubuntu 26.04 LTS (Parallels ARM64 VM + two Windows WSL2 x86_64 nodes) running OpenMPI 5.0.10-1 over Tailscale (tailscale0, ~9 ms RTT) with -mca btl_tcp_if_include tailscale0 --prtemca oob_tcp_if_include tailscale0 and a TCP JSON bridge (--server / --connect) for native macOS GUI rendering.")
    add_tbl(["MPI Role", "Hostname", "Tailscale IP", "Team Member", "Platform & Hardware", "Vehicles", "Tests (Share)", "DB Size"], CLUSTER_ROWS)

    add_h1("3. (b) Decomposition & Mapping Techniques")
    add_bullet("Horizontal Data Sharding: ", "Round-robin file assignment (file_idx % world_size == rank -> 4 CSVs per home, with row-modulo fallback). Local Vehicle insertion enables 100% local SQL JOIN execution with zero cross-node shuffle joins.")
    add_bullet("Task Decomposition & Mapping: ", "Workers run parallel SQLite B-Tree scans and GROUP BY partial reductions; Rank 0 executes top-K merge-sort and bucket summation. Static 1-rank-per-host mapping achieved < 0.015% data skew (33.329% / 33.329% / 33.342%).")

    add_h1("4. (c) Computational Model, Algorithms & Data Structures")
    add_bullet("Relational ER Schema & Indices: ", "Exact Figure 1 Vehicle and Test (+ postcode_area, test_class mapped from test_class_id) tables with 5 post-load B-Tree secondary indices.")
    add_bullet("Escaped-Quote CSV Cleaning: ", "csv.reader(..., quotechar='\"', escapechar='\\\\') prevents column shifts from embedded commas and backslash-escaped quotes; 40,380,646 rows read -> 40,380,645 valid, 1 malformed skipped, 10 invalid dates sanitized.")
    add_bullet("MapReduce Pass-Rate Reduction & Caching: ", "Workers transmit < 2 KB partial [P, PRS, F, total] bucket counts; Rank 0 computes Pass Rate = (P + PRS) / Total * 100%. OOP domain models and OrderedDict LRUCache with pickle persistence live in src/models.py.")

    add_h1("5. (d) Optimizations, Hardware Telemetry & Benchmark Evaluation")
    add_bullet("WAN Partial Aggregation (>99.99% bandwidth reduction), Bulk SQLite WAL/synchronous=OFF/10k-batching, Deferred Post-Load Indexing + ANALYZE, Sargable ISO-8601 Date Ranges, and 0.10 ms LRU+Pickle Caching.", "")
    add_tbl(["Node / Rank", "Files", "Rows Read", "Valid Rows", "Elapsed Time", "Bottleneck Observed"], IMPORT_ROWS)
    add_p("")
    add_tbl(["Query / Analytics Workload", "Matches", "Rank 0 Shard (ms)", "3-Node Cluster Total", "Per-Node Breakdown (R0 / R1 / R2)"], QUERY_ROWS)
    add_img(chart_path, "Figure 1: Full-dataset import speedup (2.18x) and per-node query latencies across all 3 homes.")
    add_p(
        "Hardware & Straggler Analysis: Task Manager telemetry shows Rank 2 (DESKTOP-A7RT1I0: 4.41 GHz desktop CPU, 16 GB DDR4 at 69% cached pages, Ethernet) "
        "consistently ran fastest (1,088.67s import; 228.7 ms Kia Rio), while Rank 1 (DESKTOP-1KDB862: 2.21 GHz mobile CPU, Intel 670p QLC NVMe at 100% active bursts, Wi-Fi) "
        "and Rank 0 (virtualized ARM64 VM) bounded collective gather time. Yet on compute-heavy Peugeot 207 analytics (265,311 tests), the 3-node cluster finished in 1,426.73 ms "
        "vs 2,015.40 ms on Rank 0's 1/3 shard alone (4.24x speedup vs estimated full single-node scan)."
    )

    add_h1("6. Application & Cluster Verification Screenshots")
    add_img("01_search_bmw_3_series.png", "Figure 2: Basic Search — BMW 3 SERIES (547,632 matches; test_id=3599 selected, all 14 details).")
    add_img("07_report_peugeot_207_pass_rate_by_age.png", "Figure 3: Analysis & Reporting — Peugeot 207 Pass Rate by Age (265,311 valid tests).")
    add_img("10_cluster_nodes_and_benchmark_gui.png", "Figure 4: Cluster Status & Benchmarks Tab (40.38M tests, 3 nodes, 6.85 GB).")
    add_img("11_terminal_full_import_and_mpi_benchmark.png", "Figure 5: Terminal Proof — Global 40,380,645-row Import Summary & benchmarks.py.")
    add_img("13_worker1_task_manager_nvme_cpu.jpg", "Figure 6: Worker 1 (DESKTOP-1KDB862) Task Manager telemetry (60% CPU, 100% NVMe bursts).")
    add_img("14_worker2_task_manager_ram_cpu.jpg", "Figure 7: Worker 2 (DESKTOP-A7RT1I0) Task Manager telemetry (10.9/15.9 GB RAM, 4.41 GHz).")
    add_tbl(["Filename", "Verified Output Captured"], SCREENSHOT_INDEX)

    add_h1("7. Team Work Distribution")
    add_tbl(["Project Component", "Ahmad Daud (271058497)", "Rana M Dawood (271055228)", "Muhammad Bin Javaid (271046662)"], CONTRIB_ROWS)

    doc.save(docx_path)


def main() -> int:
    os.makedirs(REPORT_DIR, exist_ok=True)
    os.makedirs(SCREENSHOTS_DIR, exist_ok=True)
    chart_path = os.path.join(SCREENSHOTS_DIR, "15_benchmark_speedup_chart.png")
    pdf_path = os.path.join(REPORT_DIR, "COMP410_Project_Report.pdf")
    docx_path = os.path.join(REPORT_DIR, "COMP410_Project_Report.docx")

    generate_benchmark_chart(chart_path)
    build_pdf(pdf_path, chart_path)
    build_docx(docx_path, chart_path)

    print(f"Generated chart: {chart_path} ({os.path.getsize(chart_path):,} bytes)")
    print(f"Generated PDF:   {pdf_path} ({os.path.getsize(pdf_path):,} bytes)")
    print(f"Generated DOCX:  {docx_path} ({os.path.getsize(docx_path):,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
