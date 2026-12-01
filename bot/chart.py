from __future__ import annotations

import io
import logging
from datetime import datetime

from bot.reporter import _fmt

logger = logging.getLogger(__name__)


def render_chart(series: dict[str, list[tuple[datetime, int]]]) -> bytes | None:
    """Render a stacked line chart (one subplot per platform) as PNG bytes.

    Returns None when matplotlib is unavailable or there is not enough data
    (fewer than 2 points everywhere), so callers can silently skip the photo.

    The object API, not pyplot: this runs in a worker thread, and the
    scheduled report and the «🖼 График» button can render at the same time;
    pyplot keeps one global current figure and is not thread-safe.
    """
    try:
        import matplotlib.dates as mdates
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
        from matplotlib.ticker import MaxNLocator
    except ImportError:
        logger.warning("matplotlib not installed — chart skipped")
        return None

    plotted = {label: pts for label, pts in series.items() if len(pts) >= 2}
    if not plotted:
        return None

    fig = Figure(figsize=(8, 2.2 * len(plotted)))
    FigureCanvasAgg(fig)
    axes = fig.subplots(len(plotted), 1, sharex=True, squeeze=False)

    for ax, (label, pts) in zip(axes[:, 0], plotted.items(), strict=True):
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        ax.plot(xs, ys, marker="o", markersize=3, linewidth=1.5)
        ax.set_title(f"{label} — {_fmt(ys[-1])}", fontsize=10, loc="left")
        ax.grid(True, alpha=0.3)
        ax.margins(y=0.15)
        ax.ticklabel_format(axis="y", style="plain")
        # Followers are whole: a flat line of 180–181 got ticks of 180.25, 180.50… (until 1.23.0).
        ax.yaxis.set_major_locator(MaxNLocator(integer=True))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m"))

    fig.autofmt_xdate()
    fig.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150)
    return buf.getvalue()
