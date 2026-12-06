"""Plain data models shared by the extraction and validation layers."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any


@dataclass
class Evidence:
    doc: str                 # file name
    page: int | None = None  # 1-based page (PDF) or None
    location: str = ""       # section / table / sheet!cell
    value: str = ""          # value extracted from the document
    snippet: str = ""        # verbatim source text for the officer
    chapter: str = ""        # chapter / section heading from the PDF outline

    def to_dict(self):
        return asdict(self)


@dataclass
class TcsSegment:
    start: float   # km
    end: float     # km
    length: float | None   # metres as stated
    tcs: str
    desc: str
    ev: Evidence


@dataclass
class Structure:
    kind: str                     # VUP, LVUP, SVUP, PUP, FLYOVER, FOB, BOX_CULVERT, ...
    chainage: float               # km
    spans: list[tuple[int, float]] = field(default_factory=list)  # [(n, len)]
    vertical_clearance: float | None = None
    skew: float | None = None
    skew_text: str = ""           # as printed: "12°", "-" (dash, read as 0°) or "" (not stated)
    width: float | None = None
    total_length: float | None = None
    remarks: str = ""
    ev: Evidence | None = None


@dataclass
class Stretch:
    kind: str          # SERVICE_ROAD / SLIP_ROAD
    start: float
    end: float
    lhs: float | None
    rhs: float | None
    width_text: str
    width: float | None
    total: float | None
    tcs: str
    ev: Evidence


@dataclass
class CountStatement:
    item: str          # normalised item key e.g. BOX_CULVERT
    count: int
    ev: Evidence


@dataclass
class Parameter:
    name: str          # e.g. project_length_km
    value: float
    unit: str
    ev: Evidence


@dataclass
class Observation:
    id: str
    title: str
    severity: str            # Critical / Major / Minor / Advisory
    area: str                # problem-statement area
    check: str               # rule / check id
    description: str
    evidence: list[Evidence]
    requirement: str         # code clause / requirement relied upon
    action: str              # suggested compliance action
    confidence: float        # 0..1 machine confidence
    status: str = "Pending officer review"
    officer_note: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self):
        d = asdict(self)
        return d
