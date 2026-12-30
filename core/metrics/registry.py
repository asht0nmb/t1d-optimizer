"""What each suite metric means, where it comes from and what it rests on.

``unverified_labels`` names stored columns whose labelling the owner has not
confirmed. A metric with an empty tuple uses measured values only.
"""

from __future__ import annotations

import dataclasses

_CONSENSUS = "Battelino 2023, international CGM consensus"
_RGV = "rGV formula reference (Olawsky 2019)"


@dataclasses.dataclass(frozen=True)
class MetricSpec:
    key: str
    title: str
    unit: str
    group: str
    definition: str
    source: str
    decision: str
    unverified_labels: tuple[str, ...] = ()


_SPECS = [
    MetricSpec("time_in_range", "Time in range", "%", "ranges",
               "Share of readings from 70 to 180 mg/dL.", _CONSENSUS, "0201"),
    MetricSpec("time_in_tight_range", "Time in tight range", "%", "ranges",
               "Share of readings from 70 to 140 mg/dL.", _CONSENSUS, "0201"),
    MetricSpec("time_very_low", "Time very low", "%", "ranges",
               "Share of readings below 54 mg/dL.", _CONSENSUS, "0201"),
    MetricSpec("time_low", "Time low", "%", "ranges",
               "Share of readings from 54 to 69 mg/dL.", _CONSENSUS, "0201"),
    MetricSpec("time_below_range", "Time below range", "%", "ranges",
               "Share of readings below 70 mg/dL.", _CONSENSUS, "0201"),
    MetricSpec("time_high", "Time high", "%", "ranges",
               "Share of readings from 181 to 250 mg/dL.", _CONSENSUS, "0201"),
    MetricSpec("time_very_high", "Time very high", "%", "ranges",
               "Share of readings above 250 mg/dL.", _CONSENSUS, "0201"),
    MetricSpec("time_above_range", "Time above range", "%", "ranges",
               "Share of readings above 180 mg/dL.", _CONSENSUS, "0201"),
    MetricSpec("mean_glucose", "Mean glucose", "mg/dL", "average",
               "Average of all readings.", _CONSENSUS, "0201"),
    MetricSpec("median_glucose", "Median glucose", "mg/dL", "average",
               "Middle reading: half are above it and half below.", "Standard statistic", "0201"),
    MetricSpec("gmi", "Glucose management indicator", "%", "average",
               "A1c-like figure estimated from mean glucose. A lab A1c can differ.",
               f"Bergenstal 2018, via {_RGV}", "0201"),
    MetricSpec("sd", "Standard deviation", "mg/dL", "variability",
               "Typical distance of a reading from the mean.", "Standard statistic", "0201"),
    MetricSpec("cv", "Coefficient of variation", "%", "variability",
               "Standard deviation as a share of the mean. The consensus calls 36% or less stable.",
               _CONSENSUS, "0201"),
    MetricSpec("sd_within_day", "Within-day SD", "mg/dL", "variability",
               "Average of each day's own standard deviation.", "Project definition", "0202"),
    MetricSpec("sd_between_days", "Between-day SD", "mg/dL", "variability",
               "How much the daily averages differ from each other.", "Project definition", "0202"),
    MetricSpec("mage", "Mean amplitude of glycemic excursions", "mg/dL", "variability",
               "Average size of the rises and falls larger than one standard deviation.",
               "Service 1970, automated for this project", "0202"),
    MetricSpec("modd", "Mean of daily differences", "mg/dL", "variability",
               "Average difference between glucose now and exactly 24 hours earlier.",
               f"Molnar 1972, via {_RGV}", "0202"),
    MetricSpec("conga_1h", "CONGA, 1 hour", "mg/dL", "variability",
               "Spread of the change in glucose over one hour.",
               f"McDonnell 2005, via {_RGV}", "0202"),
    MetricSpec("mag", "Mean absolute glucose change", "mg/dL per hour", "variability",
               "Total up and down movement per hour.", f"Hermanides 2010, via {_RGV}", "0202"),
    MetricSpec("gvp", "Glycemic variability percentage", "%", "variability",
               "How much longer the glucose trace is than a flat line.", "Peyser 2018", "0202"),
    MetricSpec("j_index", "J-index", "", "variability",
               "Mean and standard deviation combined in one number.",
               f"Wojcicki 1995, via {_RGV}", "0202"),
    MetricSpec("lbgi", "Low blood glucose index", "", "risk",
               "Weight of low readings. Deeper lows count far more.",
               f"Kovatchev, via {_RGV}", "0201"),
    MetricSpec("hbgi", "High blood glucose index", "", "risk",
               "Weight of high readings. Higher highs count far more.",
               f"Kovatchev, via {_RGV}", "0201"),
    MetricSpec("gri", "Glycemia risk index", "", "risk",
               "Time low and time high combined, from 0 (best) to 100.", "Klonoff 2022", "0201"),
    MetricSpec("adrr", "Average daily risk range", "", "risk",
               "Each day's worst low risk plus worst high risk, averaged. "
               "Runs higher on CGM than on fingersticks, so published categories do not apply.",
               f"Kovatchev 2006, via {_RGV}", "0202"),
    MetricSpec("low_episodes", "Low episodes", "per week", "episodes",
               "Times glucose stayed below 70 mg/dL for 15 minutes or more.", _CONSENSUS, "0203"),
    MetricSpec("very_low_episodes", "Very low episodes", "per week", "episodes",
               "Times glucose stayed below 54 mg/dL for 15 minutes or more.", _CONSENSUS, "0203"),
    MetricSpec("nocturnal_low_episodes", "Night low episodes", "per week", "episodes",
               "Low episodes that began between midnight and 6 am.", _CONSENSUS, "0203"),
    MetricSpec("high_episodes", "High episodes", "per week", "episodes",
               "Times glucose stayed above 180 mg/dL for 15 minutes or more.", _CONSENSUS, "0203"),
    MetricSpec("prolonged_very_high_episodes", "Prolonged very high episodes", "per week",
               "episodes", "Times glucose stayed above 250 mg/dL for 2 hours or more.",
               _CONSENSUS, "0203"),
    MetricSpec("total_daily_insulin", "Total daily insulin", "units per day", "insulin",
               "Delivered basal plus delivered boluses.", "Project definition", "0205",
               ("basal.rate_source",)),
    MetricSpec("basal_share", "Basal share", "%", "insulin",
               "Basal as a share of all insulin.", "Project definition", "0205",
               ("basal.rate_source",)),
    MetricSpec("bolus_per_day", "Bolus insulin", "units per day", "insulin",
               "Delivered bolus insulin, automatic corrections included.",
               "Project definition", "0205"),
    MetricSpec("auto_bolus_share", "Automatic correction share", "%", "insulin",
               "Share of bolus insulin that the pump gave on its own.", "Project definition",
               "0205", ("requests.bolus_source",)),
    MetricSpec("zero_basal_minutes", "Time with no basal", "minutes per day", "insulin",
               "Time the basal rate was zero or the pump was suspended.", "Project definition",
               "0205", ("basal.rate_source", "suspension")),
    MetricSpec("carbs_per_day", "Carbs entered", "g per day", "meals",
               "Carbs entered in the pump. Food that was not entered is missing.",
               "Project definition", "0205"),
    MetricSpec("meals_per_day", "Meals entered", "per day", "meals",
               "Bolus requests with carbs, those within 30 minutes counted once.",
               "Project definition", "0206"),
    MetricSpec("meal_peak_rise", "Rise after meals", "mg/dL", "meals",
               "Median rise from the meal to the highest reading in the next 3 hours.",
               "Project definition", "0206"),
    MetricSpec("meal_minutes_to_peak", "Time to peak after meals", "minutes", "meals",
               "Median time from the meal to its highest reading.", "Project definition", "0206"),
    MetricSpec("meal_return_share", "Meals back in range", "%", "meals",
               "Share of meals at or below the high target again within 3 hours.",
               "Project definition", "0206"),
]

METRICS: dict[str, MetricSpec] = {s.key: s for s in _SPECS}
