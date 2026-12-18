from app import journey_card
from core.workflow import route_to_booking


def test_irctc_link_and_booking_details_are_exact():
    row = dict(option_id="12392",mode="train",operator="Shramjeevi",service_number="12392",
               source="New Delhi",destination="Patna Saheb",departure_code="NDLS",arrival_code="PNC",
               available_seats=None,price=None,provider="RailRadar",itinerary=None,category="Superfast",
               departure_at="2026-12-26T13:10:00+05:30",arrival_at="2026-12-27T07:48:00+05:30",
               departure="13:10",duration_minutes=1118)
    trip=dict(source="Delhi",destination="Patna",travel_date="2026-12-26")
    html=journey_card(row,trip)
    assert 'href="https://www.irctc.co.in/nget/train-search"' in html
    assert 'target="_blank"' in html
    assert "Copy train details" in html and "From: NDLS" in html and "To: PNC" in html
    assert "Check current fare on IRCTC" in html
    assert "Fare unavailable" not in html
    assert route_to_booking({"live":True,"recommendation":row})=="__end__"
