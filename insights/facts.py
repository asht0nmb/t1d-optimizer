"""Facts: the only numbers the insights layer can state.

A finding or a sentence points at facts by id, and a fact says what it is,
how many samples are behind it, and where it came from. That is what lets a
reader go from a sentence back to the data.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Fact:
    """One value with its provenance.

    ``display`` is the exact text shown to a reader. ``anchors`` are words that
    name what this fact measures. The checker uses them to catch a sentence
    that puts a right number next to the wrong label.
    """

    id: str
    label: str
    value: float
    unit: str
    display: str
    n: int
    n_unit: str
    window: str
    source: str
    method: str
    anchors: tuple[str, ...] = ()
    depends_on_unverified: tuple[str, ...] = ()  # stored labels the owner hasn't confirmed

    def to_dict(self) -> dict:
        d = asdict(self)
        d["anchors"] = list(self.anchors)
        d["depends_on_unverified"] = list(self.depends_on_unverified)
        return d


def show(value: float, unit: str) -> str:
    """Format a value for reading. Rounds to whole numbers except for units."""
    if unit == "%":
        if 0 < value < 0.1:
            return "under 0.1%"
        if 99 < value < 100:
            return "over 99%"
        # Keep small time-below-range values visible: 0.4% must not read as 0%.
        return f"{value:.1f}%" if 0 < abs(value) < 10 else f"{value:.0f}%"
    if unit == "percentage points":
        return f"{value:.0f} percentage points"
    if unit in ("mg/dL", "minutes"):
        return f"{value:.0f} {unit}"
    return f"{value:.1f} {unit}".strip()
