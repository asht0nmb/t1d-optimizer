"""Synthetic pump-log events in the shape Tandem's API returns. All invented."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

CONFIG: dict[str, Any] = {
    "ingestion": {"timezone": "America/Los_Angeles"},
    "site_change_detection": {
        "forced_window_minutes": 120, "cartridge_real_fill_threshold": 220,
        "occlusion_cluster_window_minutes": 180, "min_occlusions_for_cluster": 2,
    },
    "cgm_gaps": {"min_minutes": 15},
    "site_changes": {"step_window_minutes": 60},
}
DAY = datetime(2031, 1, 15)
EPOCH = datetime(2008, 1, 1)


def raw(code: int, seq: int, at: datetime, **props: Any) -> dict[str, Any]:
    return {
        "deviceAssignmentId": "not-a-real-id",
        "eventCode": code,
        "sequenceGroup": 0,
        "sequenceNumber": seq,
        "pumpDateTime": at.isoformat(),
        "estimatedDateTime": at.isoformat(),
        "eventProperties": props,
    }


def reading(seq: int, at: datetime, bg: int, *, status: int = 0,
            sensed_at: datetime | None = None) -> dict[str, Any]:
    """A G7 reading; ``sensed_at`` makes it a backfilled one."""
    return raw(
        399, seq, at, currentGlucoseDisplayValue=bg, glucoseValueStatus=status,
        cgmDataType=[1] if sensed_at else [0], rate=-15, algorithmState=32,
        interval=1 if sensed_at else 0, rssi=-60, egvInfoBitmask=[], reservedD15=0,
        egvTimeStamp=int(((sensed_at or at) - EPOCH).total_seconds()),
    )


def day_of_raw_events() -> tuple[list[dict], list[dict]]:
    """Two hours of log that touch every table except settings and sessions."""
    def at(minutes: float) -> datetime:
        return DAY + timedelta(hours=8, minutes=minutes)

    fault = {"faultLocatorData": 0}
    events = [
        raw(90, 1, at(0), commandedBasalRate=0.8, featureBitmaskIndex=0, featuresBitmask=0),
        raw(279, 2, at(0), commandedRate=800, commandedRateSource=1, profileBasalRate=800,
            algorithmRate=65535, tempRate=65535, reservedA2=0, spareA3=0),
        reading(3, at(0), 100), reading(4, at(5), 110),
        raw(81, 5, at(5), dailyTotalBasal=6.4, lastBasalRate=0.8, iob=1.5, abc=80,
            displayInHistory=0, liPoMV=4000),
        raw(16, 6, at(6), bg=110, bgEntryType=1, bgSourceType=0, cgmCalibration=0,
            iob=1.5, isf=40, selectedIob=0, targetBg=110),
        raw(64, 7, at(6), bolusId=1, bolusType=1, bg=110, carbAmount=40, carbRatio=10000,
            correctionBolusIncluded=0, iob=1.5),
        raw(65, 8, at(6), bolusId=1, options=0, userOverride=1, isf=40, targetBg=110,
            declinedCorrection=0, duration=0, standardPercent=100, selectedIob=0, spareB6=0),
        raw(66, 9, at(6), bolusId=1, foodBolusSize=4.0, correctionBolusSize=0.0,
            totalBolusSize=5.0, queued=0, spareA3=0),
        raw(20, 10, at(8), bolusId=1, completionStatus=3, insulinDelivered=5.0,
            insulinRequested=5.0, iob=6.4),
        # An occlusion stops the pump: the cause, then alarm 23 naming it.
        raw(5, 11, at(30), alarmId=2, param1=7, param2=0.0, **fault),
        raw(5, 12, at(30), alarmId=23, param1=2, param2=0.0, **fault),
        raw(11, 13, at(30), insulinAmount=150, preSuspendState=0, rpaTimeout=15, suspendReason=1),
        raw(434, 14, at(31), aarmType=4, aarmid=2, annunPattern=1, annunVolume=2,
            mainPriority=1, priorityRank=1),
        raw(8, 15, at(32), alarmId=2), raw(28, 16, at(32), alarmId=2),
        raw(5, 17, at(34), alarmId=2, param1=7, param2=0.0, **fault),
        raw(33, 18, at(36), insulinVolume=200.0, v2Volume=200.0, spareA0=0),
        raw(63, 19, at(38), primeSize=12.5, completionStatus=3),
        raw(61, 20, at(40), primeSize=0.3, completionStatus=3),
        raw(12, 21, at(41), insulinAmount=187, preResumeState=0),
        raw(279, 22, at(41), commandedRate=900, commandedRateSource=3, profileBasalRate=800,
            algorithmRate=900, tempRate=65535, reservedA2=0, spareA3=0),
        raw(219, 23, at(45), previousScannerState=1, currentScannerState=2, scanningEvent=3,
            scannerFaultCount=0),
        # Two readings came late; the pump saw nothing from minute 5 to 60.
        reading(24, at(60), 140, sensed_at=at(50)),
        reading(25, at(60), 145, sensed_at=at(55)),
        reading(26, at(60), 150),
    ]
    changes = [raw(13, 0, at(-60), timePrior=6 * 3_600_000, timeAfter=7 * 3_600_000,
                   rawRTCTime=0)]
    return events, changes


def at_minutes(minutes: float, day: datetime = DAY) -> datetime:
    """Wall time ``minutes`` after 08:00 on ``day``."""
    return day + timedelta(hours=8, minutes=minutes)


def build(events: list[dict], changes: list[dict] | None = None,
          serial: str = "TEST1234") -> dict:
    """Every table built from synthetic raw events, labelled with the home zone."""
    from ingestion.builders import build_all
    from ingestion.raw_log import clock_changes, parse_events

    return build_all(parse_events(events), serial, CONFIG, clock_changes(changes or []))
