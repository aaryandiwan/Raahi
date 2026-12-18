from datetime import datetime, timedelta, timezone
import pytest
from core.train_fares import validate_fare


@pytest.mark.parametrize("field,value", [
    ("trainNumber", "99999"), ("source", "BOM"), ("destination", "MAS"),
    ("journeyDate", "2027-01-02"), ("classCode", "SL"), ("quotaCode", "TQ"),
    ("currency", "USD"), ("generatedAt", "2000-01-01T00:00:00+00:00"),
    ("breakdown", {"totalFare": "NaN"}), ("breakdown", {}),
])
def test_fare_rejects_unverified_values(field, value):
    now = datetime.now(timezone.utc)
    request = dict(trainNumber="12392", source="NDLS", destination="PNC",
                   journeyDate="2026-12-26", classCode="3A", quotaCode="GN")
    payload = dict(request, currency="INR", generatedAt=now.isoformat(),
                   breakdown={"totalFare": 1225})
    assert validate_fare(payload, request, now)["price"] == 1225
    payload[field] = value
    assert validate_fare(payload, request, now) is None
