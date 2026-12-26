# Data review, 2026-12-26

What was wrong with the stored pump data, matched to Ashton's review notes, with what was done and what is still open. The stored values were right. What they were called, how they were paired and what was thrown away was not.

"Needs a fetch" means the code is done and the column stays empty until the history is downloaded again (`V5_CUTOVER.md`).

## Short answers to the questions in the notes

**Can an override label sit alongside meal and correction?** Yes, now. Each bolus has separate yes or no columns: `has_meal`, `has_correction`, `is_auto` and `is_override`, plus `override_direction` and `override_delta` for how far it moved. A bolus with carbs, a correction and a raised dose carries all three. The old `bolus_category` allowed only one value, so an override hid the meal. It stays for old readers and new code should not use it. No pipeline rebuild was needed for this part, and `main.py upgrade` applies it to stored files.

The notes said these needed a decision. Each was built with the choice below, and each can be changed in the record named.

| To decide | Chosen | Why | Record |
| --- | --- | --- | --- |
| Which counts as time without insulin | Suspended time only | Control-IQ zero rates are the pump working as designed. They are still reported apart, because the pump's reductions are worth studying. | 0003 |
| How to store a site change | One `site_changes` row per change, with its steps joined when up to 60 minutes apart | One event to count. The single steps stay in `events` for checking. | 0009 |
| Keep or cut alarm acknowledgements | Keep pump and CGM ones alike, in `alarm_annunciations` | With code 434 they show which alerts went unanswered. They are kept out of `alarms`, so alarm counts don't change. | 0005 |
| Where glucose gaps come from | Missing readings, 15 minutes or more | Out-of-range alerts, CgmUnavailable and connection state only explain a gap. They no longer create one. | 0008 |
| What alerts 50 and 51 are | Control-IQ alerts that it expects glucose to stay high, or to go low | The names in tconnectsync agree with the glucose readings around them. | 0005 |
| How to handle ids shared between alarm types | Key every alarm by type and id | The same number means different things for an alarm, an alert and a CGM alert. | 0005 |
| Which occlusion alarm counts | Both | Both stop delivery. What separates them is not documented. | 0005 |

## Ashton's notes

| Note | What was found | Done | Record |
| --- | --- | --- | --- |
| Bolus: ratio at the time | The pump sends carb ratio, correction factor and target with each request. v4 dropped them. | Stored. Needs a fetch. | 0004 |
| Bolus: share of food, correction, override | Can be worked out from stored fields. | `dose_breakdown` | 0004 |
| Bolus: `rateRaw`, `glucoseValueStatusRaw` | The status says whether a stored 0 is a high or a low. | Both stored. Needs a fetch. | 0001 |
| Basal: profile, algorithm and temp rates | Dropped by v4. | Stored. Needs a fetch. | 0003 |
| Basal: `LidDailyBasal` | It holds IOB and the pump's own basal counter every five minutes. | `pump_status`, and `audit` compares our basal with it. Needs a fetch. | 0003 |
| Basal: delivered basal, one approach off | Three approaches, all off. `sanity_check.py` ignored suspensions and silence. Two others ran the last rate to midnight. | One calculation | 0003 |
| Suspensions: `insulin_at_suspend` | It is insulin left in the cartridge. | Renamed | 0006 |
| Suspensions: time without insulin | Control-IQ zero rates add up to about twice the suspended time and mean the pump was working. | Suspended time counts. Control-IQ zero is reported apart. | 0003 |
| Suspensions: pairing window | Lost resumes and stuck suspends came from pairing inside one fetch. | Paired over the full history | 0007 |
| Events: site changes | | One combined row, single steps kept | 0009 |
| Events: sensor sessions | | One row per session with length and reason | 0009 |
| Events: state encoding, reason flag | | One encoding. Reason flags kept in `details`. Needs a fetch. | 0006 |
| Alarms: overlapping ids, naming | | One registry keyed by category and id | 0005 |
| Alarms: param1 and param2 | Many are constants that mark a place in the firmware. The useful ones are decoded. | Documented per code | 0005 |
| Alarms: `cgm_gaps` source | 98% of readings inside the old gaps had arrived late. 296 of 308 real gaps over 30 minutes were absent. | Rebuilt from the readings | 0008 |
| Alarms: old firmware (171, 172) | tconnectsync has classes for both. None appear in the data at hand. | Handled, tested on made-up events | 0005 |
| Alarms: malfunctions (6), acknowledgements (8, 27), 434, 219 | | All stored. Needs a fetch. | 0005 |
| Alarms: 34, 35, 460, 461 | | Documented | `PUMP_CODES.md` |
| Alarms: alerts 50 and 51 | Raised by Control-IQ. Nearly all 50s come with glucose just above 200, and most 51s before glucose reaches 70. | Renamed | 0005 |
| Alarms: 12 and 22, fall rates | Fall rates are negative numbers stored as unsigned. | Named for all rows, decoded | 0005 |
| Alarms: the two occlusion alarms | v4 missed the second kind in some places. | Both count everywhere | 0005 |
| Alarms: cause of a suspension | Alarm 23 names the real cause in its first parameter. | All 808 alarm stops now have a cause | 0007 |
| Retired pumps: doubled days | Caused by fetches labelled in Eastern time with timestamp keys. Only Supabase has them, not the local files. | Keys changed. Old rows go when the new tables are filled. | 0010 |
| `enrich.py`: override label | | Separate labels | 0004 |

## Found beyond the notes

| Finding | Done |
| --- | --- |
| The pump clock was wrong or changed several times, by 2 to 12 hours. Hours repeat on those days, and three days look doubled when they are not. | `timestamp_utc`, record 0002. Needs a fetch. |
| `repair_nightly_sync_tz.py` says the clock never changed. That is false. | Its rows are replaced by the new fetch. Don't run it again. |
| The local history and Supabase both miss long stretches of early pumps. | The new fetch asks for each pump's whole range. Whether Tandem still has it is unknown. |
| Meals were counted from override boluses, most of which had no carbs. | Meals need carbs, record 0004 |
| `food_insulin` and `correction_insulin` are proposed amounts, not delivered. | Said so in the labels |
| `requests.bg_mgdl` on automatic boluses is not the glucose at that moment. | Marked in the labels. Use `cgm`. |
| tconnectsync looks for the battery under names Tandem does not send. | Read from the field it does send (`abc`) |
| A sync that fetched nothing ended as a success. | It now fails |
| `fetch --clean` deleted the only copy before downloading. | It moves the files aside |
| The hosted insulin page ran the last rate of a day to midnight. | Limited to 15 minutes |
| 358 five-minute slots have the same reading from two pumps. | Counted once |
| 1,217 stored zeros have no stated reason. | Left out of metrics until the new fetch explains them |

## Not done

- The hosted insulin page does not subtract suspensions. Its rows during a suspension already have a zero rate, so the effect should be small. It was not measured.
- An extended bolus has never appeared in the data checked. That path is tested only on made-up events.
- In the t:connect comparison, 86 backfilled readings that we store are not in the export, and about 12 readings and one bolus differ on a clock-change day. The second group should disappear with `timestamp_utc`. The first is unexplained.
- Alerts 37 and 47 have no name in any source.
- `rate` scale, algorithm state names and the unit of `iob` on requests rest on tconnectsync's reading of the fields.
