"""Tests for the checks around Claude. They use stand-in answers, so no real calls."""

import json

import anthropic
import pytest

import assistant
import rules

GOOD_ANSWER = {
    "contact_id": "C1",
    "reason": "Priya has sent you two referrals.",
    "why_now": "You last spoke 150 days ago.",
    "facts_used": ["past_referrals", "days_since_last_contact"],
    "draft": "Hi Priya, do you know a contractor who needs monthly bookkeeping? Marisol",
}


@pytest.fixture
def member_data():
    return rules.load_member_data()


class StandInClaude:
    """Gives out prepared replies in order and counts how often it was asked."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = 0

    def __call__(self, request_data):
        self.calls += 1
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def test_case_04_dental_goal_never_calls_claude(member_data):
    claude = StandInClaude(GOOD_ANSWER)
    result = assistant.recommend(member_data, "G2", ask=claude)
    assert claude.calls == 0
    assert result == {
        "source": "no_match", "answer": None, "message": rules.NO_MATCH_MESSAGE}


def test_good_answer_is_shown_as_live(member_data):
    claude = StandInClaude(GOOD_ANSWER)
    result = assistant.recommend(member_data, "G1", ask=claude)
    assert (result["source"], claude.calls) == ("live", 1)


@pytest.mark.parametrize("change", [
    {"contact_id": "C2"},                # real person, contacted too recently
    {"contact_id": "C99"},               # made-up person
    {"reason": ""},
    {"facts_used": ["favorite_color"]},
    {"draft": "word " * 80},             # one word too many
])
def test_bad_answer_is_rejected_then_retried(member_data, change):
    claude = StandInClaude({**GOOD_ANSWER, **change}, GOOD_ANSWER)
    result = assistant.recommend(member_data, "G1", ask=claude)
    assert (result["source"], claude.calls) == ("live", 2)


@pytest.mark.parametrize("failure", [
    {**GOOD_ANSWER, "contact_id": "C2"},
    anthropic.AnthropicError("no connection"),
])
def test_two_failures_show_a_labeled_saved_example(member_data, failure):
    claude = StandInClaude(failure, failure, GOOD_ANSWER)
    result = assistant.recommend(member_data, "G1", ask=claude)
    assert claude.calls == 2
    assert result["source"] == "saved"
    assert "Saved example" in result["message"]


def test_saved_example_passes_the_same_checks(member_data):
    saved = assistant.load_saved_example("G1")
    assistant.check_answer(saved, rules.get_eligible_contacts(member_data, "G1"))


def test_claude_never_sees_contacts_who_are_not_eligible(member_data):
    eligible = rules.get_eligible_contacts(member_data, "G1")
    sent = json.dumps(assistant.build_request_data(member_data, "G1", eligible))
    assert "Priya" in sent
    for name in ["Marcus", "Dana", "Tessa", "Joel"]:
        assert name not in sent
