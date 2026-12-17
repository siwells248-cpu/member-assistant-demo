"""Clicks through the two-minute walkthrough with stand-in answers. No real calls."""

from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import assistant

APP = str(Path(__file__).parent.parent / "app.py")
OFFER = "Want a new suggestion like this each week?"


@pytest.fixture
def calls(monkeypatch):
    """Replace both Claude calls with saved answers, and record each call."""
    made = []
    recommendation = assistant.load_saved_example("G1")
    explanation = assistant.load_saved_example(
        "bookkeeping", assistant.SAVED_EXPLANATIONS_PATH)
    monkeypatch.setattr(
        assistant, "ask_claude", lambda data: made.append("member") or recommendation)
    monkeypatch.setattr(
        assistant, "ask_claude_to_explain", lambda data: made.append("team") or explanation)
    return made


@pytest.fixture
def app(calls):
    page = AppTest.from_file(APP, default_timeout=60).run()
    assert not page.exception
    return page


def click(page, label):
    next(b for b in page.button if b.label == label).click()
    page.run()
    assert not page.exception


def text_on(page):
    parts = [*page.markdown, *page.caption, *page.info, *page.success,
             *page.warning, *page.header, *page.subheader]
    return "\n".join(p.value for p in parts).replace("\\", "")


def test_notice_is_on_both_tabs_and_nothing_calls_claude_on_load(app, calls):
    for tab in app.tabs:
        assert "The people, businesses and usage data are fictional" in tab.info[0].value
    assert calls == []


def test_member_walkthrough(app, calls):
    app.radio[0].set_value("G1").run()
    click(app, "Suggest my next step")
    assert "Reach out to Priya Nolan" in text_on(app)
    assert "Last contacted 150 days ago" in text_on(app)
    assert OFFER not in text_on(app)  # not yet

    app.text_area[0].set_value("My own words").run()
    click(app, "I used this")
    assert OFFER in text_on(app)

    app.radio[0].set_value("G2").run()
    click(app, "Suggest my next step")
    assert "No good match for this goal right now." in text_on(app)
    assert OFFER not in text_on(app)
    assert len(app.text_area) == 0
    assert calls == ["member"]  # the dental goal never called Claude

    app.radio[0].set_value("G1").run()
    assert app.text_area[0].value == "My own words"  # her edit is kept


def test_team_walkthrough(app, calls):
    assert "Recommended to test:** Reconnect" in text_on(app)
    assert "Most used:** Send a new-year greeting" in text_on(app)
    assert "Not enough data yet" in app.table[0].value.to_string()
    assert "about 2,900 members per group" in text_on(app)

    click(app, "Explain this in plain English")
    assert "Why this isn't proof" in text_on(app)
    assert calls == ["team"]

    click(app, "Reject test")
    assert "Decision recorded: rejected. Nothing launches." in text_on(app)


def test_case_10_dog_grooming_gets_a_general_suggestion(app):
    app.selectbox[0].set_value("dog grooming").run()
    assert "This is a general suggestion." in text_on(app)
    assert "Proposed test" not in text_on(app)


def test_session_call_limit_shows_a_saved_example(app, calls):
    app.session_state["ai_calls"] = 12
    app.radio[0].set_value("G1").run()
    click(app, "Suggest my next step")
    assert "Saved example" in text_on(app)
    assert calls == []


def test_daily_limit_counts_calls_from_every_session(calls, monkeypatch):
    st.cache_resource.clear()
    monkeypatch.setattr(assistant, "MAX_CALLS_PER_DAY", 1)
    sources = []
    for _ in range(2):  # two visitors, or one person refreshing
        page = AppTest.from_file(APP, default_timeout=60).run()
        page.radio[0].set_value("G1").run()
        click(page, "Suggest my next step")
        sources.append("saved" if "Saved example" in text_on(page) else "live")
    assert sources == ["live", "saved"]
    st.cache_resource.clear()


def test_ai_text_cannot_add_links_images_or_html(calls, monkeypatch):
    hostile = "[click](https://bad.example) ![x](https://bad.example/x.png) <b>hi</b> :red[no]"
    answer = {**assistant.load_saved_example("G1"), "reason": hostile}
    monkeypatch.setattr(assistant, "ask_claude", lambda data: answer)
    page = AppTest.from_file(APP, default_timeout=60).run()
    page.radio[0].set_value("G1").run()
    click(page, "Suggest my next step")
    shown = next(m.value for m in page.markdown if "Why this person" in m.value)
    for raw in ["[click]", "](", "![", "<b>", ":red["]:
        assert raw not in shown
