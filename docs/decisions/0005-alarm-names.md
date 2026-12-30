# 0005: Alarm names and parameters

Status: proposed
Date: 2026-12-26
Workstream: B (data foundation)

## Decision

Every alarm, alert, sensor alert and malfunction has one canonical name, kept in `core/alarm_registry.py` with its meaning and what its two parameters hold.

## Why

Ids repeat across categories: id 2 is an occlusion, a low battery or high glucose. Names came from three conventions, some codes had none, and old rows kept names from before a mapping was added. Parameters were stored without an explanation.

## Definition

Look codes up by `(category, id)`. Names end in `_alarm` or `_alert`, or begin with `cgm_`. Malfunctions are `malfunction_<id>`. When the vendor numbers several alarms of one kind, the name ends in the code. An unlisted code is named `unknown_<category>_<id>` and never dropped. The vendor's name is kept in `vendor_name`.

What testing on stored data settled:

- Alarm 23 is raised together with another alarm, and its first parameter is that alarm's id. The id is the cause of the stop, except 18, which is the reminder that delivery is still off.
- The second parameter of the low-insulin alerts (0 and 17) and the empty-cartridge alarm (8) is the insulin left in tenths of a unit. The levels are 20, 5 and 1 units.
- Alerts 50 and 51 come from Control-IQ. They mean it expects glucose to stay high, or to go low.
- Fall rates are negative numbers stored as unsigned, in tenths of mg/dL per minute.
- Alarm 26 is a second kind of occlusion and is treated as one everywhere.
- `param2` on many alerts, and `param1` on others, is a constant that marks where in the firmware the alert was raised. It carries no information about the event.

Acknowledgements (codes 8 and 27) are stored for every alarm and alert, malfunctions (code 6) are included, and code 434 is stored in `alarm_annunciations`, where repeats show how long an alert went unanswered.

## Known-answer tests

In `tests/core/test_alarm_registry.py`.

| Input | Expected output | Why |
| --- | --- | --- |
| Id 2 as alarm, alert, sensor alert | `occlusion_alarm`, `low_power_alert_2`, `cgm_high` | the category decides |
| Alarm 23 with param1 = 2 | cause `occlusion_alarm` | the parameter is an id |
| Fall-rate param1 = 4294967266 | -3.0 mg/dL per minute | -30 as a signed number |
| Alert 0 with param2 = 199 | 19.9 units | tenths of a unit |
| An unlisted alert 99 | `unknown_alert_99` | kept |

## Alternatives considered

Keeping vendor names was rejected because several codes share one or have none.

## Downstream effects

`alarms.alarm_name` values change. `docs/operating_docs/PUMP_CODES.md` is generated from the registry, and a test keeps the registry equal to the installed tconnectsync.

## Validation

Two alert ids in the stored history (37 and 47) have no name anywhere. Both are rare. The meaning of codes 171 and 172 is taken from tconnectsync, because the data at hand has none of them.
