"""Pass-rate partial reduction and Matplotlib chart rendering."""

from __future__ import annotations

from typing import Any, Dict, List

from src.models import AnalyticsResponse, NodeMetrics


class PassRateAnalyzer:
    """Reduces per-node partial bucket counts and renders Matplotlib line charts."""

    @staticmethod
    def merge_partials(
        make: str,
        model: str,
        mode: str,
        partials_list: List[Dict[int, List[int]]],
        total_elapsed_ms: float = 0.0,
        node_metrics: List[NodeMetrics] | None = None,
    ) -> AnalyticsResponse:
        """Sum [p, prs, f, total] across all MPI nodes and compute exact pass rates."""
        combined: Dict[int, List[int]] = {}
        for node_partials in partials_list:
            for bucket, counts in node_partials.items():
                b = int(bucket)
                if b not in combined:
                    combined[b] = [0, 0, 0, 0]
                combined[b][0] += int(counts[0])
                combined[b][1] += int(counts[1])
                combined[b][2] += int(counts[2])
                combined[b][3] += int(counts[3])

        sorted_buckets = sorted(combined.keys())
        labels: List[str] = []
        pass_rates: List[float] = []
        strict_pass_rates: List[float] = []
        counts_out: List[int] = []
        total_tests = 0

        for b in sorted_buckets:
            p, prs, _f, total = combined[b]
            if total <= 0:
                continue
            total_tests += total
            rate = ((p + prs) / total) * 100.0
            strict_rate = (p / total) * 100.0
            if mode == "age":
                labels.append(f"{b} yr" if b == 1 else f"{b} yrs")
            else:
                k_start = b // 1000
                k_end = (b + 10000) // 1000
                labels.append(f"{k_start}k-{k_end}k")
            pass_rates.append(round(rate, 2))
            strict_pass_rates.append(round(strict_rate, 2))
            counts_out.append(total)

        return AnalyticsResponse(
            make=make,
            model=model,
            mode=mode,
            buckets=[b for b in sorted_buckets if combined[b][3] > 0],
            labels=labels,
            pass_rates=pass_rates,
            strict_pass_rates=strict_pass_rates,
            counts=counts_out,
            total_tests=total_tests,
            total_elapsed_ms=round(total_elapsed_ms, 2),
            node_metrics=node_metrics or [],
        )

    @staticmethod
    def render_chart(ax: Any, response: AnalyticsResponse) -> None:
        """Render a pass-rate line chart onto a Matplotlib Axes instance."""
        ax.clear()
        mode_title = "Vehicle Age (Years)" if response.mode == "age" else "Mileage (10,000-Mile Intervals)"
        ax.set_title(
            f"{response.make} {response.model} — MOT Pass Rate by {mode_title}\n"
            f"(Total Valid Tests: {response.total_tests:,} | Pass = P + PRS)",
            fontsize=11,
            fontweight="bold",
            pad=10,
        )

        if not response.labels:
            ax.text(
                0.5,
                0.5,
                f"No valid MOT test data found for {response.make} {response.model}.",
                ha="center",
                va="center",
                fontsize=11,
                color="#666666",
                transform=ax.transAxes,
            )
            ax.set_ylim(0, 100)
            ax.grid(True, linestyle="--", alpha=0.4)
            return

        x = list(range(len(response.labels)))
        ax.plot(
            x,
            response.pass_rates,
            marker="o",
            linewidth=2.2,
            markersize=5,
            color="#1f77b4",
            label="Overall Pass Rate (P + PRS %)",
        )
        ax.plot(
            x,
            response.strict_pass_rates,
            marker="s",
            linewidth=1.4,
            linestyle="--",
            markersize=4,
            color="#2ca02c",
            alpha=0.85,
            label="Clean Pass Rate (P only %)",
        )

        ax.set_xticks(x)
        ax.set_xticklabels(response.labels, rotation=40 if len(x) > 8 else 0, ha="right" if len(x) > 8 else "center", fontsize=8.5)
        ax.set_ylim(0, 105)
        ax.set_ylabel("Pass Rate (%)", fontsize=10)
        ax.set_xlabel(mode_title, fontsize=10)
        ax.grid(True, linestyle="--", alpha=0.45)
        ax.legend(loc="lower left", fontsize=8.5)

        # Annotate first, peak, and last points when readable
        if len(x) <= 18:
            for xi, yi in zip(x, response.pass_rates):
                ax.annotate(
                    f"{yi:.1f}%",
                    (xi, yi),
                    textcoords="offset points",
                    xytext=(0, 6),
                    ha="center",
                    fontsize=7.5,
                    color="#1f4e78",
                )
