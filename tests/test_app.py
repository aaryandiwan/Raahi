from raahi.models import today_ist
from streamlit.testing.v1 import AppTest


def widget(app, label):
    return next(button for button in app.button if button.label == label)


def test_demo_search_approval_and_reset(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    app = AppTest.from_file("app.py", default_timeout=20).run()
    app.selectbox[0].select("Offline demo").run()
    app.text_area(key="request").set_value("I want to go to Bangalore from Patna")
    widget(app, "Plan my trip").click().run()
    assert not app.exception
    assert len(app.dataframe) == 0
    assert app.radio(key="transport_choice").options == ["Flight", "Train", "Bus", "Compare all suggested modes"]
    app.radio(key="transport_choice").set_value("train")
    widget(app, "Find tickets").click().run()
    assert not app.exception
    assert len(app.dataframe) == 1
    assert any("Recommended" in item.value for item in app.success)
    widget(app, "Confirm simulation").click().run()
    assert len(app.warning) == 1
    app.selectbox(key="selected").select("T81")
    app.checkbox(key="approved").check()
    app.date_input(key="booking_date").set_value(today_ist())
    widget(app, "Confirm simulation").click().run()
    assert not app.exception
    assert any("RAAHI-" in item.value for item in app.success)
    assert all(button.label != "Confirm simulation" for button in app.button)
    widget(app, "Reset search").click().run()
    assert not app.exception
    assert len(app.dataframe) == 0


def test_partial_request_can_be_completed_in_place():
    app = AppTest.from_file("app.py", default_timeout=20).run()
    app.selectbox[0].select("Offline demo").run()
    app.text_area(key="request").set_value("Train to Delhi under INR 3000")
    widget(app, "Plan my trip").click().run()
    assert not app.exception
    assert any("Where are you leaving from?" in item.value for item in app.subheader)
    app.text_input(key="clarify_source").set_value("Patna")
    widget(app, "Continue").click().run()
    assert not app.exception
    assert len(app.dataframe) == 1
    assert any(item.value == "₹3,000" for item in app.metric)

def test_italy_sample_flights_stay_inside_raahi():
    app = AppTest.from_file("app.py", default_timeout=20).run()
    app.selectbox[0].select("Offline demo").run()
    app.text_area(key="request").set_value("Suggest me flight tickets from Patna to Italy")
    widget(app, "Plan my trip").click().run()
    assert not app.exception
    app.selectbox(key="clarify_destination").select("Rome, Lazio, Italy")
    widget(app, "Continue").click().run()
    assert any("When would you like to fly?" in item.value for item in app.subheader)
    app.date_input(key="flight_date").set_value(today_ist())
    widget(app, "Show sample flights").click().run()
    assert not app.exception
    assert any("Cheapest available sample flight" in item.value for item in app.success)
    assert len(app.dataframe) == 1
    assert "Sample availability" in app.dataframe[0].value
    assert list(app.get("link_button")) == []
