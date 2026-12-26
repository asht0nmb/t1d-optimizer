"""Every pump log code seen or known, and where it ends up.

``table`` is where the code is stored, or ``None`` when it is only kept in the
local raw archive. Codes marked ``no class`` have no class in tconnectsync, so
their contents were thrown away before v5.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["EVENT_CODES", "EventCode"]


@dataclass(frozen=True)
class EventCode:
    code: int
    name: str
    table: str | None
    note: str = ""


_ROWS: list[tuple] = [
    (3, "basal rate change", None, "Old firmware. The five-minute stream (279) already carries every rate."),
    (4, "alert raised", "alarms"),
    (5, "alarm raised", "alarms"),
    (6, "malfunction raised", "alarms", "Category malfunction."),
    (8, "alarm acknowledged", "alarms", "No class. Contents: alarm id only."),
    (9, "status screen snapshot", None, "No class. Battery, insulin and IOB as shown on screen."),
    (11, "delivery suspended", "pumping_events"),
    (12, "delivery resumed", "pumping_events"),
    (13, "pump time changed", "pump_clock_changes"),
    (14, "pump date changed", "pump_clock_changes"),
    (16, "glucose entered", "bg_readings"),
    (20, "bolus completed", "bolus"),
    (21, "extended bolus part completed", "bolus", "Added to the first part; extended_units holds this one."),
    (22, "screen turned on", None, "No class. One per screen wake; useful only as a sign of interaction."),
    (23, "screen turned off", None, "No class."),
    (26, "alert cleared", "alarms"),
    (27, "alert acknowledged", "alarms", "No class. ackSource 0 user, 1 software."),
    (28, "alarm cleared", "alarms"),
    (33, "cartridge filled", "events"),
    (34, "charger connected", None, "No class. Not needed; documented for completeness. Name from the owner's notes, not tested."),
    (35, "charger disconnected", None, "No class. As code 34."),
    (36, "USB connected", None),
    (37, "USB disconnected", None),
    (48, "carbs entered", None, "Carbs without a bolus. Never seen in this data."),
    (53, "shelf mode", None),
    (55, "bolus started", None, "Repeats the request; completion carries the delivered amount."),
    (59, "extended bolus started", None),
    (60, "log corruption", None, "Part of the pump's log was lost."),
    (61, "cannula filled", "events"),
    (63, "tubing filled", "events"),
    (64, "bolus request, part 1", "requests", "Carbs, glucose, carb ratio, IOB."),
    (65, "bolus request, part 2", "requests", "Correction factor, target, override flag."),
    (66, "bolus request, part 3", "requests", "Food, correction and total size."),
    (81, "pump status", "pump_status", "tconnectsync looks for battery fields under names the API does not use, so battery is read from the raw contents."),
    (90, "new day", "events"),
    (99, "pump started", None),
    (140, "suspend-before-low status", None, "Basal-IQ, before Control-IQ."),
    (171, "sensor alert raised, old firmware", "alarms", "Last seen in spring 2024. Same ids as 369."),
    (172, "sensor alert cleared, old firmware", "alarms"),
    (191, "version info", None),
    (203, "software update", None),
    (212, "G6 session started", "events"),
    (213, "G6 session joined", "events"),
    (214, "G6 session stopped", "events"),
    (219, "sensor connection attempt", "cgm_connection", "No class. Every five minutes the pump starts a scan (event 1), then logs a connection (2) or a miss (3)."),
    (229, "user mode changed", "events"),
    (230, "Control-IQ state changed", "events", "Carries five yes-or-no reasons for the state."),
    (256, "G6 reading", "cgm"),
    (279, "basal delivery", "basal"),
    (280, "bolus delivery", None, "Start and end of each bolus, in milliunits. Matches 20."),
    (307, "component versions", None),
    (313, "daily Control-IQ status", "events"),
    (369, "Dexcom alert raised", "alarms"),
    (370, "Dexcom alert cleared", "alarms"),
    (371, "Dexcom alert acknowledged", "alarms"),
    (372, "Libre 2 reading", "cgm"),
    (394, "G7 session joined", "events"),
    (399, "G7 reading", "cgm"),
    (404, "Libre 2 session started", "events"),
    (405, "Libre 2 session stopped", "events"),
    (406, "Libre 2 session joined", "events"),
    (434, "alarm sounded", "alarm_annunciations", "No class. One each time the pump sounds or vibrates; an unanswered alert repeats about every five minutes."),
    (447, "G7 session stopped", "events"),
    (460, "Libre 2 alert raised", "alarms", "Never seen in this data; mapped the same way as 369."),
    (461, "Libre 2 alert cleared", "alarms", "Never seen in this data; mapped the same way as 370."),
    (477, "Libre 3 session joined", None, "Not used."),
    (480, "Libre 3 reading", None, "Not used."),
    (486, "Libre 3 session stopped", None, "Not used."),
]

EVENT_CODES: dict[int, EventCode] = {r[0]: EventCode(*r) for r in _ROWS}
