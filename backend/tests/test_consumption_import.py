from io import BytesIO
from uuid import uuid4

import pandas as pd

from app.services.consumption_import import (
    normalize_frame,
    read_consumption_frame,
    validate_consumption_frame,
)


def test_csv_header_aliases_validate_rows_and_report_duplicate_and_bad_values() -> None:
    frame = normalize_frame(
        pd.DataFrame(
            {
                "Sana": ["2025-01-02", "2025-01-02", "bad-date"],
                "Geozona kodi": ["zone-a", "ZONE-A", "missing"],
                "Gaz iste'moli (kub metr)": [100, 110, 50],
                "Aholi iste'moli": [60, 70, 20],
            }
        )
    )
    zone_id = uuid4()
    valid, errors = validate_consumption_frame(frame, {"ZONE-A": zone_id}, set())

    assert len(valid) == 1
    assert valid[0]["total_m3"] == 100
    assert valid[0]["zone_id"] == zone_id
    assert len(errors) == 2
    assert "Duplicate" in errors[0]["message"]
    assert "Unknown geozone" in errors[1]["message"]


def test_xlsx_file_is_read_and_components_can_supply_total() -> None:
    buffer = BytesIO()
    pd.DataFrame(
        {
            "date": ["2025-02-01"],
            "zone_code": ["ZONE-B"],
            "household_m3": [10],
            "industrial_m3": [20],
            "commercial_m3": [5],
        }
    ).to_excel(buffer, index=False)
    frame = read_consumption_frame("history.xlsx", buffer.getvalue())
    valid, errors = validate_consumption_frame(frame, {"ZONE-B": uuid4()}, set())

    assert not errors
    assert valid[0]["total_m3"] == 35


def test_csv_upload_reader_detects_delimiter() -> None:
    content = b"date;zone_code;total_m3\n2025-01-01;ZONE-C;12.5\n"
    frame = read_consumption_frame("history.csv", content)
    assert frame.iloc[0]["zone_code"] == "ZONE-C"
    assert frame.iloc[0]["total_m3"] == 12.5