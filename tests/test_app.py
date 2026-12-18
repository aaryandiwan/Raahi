from streamlit.testing.v1 import AppTest


def widget(app, label):
    return next(button for button in app.button if button.label == label)


def test_demo_search_approval_and_reset(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    app = AppTest.from_file("app.py", default_timeout=20).run()
    app.selectbox[0].select("Offline demo").run()
    widget(app, "Search travel options").click().run()
    assert not app.exception
    assert len(app.dataframe) == 1
    assert any("Recommended" in item.value for item in app.success)
    widget(app, "Confirm simulation").click().run()
    assert len(app.warning) == 1
    app.selectbox(key="selected").select("F11")
    app.checkbox(key="approved").check()
    widget(app, "Confirm simulation").click().run()
    assert not app.exception
    assert any("RAAHI-" in item.value for item in app.success)
    assert all(button.label != "Confirm simulation" for button in app.button)
    widget(app, "Reset search").click().run()
    assert not app.exception
    assert len(app.dataframe) == 0
