"""Plotly charts. Colours come from a palette checked for colour-blind readers."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from .config import SEVERITIES, label

LIGHT = {"surface": "#ffffff", "ink": "#191919", "muted": "#666666", "grid": "#e7e7e7", "axis": "#c2c2c2",
         "series": ["#257de0", "#f47230"], "neutral": "#8a8f94"}
DARK = {"surface": "#191919", "ink": "#efefef", "muted": "#9c9c9c", "grid": "#303030", "axis": "#474747",
        "series": ["#338ced", "#e76624"], "neutral": "#8a8f94"}
SEVERITY_COLORS = {"medium": "#fbb315", "high": "#f18a59", "critical": "#dc3c3d"}


def tokens() -> dict:
    return DARK if st.context.theme.type == "dark" else LIGHT


def _show(fig: go.Figure, key: str, height: int, right: int = 12) -> None:
    t = tokens()
    fig.update_layout(
        height=height, margin=dict(l=4, r=right, t=8, b=4), dragmode=False,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="IBM Plex Sans, Segoe UI, sans-serif", size=13, color=t["muted"]),
        hoverlabel=dict(bgcolor=t["surface"], bordercolor=t["axis"], font=dict(color=t["ink"])),
        legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0, traceorder="normal"),
    )
    axis = dict(gridcolor=t["grid"], linecolor=t["axis"], zeroline=False, automargin=True, fixedrange=True)
    fig.update_xaxes(**axis)
    fig.update_yaxes(**axis)
    st.plotly_chart(fig, theme=None, key=key, config={"displayModeBar": False})


def _ranked_bars(names, values, key: str, colors=None, digits: int = 0) -> None:
    """Horizontal bars with the value at each tip. The last name is drawn at the top."""
    t = tokens()
    fig = go.Figure(go.Bar(
        x=list(values), y=list(names), orientation="h", width=0.45,
        marker=dict(color=colors or t["series"][0], cornerradius=3),
        text=[f"{v:.{digits}f}" for v in values], textposition="outside",
        textfont=dict(color=t["ink"], size=14), cliponaxis=False,
        hovertemplate=f"%{{y}}: %{{x:.{digits}f}}<extra></extra>",
    ))
    fig.update_xaxes(visible=False, range=[0, max([*values, 0.001]) * 1.15])
    fig.update_yaxes(showgrid=False)
    _show(fig, key, 44 * len(values) + 24)


def daily_inspections(daily: list[dict], key: str) -> None:
    """Inspections per day, split into normal and anomalous."""
    t, frame = tokens(), pd.DataFrame(daily)
    fig = go.Figure()
    for field, name, color in [("normal", "Normal", t["series"][0]), ("anomalous", "Anomalous", t["series"][1])]:
        fig.add_bar(
            x=pd.to_datetime(frame["date"]), y=frame[field], name=name, width=0.5 * 86_400_000,
            marker=dict(color=color, line=dict(color=t["surface"], width=1)),
            hovertemplate="%{y} " + name.lower() + "<extra></extra>",
        )
    fig.update_layout(barmode="stack", hovermode="x unified")
    fig.update_xaxes(showgrid=False, tickformat="%d %b", nticks=7)
    fig.update_yaxes(rangemode="tozero", nticks=5, tickformat="d")
    _show(fig, key, 280)


def severity_distribution(severity: dict[str, int], key: str) -> None:
    """Active incidents by severity, most severe at the top."""
    _ranked_bars(
        [label(name) for name in SEVERITIES], [severity.get(name, 0) for name in SEVERITIES], key,
        colors=[SEVERITY_COLORS.get(name, tokens()["neutral"]) for name in SEVERITIES],
    )


def anomalies_by_machine(rows: list[dict], key: str) -> None:
    """Flagged inspections per machine, highest first."""
    counts = pd.Series([r["asset_name"] for r in rows if r.get("is_anomaly")]).value_counts().sort_values()
    _ranked_bars(counts.index, counts.tolist(), key)


def images_by_category(frame: pd.DataFrame, key: str) -> None:
    """Normal and defective images per dataset category, as stacked horizontal bars."""
    t = tokens()
    fig = go.Figure()
    for field, name, color in [("normal", "Normal", t["series"][0]), ("anomaly", "Defective", t["series"][1])]:
        fig.add_bar(
            y=frame["category"], x=frame[field], name=name, orientation="h", width=0.6,
            marker=dict(color=color, line=dict(color=t["surface"], width=1)),
            hovertemplate="%{x} " + name.lower() + "<extra></extra>",
        )
    fig.update_layout(barmode="stack", hovermode="y unified")
    fig.update_xaxes(rangemode="tozero", nticks=6, tickformat="d")
    fig.update_yaxes(showgrid=False, autorange="reversed")
    _show(fig, key, 28 * len(frame) + 70)


def experiment_metric(rows: list[dict], metric: str, key: str, digits: int = 3) -> None:
    """Mean of one measured metric per method. Only called with imported results."""
    means = pd.DataFrame(rows).groupby("method")[metric].mean().sort_values()
    _ranked_bars(means.index, means.tolist(), key, digits=digits)


def score_history(rows: list[dict], threshold: float | None, key: str) -> None:
    """Anomaly scores over time for one machine, with its decision threshold."""
    t, frame = tokens(), pd.DataFrame(rows)
    frame["created_at"] = pd.to_datetime(frame["created_at"], utc=True, format="ISO8601")
    frame = frame.sort_values("created_at")
    fig = go.Figure(go.Scatter(
        x=frame["created_at"], y=frame["score"], mode="lines+markers", line=dict(color=t["series"][0], width=2),
        marker=dict(size=9, color=t["series"][0], line=dict(color=t["surface"], width=2)),
        customdata=frame["id"], hovertemplate="%{customdata}<br>Score %{y:.2f}<extra></extra>",
    ))
    if threshold is not None:
        fig.add_hline(
            y=threshold, line=dict(color=t["muted"], width=1.5, dash="6px,4px"),
        )
        # Named in the right margin so the label never crosses the data.
        fig.add_annotation(
            text=f"Threshold<br>{threshold:.2f}", x=1.01, xref="paper", xanchor="left", y=threshold,
            showarrow=False, align="left", font=dict(color=t["muted"]),
        )
    fig.update_xaxes(showgrid=False, tickformat="%d %b", nticks=7)
    fig.update_yaxes(rangemode="tozero", nticks=6)
    _show(fig, key, 260, right=12 if threshold is None else 76)


def video_timeline(frames: list[dict], threshold: float, key: str) -> None:
    """The score of every checked frame. Shaded where a replay video shows a defective product."""
    t = tokens()
    seconds, scores = [f["timestamp_ms"] / 1000 for f in frames], [f["score"] for f in frames]
    fig = go.Figure(go.Scatter(x=seconds, y=scores, mode="lines", line=dict(color=t["axis"], width=1.5),
                               hoverinfo="skip", showlegend=False))
    for flagged, name, color, symbol in [(False, "Looks normal", t["series"][0], "circle"),
                                         (True, "Flagged", t["series"][1], "diamond")]:
        mine = [(x, y) for x, y, f in zip(seconds, scores, frames) if f["is_anomaly"] == flagged]
        fig.add_scatter(
            x=[x for x, _ in mine], y=[y for _, y in mine], mode="markers", name=name, showlegend=True,
            marker=dict(size=10, color=color, symbol=symbol, line=dict(color=t["surface"], width=2)),
            hovertemplate="%{x:.1f} s<br>Score %{y:.2f}<extra></extra>",
        )
    gap = min((b - a for a, b in zip(seconds, seconds[1:])), default=1)
    defective = [x for x, f in zip(seconds, frames) if (f["details"].get("truth") or {}).get("is_anomaly")]
    for x in defective:
        fig.add_vrect(x0=x - gap / 2, x1=x + gap / 2, fillcolor=t["neutral"], opacity=0.18, line_width=0,
                      layer="below")
    if defective:  # the shading has no legend entry of its own
        fig.add_scatter(x=[None], y=[None], mode="markers", name="Really defective",
                        marker=dict(size=12, symbol="square", color=t["neutral"], opacity=0.4))
    fig.add_hline(y=threshold, line=dict(color=t["muted"], width=1.5, dash="6px,4px"))
    fig.add_annotation(
        text=f"Threshold<br>{threshold:.2f}", x=1.01, xref="paper", xanchor="left", y=threshold,
        showarrow=False, align="left", font=dict(color=t["muted"]),
    )
    fig.update_xaxes(showgrid=False, ticksuffix=" s", nticks=8)
    fig.update_yaxes(range=[0, 1.08], nticks=6)
    _show(fig, key, 280, right=76)
