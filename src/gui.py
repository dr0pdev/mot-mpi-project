"""Tkinter Desktop GUI (+2 ABS bonus) with embedded Matplotlib charts and MPI telemetry."""

from __future__ import annotations

import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any, Dict, List, Optional

from src.analytics import PassRateAnalyzer
from src.models import QueryCriteria

try:
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
    from matplotlib.figure import Figure

    HAS_MATPLOTLIB = True
except Exception:
    FigureCanvasTkAgg = None  # type: ignore
    NavigationToolbar2Tk = None  # type: ignore
    Figure = None  # type: ignore
    HAS_MATPLOTLIB = False

DETAIL_FIELDS = [
    ("test_id", "Test ID"),
    ("vehicle_id", "Vehicle ID"),
    ("test_date", "Test Date"),
    ("test_class", "Test Class"),
    ("test_type", "Test Type"),
    ("test_result", "Test Result"),
    ("test_mileage", "Test Mileage"),
    ("postcode_area", "Postcode Area"),
    ("make", "Make"),
    ("model", "Model"),
    ("colour", "Colour"),
    ("fuel_type", "Fuel Type"),
    ("cylinder_capacity", "Cylinder Capacity (cc)"),
    ("first_use_date", "First Use Date"),
]


class MOTAppGUI:
    """Distributed MOT Database & Visualization Desktop Application."""

    def __init__(self, coordinator: Any) -> None:
        self.coordinator = coordinator
        self.root = tk.Tk()
        self.root.title("COMP 410 — Distributed MOT Database & Visualization (MPI Cluster)")
        self.root.geometry("1260x820")
        self.root.minsize(1040, 680)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self._current_rows: List[Dict[str, Any]] = []
        self._detail_vars: Dict[str, tk.StringVar] = {}
        self._last_analytics_resp: Any = None

        self._build_layout()
        self._refresh_cluster_ping()

    def _build_layout(self) -> None:
        # Top Cluster Status Banner
        top_bar = ttk.Frame(self.root, padding=(10, 6))
        top_bar.pack(fill=tk.X)
        self.cluster_banner_var = tk.StringVar(value="Cluster: Initializing...")
        ttk.Label(
            top_bar,
            textvariable=self.cluster_banner_var,
            font=("TkDefaultFont", 10, "bold"),
        ).pack(side=tk.LEFT)
        ttk.Button(top_bar, text="Ping Cluster", command=self._refresh_cluster_ping).pack(
            side=tk.RIGHT
        )

        # Notebook Tabs
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 6))

        self.search_tab = ttk.Frame(self.notebook, padding=10)
        self.analytics_tab = ttk.Frame(self.notebook, padding=10)
        self.cluster_tab = ttk.Frame(self.notebook, padding=10)

        self.notebook.add(self.search_tab, text="1. Basic Search & Display")
        self.notebook.add(self.analytics_tab, text="2. Analysis & Reporting (Charts)")
        self.notebook.add(self.cluster_tab, text="3. Cluster Status & Benchmarks")

        self._build_search_tab()
        self._build_analytics_tab()
        self._build_cluster_tab()

        # Bottom Timing Strip
        bottom_bar = ttk.Frame(self.root, padding=(10, 4))
        bottom_bar.pack(fill=tk.X)
        self.timing_var = tk.StringVar(value="Ready.")
        ttk.Label(bottom_bar, textvariable=self.timing_var, relief=tk.SUNKEN, anchor=tk.W).pack(
            fill=tk.X
        )

    # ------------------------------------------------------------------
    # Tab 1: Basic Search & Display
    # ------------------------------------------------------------------
    def _build_search_tab(self) -> None:
        filter_frame = ttk.LabelFrame(self.search_tab, text="Search Criteria", padding=8)
        filter_frame.pack(fill=tk.X, pady=(0, 8))

        self.make_var = tk.StringVar()
        self.model_var = tk.StringVar()
        self.year_var = tk.StringVar()
        self.min_mi_var = tk.StringVar()
        self.max_mi_var = tk.StringVar()
        self.strict_max_var = tk.BooleanVar(value=False)
        self.exact_match_var = tk.BooleanVar(value=True)
        self.limit_var = tk.StringVar(value="500")

        row0 = ttk.Frame(filter_frame)
        row0.pack(fill=tk.X, pady=2)
        for label, var, width in [
            ("Make:", self.make_var, 16),
            ("Model:", self.model_var, 18),
            ("First Use Year:", self.year_var, 8),
            ("Min Mileage:", self.min_mi_var, 10),
            ("Max Mileage:", self.max_mi_var, 10),
            ("Limit:", self.limit_var, 6),
        ]:
            ttk.Label(row0, text=label).pack(side=tk.LEFT, padx=(4, 2))
            ttk.Entry(row0, textvariable=var, width=width).pack(side=tk.LEFT, padx=(0, 8))

        row1 = ttk.Frame(filter_frame)
        row1.pack(fill=tk.X, pady=(4, 2))
        ttk.Checkbutton(
            row1, text="Strict Max (< instead of <=)", variable=self.strict_max_var
        ).pack(side=tk.LEFT, padx=(4, 12))
        ttk.Checkbutton(
            row1, text="Exact Make/Model Match", variable=self.exact_match_var
        ).pack(side=tk.LEFT, padx=(0, 16))
        ttk.Button(row1, text="Search Cluster", command=self._run_search).pack(
            side=tk.LEFT, padx=4
        )
        ttk.Button(row1, text="Clear", command=self._clear_search).pack(side=tk.LEFT, padx=4)

        # One-click presets matching the 6 required screenshot queries
        preset_frame = ttk.LabelFrame(
            self.search_tab, text="Required Spec Query Presets (One-Click)", padding=6
        )
        preset_frame.pack(fill=tk.X, pady=(0, 8))

        presets = [
            ("1. BMW 3 Series", {"make": "BMW", "model": "3 SERIES"}),
            ("2. Ford Focus (2014)", {"make": "FORD", "model": "FOCUS", "year": "2014"}),
            ("3. VW (100k–120k mi)", {"make": "VOLKSWAGEN", "min_mi": "100000", "max_mi": "120000"}),
            ("4. 2015 & < 2k mi", {"year": "2015", "max_mi": "2000", "strict": True}),
            ("5. Mileage < -1", {"max_mi": "-1", "strict": True}),
            ("6. First Used 2055", {"year": "2055"}),
        ]
        for label, cfg in presets:
            ttk.Button(
                preset_frame,
                text=label,
                command=lambda c=cfg: self._apply_search_preset(c),
            ).pack(side=tk.LEFT, padx=3)

        # Split pane: Results table (left) + Selected Test Details (right)
        paned = ttk.PanedWindow(self.search_tab, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True)

        left_frame = ttk.LabelFrame(paned, text="Matching MOT Tests", padding=6)
        right_frame = ttk.LabelFrame(paned, text="Selected Test — Full Details (All 14 Fields)", padding=10)
        paned.add(left_frame, weight=3)
        paned.add(right_frame, weight=2)

        self.search_summary_var = tk.StringVar(value="Enter search criteria and click Search Cluster.")
        ttk.Label(left_frame, textvariable=self.search_summary_var, font=("TkDefaultFont", 9, "bold")).pack(
            anchor=tk.W, pady=(0, 4)
        )

        cols = ("test_id", "make", "model", "first_use_date", "test_mileage", "test_result", "test_date")
        self.tree = ttk.Treeview(left_frame, columns=cols, show="headings", selectmode="browse")
        widths = {
            "test_id": 100,
            "make": 115,
            "model": 135,
            "first_use_date": 105,
            "test_mileage": 95,
            "test_result": 75,
            "test_date": 100,
        }
        for col in cols:
            self.tree.heading(col, text=col)
            self.tree.column(col, width=widths[col], anchor=tk.W)

        yscroll = ttk.Scrollbar(left_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=yscroll.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        yscroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.bind("<<TreeviewSelect>>", self._on_row_select)

        # Detail panel grid
        self.detail_status_var = tk.StringVar(value="No row selected.")
        ttk.Label(
            right_frame, textvariable=self.detail_status_var, foreground="#1f4e78", wraplength=380
        ).grid(row=0, column=0, columnspan=2, sticky=tk.W, pady=(0, 8))

        for idx, (key, label) in enumerate(DETAIL_FIELDS, start=1):
            ttk.Label(right_frame, text=f"{label}:", font=("TkDefaultFont", 9, "bold")).grid(
                row=idx, column=0, sticky=tk.W, pady=2, padx=(0, 8)
            )
            var = tk.StringVar(value="—")
            self._detail_vars[key] = var
            ttk.Label(right_frame, textvariable=var).grid(row=idx, column=1, sticky=tk.W, pady=2)

    def _apply_search_preset(self, cfg: Dict[str, Any]) -> None:
        self.make_var.set(cfg.get("make", ""))
        self.model_var.set(cfg.get("model", ""))
        self.year_var.set(cfg.get("year", ""))
        self.min_mi_var.set(cfg.get("min_mi", ""))
        self.max_mi_var.set(cfg.get("max_mi", ""))
        self.strict_max_var.set(bool(cfg.get("strict", False)))
        self.exact_match_var.set(True)
        self._run_search()

    def _clear_search(self) -> None:
        self.make_var.set("")
        self.model_var.set("")
        self.year_var.set("")
        self.min_mi_var.set("")
        self.max_mi_var.set("")
        self.strict_max_var.set(False)
        self.tree.delete(*self.tree.get_children())
        self._current_rows = []
        self._clear_details("Search cleared.")

    def _clear_details(self, message: str) -> None:
        self.detail_status_var.set(message)
        for var in self._detail_vars.values():
            var.set("—")

    @staticmethod
    def _parse_int_field(raw: str, name: str) -> Optional[int]:
        s = raw.strip()
        if not s:
            return None
        try:
            return int(s)
        except ValueError as exc:
            raise ValueError(f"{name} must be an integer (got '{s}').") from exc

    def _run_search(self) -> None:
        try:
            criteria = QueryCriteria(
                make=self.make_var.get().strip() or None,
                model=self.model_var.get().strip() or None,
                first_use_year=self._parse_int_field(self.year_var.get(), "First Use Year"),
                min_mileage=self._parse_int_field(self.min_mi_var.get(), "Min Mileage"),
                max_mileage=self._parse_int_field(self.max_mi_var.get(), "Max Mileage"),
                max_mileage_strict=bool(self.strict_max_var.get()),
                exact_match=bool(self.exact_match_var.get()),
                limit=self._parse_int_field(self.limit_var.get(), "Limit") or 500,
            )
        except ValueError as err:
            messagebox.showerror("Invalid Input", str(err))
            return

        resp = self.coordinator.search(criteria)
        self._current_rows = resp.rows
        self.tree.delete(*self.tree.get_children())

        for idx, row in enumerate(resp.rows):
            self.tree.insert(
                "",
                tk.END,
                iid=str(idx),
                values=(
                    row.get("test_id"),
                    row.get("make"),
                    row.get("model"),
                    row.get("first_use_date") or "",
                    row.get("test_mileage") if row.get("test_mileage") is not None else "",
                    row.get("test_result"),
                    row.get("test_date") or "",
                ),
            )

        cache_tag = " [CACHE]" if resp.from_cache else ""
        self.search_summary_var.set(
            f"Showing {len(resp.rows):,} of {resp.total_matches:,} matching tests across cluster{cache_tag}."
        )
        self._update_timing_bar("Search", resp.total_elapsed_ms, resp.node_metrics, resp.from_cache)

        if resp.rows:
            self.tree.selection_set("0")
            self.tree.focus("0")
            self._populate_details(resp.rows[0])
        else:
            self._clear_details(
                "0 matching records found across all cluster shards "
                "(invalid negative mileage / future dates are filtered during data cleaning)."
            )

    def _on_row_select(self, _event: Any) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        idx = int(sel[0])
        if 0 <= idx < len(self._current_rows):
            self._populate_details(self._current_rows[idx])

    def _populate_details(self, row: Dict[str, Any]) -> None:
        self.detail_status_var.set(f"Displaying full details for test_id={row.get('test_id')}:")
        for key, _label in DETAIL_FIELDS:
            val = row.get(key)
            self._detail_vars[key].set("—" if val is None or val == "" else str(val))

    # ------------------------------------------------------------------
    # Tab 2: Analysis & Reporting (Matplotlib)
    # ------------------------------------------------------------------
    def _build_analytics_tab(self) -> None:
        ctrl_frame = ttk.LabelFrame(self.analytics_tab, text="Pass-Rate Report Controls", padding=8)
        ctrl_frame.pack(fill=tk.X, pady=(0, 8))

        self.an_make_var = tk.StringVar(value="PEUGEOT")
        self.an_model_var = tk.StringVar(value="207")
        self.an_mode_var = tk.StringVar(value="age")

        row0 = ttk.Frame(ctrl_frame)
        row0.pack(fill=tk.X, pady=2)
        ttk.Label(row0, text="Make:").pack(side=tk.LEFT, padx=(4, 2))
        ttk.Entry(row0, textvariable=self.an_make_var, width=16).pack(side=tk.LEFT, padx=(0, 10))
        ttk.Label(row0, text="Model:").pack(side=tk.LEFT, padx=(4, 2))
        ttk.Entry(row0, textvariable=self.an_model_var, width=18).pack(side=tk.LEFT, padx=(0, 12))

        ttk.Radiobutton(
            row0, text="Pass Rate by Age (Years)", variable=self.an_mode_var, value="age"
        ).pack(side=tk.LEFT, padx=6)
        ttk.Radiobutton(
            row0, text="Pass Rate by Mileage (10k-mi bins)", variable=self.an_mode_var, value="mileage"
        ).pack(side=tk.LEFT, padx=6)

        ttk.Button(row0, text="Generate Chart", command=self._run_analytics).pack(side=tk.LEFT, padx=8)
        ttk.Button(row0, text="Save Chart PNG", command=self._save_chart_png).pack(side=tk.LEFT, padx=4)

        preset_row = ttk.Frame(ctrl_frame)
        preset_row.pack(fill=tk.X, pady=(6, 0))
        ttk.Label(preset_row, text="Required Spec Reports:").pack(side=tk.LEFT, padx=(4, 8))
        for label, mk, md, mode in [
            ("1. Peugeot 207 by Age", "PEUGEOT", "207", "age"),
            ("2. Kia Rio by Age", "KIA", "RIO", "age"),
            ("3. Ferrari 458 by Mileage", "FERRARI", "458", "mileage"),
        ]:
            ttk.Button(
                preset_row,
                text=label,
                command=lambda a=mk, b=md, m=mode: self._apply_analytics_preset(a, b, m),
            ).pack(side=tk.LEFT, padx=4)

        chart_frame = ttk.LabelFrame(self.analytics_tab, text="Matplotlib Output", padding=6)
        chart_frame.pack(fill=tk.BOTH, expand=True)

        if HAS_MATPLOTLIB and Figure is not None:
            self.figure = Figure(figsize=(8.5, 4.8), dpi=100)
            self.ax = self.figure.add_subplot(111)
            self.canvas = FigureCanvasTkAgg(self.figure, master=chart_frame)
            self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
            toolbar = NavigationToolbar2Tk(self.canvas, chart_frame)
            toolbar.update()
        else:
            self.figure = None
            self.ax = None
            self.canvas = None
            ttk.Label(
                chart_frame,
                text="Matplotlib is not installed in this Python environment.\n"
                "Install python3-matplotlib (Ubuntu) or `pip install matplotlib` to view charts.",
                justify=tk.CENTER,
            ).pack(expand=True)

    def _apply_analytics_preset(self, make: str, model: str, mode: str) -> None:
        self.an_make_var.set(make)
        self.an_model_var.set(model)
        self.an_mode_var.set(mode)
        self._run_analytics()

    def _run_analytics(self) -> None:
        make = self.an_make_var.get().strip()
        model = self.an_model_var.get().strip()
        mode = self.an_mode_var.get()
        if not make or not model:
            messagebox.showwarning("Missing Input", "Please enter both Make and Model.")
            return

        resp = self.coordinator.analytics(make, model, mode)
        self._last_analytics_resp = resp
        if self.ax is not None and self.canvas is not None:
            PassRateAnalyzer.render_chart(self.ax, resp)
            self.figure.tight_layout()
            self.canvas.draw()
        self._update_timing_bar(
            f"Analytics ({resp.make} {resp.model})",
            resp.total_elapsed_ms,
            resp.node_metrics,
            resp.from_cache,
        )

    def _save_chart_png(self) -> None:
        if self.figure is None:
            messagebox.showerror("Unavailable", "Matplotlib is not available.")
            return
        os.makedirs("./screenshots", exist_ok=True)
        resp = self._last_analytics_resp
        default_name = "pass_rate_chart.png"
        if resp is not None:
            slug = f"{resp.make}_{resp.model}_{resp.mode}".lower().replace(" ", "_")
            default_name = f"report_{slug}.png"
        out_path = filedialog.asksaveasfilename(
            initialdir="./screenshots",
            initialfile=default_name,
            defaultextension=".png",
            filetypes=[("PNG Image", "*.png")],
        )
        if out_path:
            self.figure.savefig(out_path, dpi=150)
            messagebox.showinfo("Saved", f"Chart exported to:\n{out_path}")

    # ------------------------------------------------------------------
    # Tab 3: Cluster Status & Benchmarks
    # ------------------------------------------------------------------
    def _build_cluster_tab(self) -> None:
        btn_row = ttk.Frame(self.cluster_tab)
        btn_row.pack(fill=tk.X, pady=(0, 8))
        ttk.Button(btn_row, text="Refresh Node Inventory", command=self._refresh_cluster_ping).pack(
            side=tk.LEFT, padx=(0, 8)
        )
        ttk.Button(
            btn_row, text="Run Local vs Cluster Benchmark", command=self._run_benchmark
        ).pack(side=tk.LEFT)

        nodes_frame = ttk.LabelFrame(self.cluster_tab, text="Active MPI Cluster Nodes", padding=6)
        nodes_frame.pack(fill=tk.X, pady=(0, 8))

        cols = ("rank", "hostname", "ip", "vehicles", "tests", "db_size_mb")
        self.nodes_tree = ttk.Treeview(nodes_frame, columns=cols, show="headings", height=5)
        for c in cols:
            self.nodes_tree.heading(c, text=c)
            self.nodes_tree.column(c, width=150, anchor=tk.W)
        self.nodes_tree.pack(fill=tk.X)

        bench_frame = ttk.LabelFrame(
            self.cluster_tab, text="Benchmark Output (Rank 0 Shard vs Full MPI Cluster)", padding=6
        )
        bench_frame.pack(fill=tk.BOTH, expand=True)
        self.bench_text = tk.Text(bench_frame, height=14, font=("Courier", 10))
        self.bench_text.pack(fill=tk.BOTH, expand=True)

    def _refresh_cluster_ping(self) -> None:
        try:
            metrics = self.coordinator.ping()
        except Exception as err:
            self.cluster_banner_var.set(f"Cluster Error: {err}")
            return

        self.nodes_tree.delete(*self.nodes_tree.get_children())
        total_tests = 0
        total_vehicles = 0
        for m in metrics:
            total_tests += m.test_count
            total_vehicles += m.vehicle_count
            self.nodes_tree.insert(
                "",
                tk.END,
                values=(
                    m.rank,
                    m.hostname,
                    m.ip,
                    f"{m.vehicle_count:,}",
                    f"{m.test_count:,}",
                    f"{m.db_size_mb:.2f}",
                ),
            )

        self.cluster_banner_var.set(
            f"MPI Cluster Online: {len(metrics)} node(s) | "
            f"Total Sharded Tests: {total_tests:,} | Total Vehicles: {total_vehicles:,}"
        )

    def _run_benchmark(self) -> None:
        self.bench_text.delete("1.0", tk.END)
        self.bench_text.insert(tk.END, "Running uncached benchmark across cluster...\n")
        self.root.update_idletasks()
        rows = self.coordinator.run_benchmark()
        self.bench_text.delete("1.0", tk.END)
        header = f"{'Benchmark':<34} {'Nodes':>5} {'Rank0 Shard (ms)':>18} {'Cluster (ms)':>14} {'Matches':>10}\n"
        self.bench_text.insert(tk.END, header + "-" * len(header) + "\n")
        for r in rows:
            line = (
                f"{r['benchmark']:<34} {r['world_size']:>5} "
                f"{r['rank0_shard_ms']:>18.2f} {r['cluster_total_ms']:>14.2f} {r['matches']:>10,}\n"
            )
            self.bench_text.insert(tk.END, line)

    def _update_timing_bar(
        self, op_name: str, total_ms: float, node_metrics: List[Any], from_cache: bool
    ) -> None:
        parts = [f"Rank {m.rank} ({m.hostname}): {m.elapsed_ms:.1f} ms [{m.row_count:,}]" for m in node_metrics]
        cache_note = " (from LRU cache)" if from_cache else ""
        self.timing_var.set(
            f"{op_name} Total: {total_ms:.2f} ms{cache_note}  |  " + "  |  ".join(parts)
        )

    def _on_close(self) -> None:
        try:
            self.coordinator.shutdown()
        finally:
            self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()
