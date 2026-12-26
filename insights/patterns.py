"""Decide which recurring patterns the period shows.

Each ``_check_*`` function returns a ``Candidate`` (enough data to judge) or a
``Skip`` (not enough, with the reason). ``find_patterns`` then applies the size
thresholds and the correction for having checked many patterns. The rules are
in ``docs/decisions/0401``.

Titles and caveats describe the data. They never name a cause or an action.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from core.metrics.settings import MetricSettings
from insights import episodes, stats
from insights.config import InsightsConfig
from insights.facts import Fact, show
from insights.tables import Frames

_CLEAR_P = 0.01


@dataclass(frozen=True)
class Example:
    """A real time span showing the pattern, chosen as typical, not extreme."""

    start: str
    end: str
    note: str


@dataclass(frozen=True)
class Skip:
    id: str
    kind: str
    reason: str


@dataclass
class Candidate:
    id: str
    kind: str
    title: str
    direction: str
    summary: str  # sentence with {{fact}} placeholders
    facts: list[Fact]
    large_enough: bool
    p: float | None  # None for lows, which skip the chance test
    caveats: list[str]
    examples: list[Example] = field(default_factory=list)
    clear: bool = False
    block: str | None = None


@dataclass
class Finding:
    candidate: Candidate
    strength: str
    adjusted_p: float | None


@dataclass
class PatternResult:
    findings: list[Finding]
    skipped: list[Skip]
    checked: int  # patterns with enough data to judge


def find_patterns(
    frames: Frames, cfg: InsightsConfig, *, window: str,
    metric_settings: MetricSettings = MetricSettings(),
) -> PatternResult:
    """Run every check and keep the patterns that pass."""
    ctx = _Context(frames, cfg, window, metric_settings)
    results: list[Candidate | Skip] = []
    for block in cfg.blocks:
        results.append(_check_block_high(ctx, block))
    for block in cfg.blocks:
        results.append(_check_block_low(ctx, block))
    results.append(_check_fasting_rise(ctx))
    results.append(_check_meal_spacing(ctx))
    for block in cfg.blocks:
        results.append(_check_meal_block(ctx, block))
    results.append(_check_late_bolus(ctx))
    results.append(_check_weekend(ctx))

    skipped = [r for r in results if isinstance(r, Skip)]
    candidates = [r for r in results if isinstance(r, Candidate)]
    tested = [c for c in candidates if c.p is not None]
    adjusted = dict(
        zip((c.id for c in tested), stats.benjamini_hochberg([c.p for c in tested]))
    )
    findings = []
    for c in candidates:
        q = adjusted.get(c.id)
        if not c.large_enough or (q is not None and q > cfg.false_discovery_rate):
            continue
        clear = c.clear if q is None else q <= _CLEAR_P
        findings.append(Finding(c, "clear" if clear else "moderate", q))
    # Lows first: they carry the most immediate risk.
    findings.sort(key=lambda f: (f.candidate.kind != "block_low", f.strength != "clear"))
    return PatternResult(findings, skipped, len(candidates))


class _Context:
    def __init__(self, frames: Frames, cfg: InsightsConfig, window: str, metrics: MetricSettings):
        self.cfg, self.window = cfg, window
        self.meal_window = metrics.meal_window_minutes
        self.lows = episodes.low_episodes(frames, cfg, metrics)
        # Every meal, including the evening before, to know which nights had food.
        self.all_meals = episodes.meals(frames, cfg, metrics)
        inside = (self.all_meals["meal_start"] >= frames.since) & (
            self.all_meals["meal_start"] < frames.until)
        self.meals = self.all_meals[inside] if len(self.all_meals) else self.all_meals
        g = pd.DataFrame({"bg": frames.glucose})
        g["date"] = g.index.date
        g["hour"] = g.index.hour
        block_by_hour = {h: cfg.block_of(h) for h in range(24)}
        g["block"] = g["hour"].map(block_by_hour)
        g["high"] = (g["bg"] > cfg.high) * 100.0
        self.g = g
        # Per day and block: share high, and whether coverage is good enough.
        grouped = g.groupby(["date", "block"])["high"]
        self.share = grouped.mean().unstack()
        hours = pd.Series({k: b - a for k, (a, b) in cfg.blocks.items()})
        self.coverage = grouped.size().unstack().div(hours * 12)
        self.share = self.share.reindex(columns=list(cfg.blocks))
        self.coverage = self.coverage.reindex(columns=list(cfg.blocks))

    def valid_days(self, block: str) -> pd.Index:
        c = self.coverage[block]
        return c.index[c >= self.cfg.min_block_coverage]

    def fact(self, id, label, value, unit, n, n_unit, source, method, anchors=(), display=None):
        return Fact(
            id=id, label=label, value=round(float(value), 2), unit=unit,
            display=display or show(value, unit), n=int(n), n_unit=n_unit,
            window=self.window, source=source, method=method, anchors=tuple(anchors),
        )

    def p_args(self) -> dict:
        return {"permutations": self.cfg.permutations}


def _hours(cfg: InsightsConfig, block: str) -> str:
    a, b = cfg.blocks[block]
    return f"{a:02d}:00 to {b:02d}:00"


def _span(date: dt.date, start_hour: int, end_hour: int, tz: str) -> tuple[str, str]:
    day = pd.Timestamp(date)
    start = (day + pd.Timedelta(hours=start_hour)).tz_localize(
        tz, ambiguous=True, nonexistent="shift_forward"
    )
    end = (day + pd.Timedelta(hours=end_hour)).tz_localize(
        tz, ambiguous=False, nonexistent="shift_forward"
    )
    return start.isoformat(), end.isoformat()


def _typical(values: pd.Series, k: int = 3) -> list:
    """Index labels of the ``k`` values closest to the median, in order."""
    return sorted((values - values.median()).abs().sort_values(kind="stable").index[:k])


# -- time of day --------------------------------------------------------------


def _check_block_high(ctx: _Context, block: str) -> Candidate | Skip:
    cfg, id = ctx.cfg, f"block_high.{block}"
    g = ctx.g[ctx.g["date"].isin(ctx.valid_days(block))]
    inside = g[g["block"] == block].groupby("date")["high"].mean()
    outside = g[g["block"] != block].groupby("date")["high"]
    rest_hours = 24 - (cfg.blocks[block][1] - cfg.blocks[block][0])
    outside = outside.mean()[outside.size() >= cfg.min_block_coverage * rest_hours * 12]
    both = pd.DataFrame({"in": inside, "out": outside}).dropna()
    if len(both) < cfg.min_days:
        return Skip(id, "block_high", _too_few("days", len(both), cfg.min_days))
    diff = both["in"] - both["out"]
    n = len(both)
    src, how = "cgm", f"median across days of the share of readings above {cfg.high:.0f} mg/dL"
    facts = [
        ctx.fact(f"{block}_high_share", f"Typical share of the {block} hours above range",
                 both["in"].median(), "%", n, "days", src, how, (block,)),
        ctx.fact("rest_high_share", "Typical share of the rest of the day above range",
                 both["out"].median(), "%", n, "days", src, how, ("rest of the day", "remainder of the day", "other hours", "other times")),
    ]
    examples = [
        Example(*_span(d, *cfg.blocks[block], cfg.tz), f"{both['in'][d]:.0f}% of this span above range")
        for d in _typical(both["in"])
    ]
    return Candidate(
        id, "block_high", f"More time above range {_when(block)} ({_hours(cfg, block)})", "higher",
        f"Glucose was above range for {{{{{block}_high_share}}}} of the {block} hours on a typical day, "
        "compared with {{rest_high_share}} for the rest of the day.",
        facts, both["in"].median() >= cfg.min_high_share * 100 and diff.mean() > 0,
        stats.sign_flip_p(diff, **ctx.p_args()),
        ["This describes when glucose ran high. It does not show why."],
        examples, block=block,
    )


def _check_block_low(ctx: _Context, block: str) -> Candidate | Skip:
    cfg, id = ctx.cfg, f"block_low.{block}"
    days = ctx.valid_days(block)
    if len(days) < cfg.min_days:
        return Skip(id, "block_low", _too_few("days", len(days), cfg.min_days))
    lows = ctx.lows
    if len(lows):
        starts = lows["start"]
        in_block = [cfg.block_of(t.hour) == block and t.date() in set(days) for t in starts]
        lows = lows[in_block]
    hit = lows["start"].map(lambda t: t.date()).nunique() if len(lows) else 0
    share = hit / len(days)
    nadir = lows["extreme_bg"].min() if len(lows) else cfg.low
    unit = "nights" if block == "overnight" else "days"
    facts = [
        ctx.fact(f"{block}_low_days", f"{unit.capitalize()} with a low in the {block}", hit, unit,
                 len(days), unit, "cgm", f"days with 15 minutes or more below {cfg.low:.0f} mg/dL",
                 ("low", "lows"), f"{hit} of {len(days)} {unit}"),
        ctx.fact(f"{block}_lowest", f"Lowest {block} reading during those lows", nadir, "mg/dL",
                 len(lows), "low episodes", "cgm", "lowest reading in the episodes", ("lowest", "minimum")),
    ]
    examples = [
        Example(r.start.isoformat(), r.end.isoformat(), f"low reaching {r.extreme_bg:.0f} mg/dL")
        for r in lows.tail(3).itertuples()
    ]
    return Candidate(
        id, "block_low", f"Repeated lows {_when(block)} ({_hours(cfg, block)})", "low",
        f"There was a low {_when(block)} on {{{{{block}_low_days}}}}, and the lowest reading was "
        f"{{{{{block}_lowest}}}}.",
        facts, hit >= cfg.min_low_days and share >= cfg.min_low_day_share, None,
        ["Lows are reported on few examples on purpose, so this may not continue.",
         "Pressure on a sensor during sleep can read falsely low."]
        if block == "overnight"
        else ["Lows are reported on few examples on purpose, so this may not continue."],
        examples, clear=share >= 0.5, block=block,
    )


def _check_fasting_rise(ctx: _Context) -> Candidate | Skip:
    cfg, id = ctx.cfg, "fasting_rise"
    g = ctx.g
    early = g[g["hour"].isin([2, 3])].groupby("date")["bg"]
    late = g[g["hour"].isin([5, 6])].groupby("date")["bg"]
    need = cfg.min_block_coverage * 24
    both = pd.DataFrame({
        "early": early.mean()[early.size() >= need], "late": late.mean()[late.size() >= need],
    }).dropna()
    # Any carb entry between 22:00 the evening before and 07:00 rules the night out.
    ate = {
        (t + pd.Timedelta(hours=2)).date()
        for t in ctx.all_meals["meal_start"]
        if t.hour >= 22 or t.hour < 7
    }
    both = both[[d not in ate for d in both.index]]
    if len(both) < cfg.min_days:
        return Skip(id, "fasting_rise", _too_few("nights without carbs", len(both), cfg.min_days))
    rise = both["late"] - both["early"]
    n = len(rise)
    facts = [
        ctx.fact("early_morning_rise", "Typical rise from the small hours to early morning",
                 rise.median(), "mg/dL", n, "nights", "cgm, requests",
                 "median of mean 05:00 to 07:00 minus mean 02:00 to 04:00, nights without carbs",
                 ("rose", "rise", "climbed")),
        ctx.fact("nights_rising", "Nights with a rise", int((rise > 0).sum()), "nights", n,
                 "nights", "cgm, requests", "nights where that difference was above zero",
                 ("nights",), f"{int((rise > 0).sum())} of {n} nights"),
    ]
    return Candidate(
        id, "fasting_rise", "Glucose rose before breakfast without food", "higher",
        "On nights with no carbs entered, glucose typically rose by {{early_morning_rise}} between "
        "the small hours and early morning, with a rise on {{nights_rising}}.",
        facts, rise.median() >= cfg.min_fasting_rise, stats.sign_flip_p(rise, **ctx.p_args()),
        ["Food eaten without a carb entry would look the same.",
         "Insulin delivered overnight was not taken into account."],
        [Example(*_span(d, 2, 7, cfg.tz), f"rose {rise[d]:.0f} mg/dL") for d in _typical(rise)],
        block="overnight",
    )


# -- meals --------------------------------------------------------------------


def _check_meal_spacing(ctx: _Context) -> Candidate | Skip:
    cfg, id = ctx.cfg, "meal_spacing"
    m = _clear_meals(ctx)
    m = m.assign(
        value=m["minutes_to_range"].fillna(ctx.meal_window),
        group=m["minutes_since_prev_meal"] <= cfg.close_meal_minutes,
    )
    w = f"{ctx.meal_window:.0f}"
    return _compare_meals(
        ctx, m, id=id, kind="meal_spacing", title="Slower recovery after closely spaced meals",
        direction="slower", unit="minutes", minimum=cfg.min_recovery_difference,
        a=("recovery_close_meals", "Time back in range after closely spaced meals",
           ("closely spaced", "close together")),
        b=("recovery_other_meals", "Time back in range after other meals",
           ("other meals", "otherwise", "the rest")),
        method=f"median minutes from the meal to the first reading in range after the peak, counted as {w} "
               f"when it stayed high for the whole {w} minutes",
        summary="Glucose typically took {{recovery_close_meals}} to get back in range after closely "
                "spaced meals, compared with {{recovery_other_meals}} after other meals.",
        caveats=["Closely spaced meals may also differ in size, food or time of day.",
                 "Glucose may already have been raised when the second meal began."],
        note="back in range after {:.0f} minutes", cap=ctx.meal_window,
    )


def _check_meal_block(ctx: _Context, block: str) -> Candidate | Skip:
    cfg = ctx.cfg
    m = _clear_meals(ctx)
    m = m.assign(
        value=m["peak_rise"],
        group=[cfg.block_of(t.hour) == block for t in m["meal_start"]],
    )
    return _compare_meals(
        ctx, m, id=f"meal_block.{block}", kind="meal_block",
        title=f"Larger rises after {block} meals", direction="higher", unit="mg/dL",
        minimum=cfg.min_rise_difference,
        a=(f"rise_{block}_meals", f"Typical peak rise after {block} meals", (f"{block} meals", f"{block} meal")),
        b=("rise_other_meals", "Typical peak rise after other meals", ("other meals", "otherwise", "the rest")),
        method="median of highest glucose after the meal minus glucose at the meal",
        summary=f"Glucose typically rose by {{{{rise_{block}_meals}}}} after {block} meals, "
                "compared with {{rise_other_meals}} after other meals.",
        caveats=["Meals at this time of day may differ in size or type.",
                 "The comparison uses carbs as entered, which may not match what was eaten."],
        note="peaked {:.0f} mg/dL above the start", block=block,
    )


def _check_late_bolus(ctx: _Context) -> Candidate | Skip:
    cfg = ctx.cfg
    m = _clear_meals(ctx).dropna(subset=["pre_rise"])
    m = m.assign(value=m["peak_rise"], group=m["pre_rise"] >= cfg.late_bolus_rise)
    return _compare_meals(
        ctx, m, id="late_bolus", kind="late_bolus",
        title="Larger rises when glucose was already climbing at the bolus", direction="higher",
        unit="mg/dL", minimum=cfg.min_rise_difference,
        a=("rise_already_climbing", "Typical peak rise when glucose was already climbing",
           ("already climbing", "climbing")),
        b=("rise_steady_start", "Typical peak rise when glucose was steady at the bolus",
           ("steady",)),
        method="median of highest glucose after the bolus minus glucose at the bolus",
        summary="Glucose typically rose by a further {{rise_already_climbing}} when it was already "
                "climbing at the bolus, compared with {{rise_steady_start}} when it was steady.",
        caveats=["Glucose can be climbing for reasons other than food already eaten.",
                 "The time of eating is not recorded, only the time of the bolus."],
        note="peaked {:.0f} mg/dL above the start",
    )


def _clear_meals(ctx: _Context) -> pd.DataFrame:
    """Meals with enough readings and no second meal to restart the climb."""
    m = ctx.meals
    return m[m["coverage_ok"].astype(bool) & ~m["next_meal_in_window"].astype(bool)]


def _compare_meals(
    ctx, m, *, id, kind, title, direction, unit, minimum, a, b, method, summary, caveats, note,
    block=None, cap=None,
) -> Candidate | Skip:
    cfg = ctx.cfg
    m = m.dropna(subset=["value"])
    m = m.assign(date=[t.date() for t in m["meal_start"]])
    group = m["group"].astype(bool)
    x, y = m.loc[group, "value"], m.loc[~group, "value"]
    if min(len(x), len(y)) < cfg.min_group:
        return Skip(id, kind, _too_few("meals in the smaller group", min(len(x), len(y)), cfg.min_group))
    # The chance test compares meals within a day, so it needs days with both.
    mixed = m.assign(group=group).groupby("date")["group"].nunique().eq(2).sum()
    if mixed < cfg.min_group:
        return Skip(id, kind, _too_few("days with both kinds of meal", mixed, cfg.min_group))
    gap = x.median() - y.median()
    src = "cgm, requests"

    def display(value: float) -> str:
        # At the cap the true value is unknown, only that it is at least this.
        capped = cap is not None and value >= cap
        return show(value, unit) + (" or more" if capped else "")

    facts = [
        ctx.fact(name, label, v.median(), unit, len(v), "meals", src, method, anchors,
                 display(v.median()))
        for (name, label, anchors), v in ((a, x), (b, y))
    ]
    end = pd.Timedelta(minutes=ctx.meal_window)
    examples = [
        Example(m.at[i, "meal_start"].isoformat(), (m.at[i, "meal_start"] + end).isoformat(),
                note.format(x[i]) if cap is None or x[i] < cap
                else f"still above range after {cap:.0f} minutes")
        for i in _typical(x)
    ]
    p = stats.within_day_p(m["value"], group, m["date"].map(str), **ctx.p_args())
    return Candidate(id, kind, title, direction, summary, facts, gap >= minimum, p, caveats,
                     examples, block=block)


# -- weekend ------------------------------------------------------------------


def _check_weekend(ctx: _Context) -> Candidate | Skip:
    cfg, id = ctx.cfg, "weekend"
    g = ctx.g
    in_range = g["bg"].between(cfg.low, cfg.high) * 100.0
    daily = in_range.groupby(g["date"])
    tir = daily.mean()[daily.size() >= cfg.min_block_coverage * 288]
    weekend = pd.Series([d.weekday() >= 5 for d in tir.index], index=tir.index, dtype=bool)
    x, y = tir[weekend], tir[~weekend]
    if min(len(x), len(y)) < cfg.min_group:
        return Skip(id, "weekend", _too_few("weekend days or weekdays", min(len(x), len(y)), cfg.min_group))
    gap = x.median() - y.median()
    how = "median across days of the share of readings in range"
    facts = [
        ctx.fact("tir_weekend", "Typical time in range on weekends", x.median(), "%", len(x),
                 "days", "cgm", how, ("weekend", "weekends")),
        ctx.fact("tir_weekdays", "Typical time in range on weekdays", y.median(), "%", len(y),
                 "days", "cgm", how, ("weekdays", "weekday")),
    ]
    lower = gap < 0
    return Candidate(
        id, "weekend", f"{'Less' if lower else 'More'} time in range on weekends",
        "lower" if lower else "higher",
        "Time in range was typically {{tir_weekend}} on weekends, compared with {{tir_weekdays}} "
        "on weekdays.",
        facts, abs(gap) >= cfg.min_weekend_difference, stats.two_group_p(x, y, **ctx.p_args()),
        ["A few weeks hold few weekend days, so one unusual weekend counts for a lot."],
        [Example(*_span(d, 0, 24, cfg.tz), f"{x[d]:.0f}% in range") for d in _typical(x)],
    )


def _when(block: str) -> str:
    return block if block == "overnight" else f"in the {block}" if block != "midday" else "at midday"


def _too_few(what: str, have: int, need: int) -> str:
    return f"Needs at least {need} {what}; this period has {int(have)}."
