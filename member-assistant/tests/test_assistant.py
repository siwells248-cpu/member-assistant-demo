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


def test_missing_key_shows_a_saved_example_instead_of_crashing(member_data, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert assistant.recommend(member_data, "G1")["source"] == "saved"


def test_saved_example_passes_the_same_checks(member_data):
    saved = assistant.load_saved_example("G1")
    assistant.check_answer(saved, rules.get_eligible_contacts(member_data, "G1"))


def test_claude_never_sees_contacts_who_are_not_eligible(member_data):
    eligible = rules.get_eligible_contacts(member_data, "G1")
    sent = json.dumps(assistant.build_request_data(member_data, "G1", eligible))
    assert "Priya" in sent
    for name in ["Marcus", "Dana", "Tessa", "Joel"]:
        assert name not in sent


# --- Team view ---------------------------------------------------------------

GOOD_EXPLANATION = {
    "why_most_used_misleads": "It had 96 upgrades, but only 25% were still paying.",
    "why_not_proven": "Members weren't randomly assigned.",
    "test_in_plain_english": "Split new members in half, with 2,900 in each group.",
}


@pytest.fixture
def analysis():
    return rules.analyze_team_results(rules.load_suggestion_results(), "bookkeeping")


def test_case_08_explanation_with_real_numbers_is_shown(analysis):
    claude = StandInClaude(GOOD_EXPLANATION)
    result = assistant.explain_team_results(analysis, ask=claude)
    assert (result["source"], claude.calls) == ("live", 1)


def test_case_08_made_up_number_is_rejected(analysis):
    made_up = {**GOOD_EXPLANATION, "why_not_proven": "It is 87.5% better."}
    claude = StandInClaude(made_up, GOOD_EXPLANATION)
    result = assistant.explain_team_results(analysis, ask=claude)
    assert (result["source"], claude.calls) == ("live", 2)


def test_two_failed_explanations_show_a_labeled_saved_example(analysis):
    failure = anthropic.AnthropicError("no connection")
    claude = StandInClaude(failure, failure)
    result = assistant.explain_team_results(analysis, ask=claude)
    assert result["source"] == "saved"
    assert "Saved example" in result["message"]


def test_case_09_claude_never_sees_small_sample_results(analysis):
    sent = assistant.build_team_request_data(analysis)
    assert sent["not_enough_data"] == [
        {"suggestion": "Offer a referral swap to a related business", "members_shown": 45}]


def test_case_10_no_results_means_no_claude_call():
    analysis = rules.analyze_team_results(rules.load_suggestion_results(), "dog grooming")
    claude = StandInClaude(GOOD_EXPLANATION)
    result = assistant.explain_team_results(analysis, ask=claude)
    assert (result["source"], claude.calls) == ("nothing_to_explain", 0)
