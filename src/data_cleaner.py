"""Robust MOT CSV parser and data cleaner handling quoted commas and escaped quotes."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from typing import Iterator, List, Optional, Tuple

EXPECTED_COLUMNS = [
    "test_id",
    "vehicle_id",
    "test_date",
    "test_class_id",
    "test_type",
    "test_result",
    "test_mileage",
    "postcode_area",
    "make",
    "model",
    "colour",
    "fuel_type",
    "cylinder_capacity",
    "first_use_date",
]

_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_MULTI_SPACE_RE = re.compile(r"\s+")

VehicleRow = Tuple[int, str, str, str, str, Optional[int], Optional[str]]
TestRow = Tuple[int, int, str, str, Optional[str], Optional[int], str, str]


@dataclass
class CleaningStats:
    """Tracks data cleaning counters for verification and reporting."""

    rows_read: int = 0
    rows_valid: int = 0
    skipped_malformed: int = 0
    sanitized_negative_mileage: int = 0
    sanitized_invalid_date: int = 0

    def merge(self, other: "CleaningStats") -> None:
        self.rows_read += other.rows_read
        self.rows_valid += other.rows_valid
        self.skipped_malformed += other.skipped_malformed
        self.sanitized_negative_mileage += other.sanitized_negative_mileage
        self.sanitized_invalid_date += other.sanitized_invalid_date


def normalize_text(value: Optional[str]) -> str:
    """Trim outer whitespace, collapse repeated internal spaces, and uppercase."""
    if not value:
        return ""
    cleaned = value.strip()
    if not cleaned or cleaned.upper() in {"NULL", "NONE", "N/A", "NA"}:
        return ""
    return _MULTI_SPACE_RE.sub(" ", cleaned).upper()


def parse_optional_int(value: Optional[str]) -> Optional[int]:
    """Parse an integer field, returning None if blank or non-numeric."""
    if value is None:
        return None
    stripped = value.strip()
    if not stripped or stripped.upper() in {"NULL", "NONE", "NA", "N/A"}:
        return None
    try:
        return int(stripped)
    except ValueError:
        try:
            return int(float(stripped))
        except ValueError:
            return None


def parse_iso_date(value: Optional[str]) -> Optional[str]:
    """Validate YYYY-MM-DD format and return normalized string or None."""
    if not value:
        return None
    stripped = value.strip()
    match = _ISO_DATE_RE.match(stripped)
    if not match:
        return None
    year, month, day = int(match.group(1)), int(match.group(2)), int(match.group(3))
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return None
    return stripped


def is_header_row(row: List[str]) -> bool:
    """Detect the CSV header row even if whitespace varies."""
    return len(row) >= 2 and row[0].strip().lower() == "test_id" and row[1].strip().lower() == "vehicle_id"


def parse_row(
    row: List[str],
    stats: Optional[CleaningStats] = None,
    keep_dirty: bool = False,
) -> Optional[Tuple[VehicleRow, TestRow]]:
    """Parse and clean a single 14-column MOT CSV row into (VehicleRow, TestRow)."""
    if stats is not None:
        stats.rows_read += 1

    if len(row) != 14:
        if stats is not None:
            stats.skipped_malformed += 1
        return None

    test_id = parse_optional_int(row[0])
    vehicle_id = parse_optional_int(row[1])
    if test_id is None or vehicle_id is None:
        if stats is not None:
            stats.skipped_malformed += 1
        return None

    test_date = parse_iso_date(row[2])
    test_class = normalize_text(row[3])
    test_type = normalize_text(row[4])
    test_result = normalize_text(row[5])

    test_mileage = parse_optional_int(row[6])
    if not keep_dirty and test_mileage is not None and test_mileage < 0:
        test_mileage = None
        if stats is not None:
            stats.sanitized_negative_mileage += 1

    postcode_area = normalize_text(row[7])
    make = normalize_text(row[8])
    model = normalize_text(row[9])
    colour = normalize_text(row[10])
    fuel_type = normalize_text(row[11])

    cylinder_capacity = parse_optional_int(row[12])
    if not keep_dirty and cylinder_capacity is not None and cylinder_capacity < 0:
        cylinder_capacity = None

    first_use_date = parse_iso_date(row[13])
    if not keep_dirty and first_use_date is not None:
        first_year = int(first_use_date[:4])
        if first_year < 1900 or first_year > 2021:
            first_use_date = None
            if stats is not None:
                stats.sanitized_invalid_date += 1

    if stats is not None:
        stats.rows_valid += 1

    vehicle_tuple: VehicleRow = (
        vehicle_id,
        make,
        model,
        colour,
        fuel_type,
        cylinder_capacity,
        first_use_date,
    )
    test_tuple: TestRow = (
        test_id,
        vehicle_id,
        test_type,
        test_class,
        test_date,
        test_mileage,
        test_result,
        postcode_area,
    )
    return vehicle_tuple, test_tuple


def iter_csv_rows(csv_path: str) -> Iterator[List[str]]:
    """Stream CSV rows safely handling quoted commas and backslash-escaped quotes."""
    with open(csv_path, mode="r", encoding="utf-8", errors="replace", newline="") as fh:
        reader = csv.reader(fh, delimiter=",", quotechar='"', escapechar="\\")
        for idx, row in enumerate(reader):
            if idx == 0 and is_header_row(row):
                continue
            if not row:
                continue
            yield row
