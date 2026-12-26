"""Daily insulin totals chart — bolus + basal bars per calendar day.

Bolus is the sum of delivered units per day. Basal comes from
``ingestion.view_data.basal_by_day``, which counts nothing while the pump was
suspended or had no basal record.
"""

from __future__ import annotations

from datetime import date

import pandas as pd
import plotly.graph_objects as go

from apps.local.dates import iter_dates_in_window
from ingestion.view_data import basal_by_day

C_BOLUS = "#1565C0"
C_BASAL = "#90A4AE"


def _daily_totals(
    df: pd.DataFrame, value_col: str, dates: list[date]
) -> list[float]:
    """Sum ``value_col`` per calendar day, zero-filled."""
    if df.empty or "timestamp" not in df.columns or value_col not in df.columns:
        return [0.0] * len(dates)
    ts = pd.to_datetime(df["timestamp"])
    sums = df[value_col].astype(float).groupby(ts.dt.date).sum()
    return [float(sums.get(d, 0.0)) for d in dates]


def build_plotly_insulin_figure(
    bolus: pd.DataFrame,
    basal: pd.DataFrame,
    suspension: pd.DataFrame | None = None,
    *,
    end_date: date,
    days: int = 30,
) -> go.Figure:
    """Grouped daily bolus/basal totals for the trailing ``days`` window."""
    dates = iter_dates_in_window(end_date, days)
    bolus_y = _daily_totals(bolus, "insulin_units", dates)
    basal_y = basal_by_day(
        {"basal": basal, "suspension": suspension}, dates
    )["units"].tolist()

    fig = go.Figure()
    for name, ys, color in (
        ("Bolus", bolus_y, C_BOLUS),
        ("Basal", basal_y, C_BASAL),
    ):
        fig.add_trace(
            go.Bar(
                x=[d.isoformat() for d in dates],
                y=ys,
                name=name,
                marker_color=color,
                hovertemplate=(
                    "<b>%{x}</b><br>" + name + " <b>%{y:.1f} U</b><extra></extra>"
                ),
            )
        )
    fig.update_layout(
        barmode="group",
        height=380,
        margin=dict(l=55, r=30, t=30, b=50),
        hovermode="closest",
        plot_bgcolor="white",
        paper_bgcolor="white",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
    )
    fig.update_xaxes(
        title_text="Date",
        showgrid=True, gridcolor="rgba(0,0,0,0.05)",
    )
    fig.update_yaxes(
        title_text="Insulin (U)",
        rangemode="tozero",
        showgrid=True, gridcolor="rgba(0,0,0,0.05)",
    )
    return fig
