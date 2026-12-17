"""Rule tests from the build brief: cases 2, 3, 4, 8, 9 and 10. No AI calls."""

import copy

import pytest

import rules


@pytest.fixture
def member_data():
    return rules.load_member_data()


@pytest.fixture
def results():
    return rules.load_suggestion_results()


def eligible_ids(member_data, goal_id):
    return [c["contact_id"] for c in rules.get_eligible_contacts(member_data, goal_id)]


def with_contact_change(member_data, contact_id, **changes):
    """Copy the data and change one contact, to test one rule at a time."""
    changed = copy.deepcopy(member_data)
    contact = next(c for c in changed["contacts"] if c["contact_id"] == contact_id)
    contact.update(changes)
    return changed


def test_construction_goal_has_the_expected_contacts(member_data):
    assert eligible_ids(member_data, "G1") == ["C1", "C4", "C6", "C7"]


def test_case_02_marcus_was_contacted_too_recently(member_data):
    for goal in member_data["goals"]:
        assert "C2" not in eligible_ids(member_data, goal["goal_id"])

    # An older date makes Marcus eligible, so the date is the only blocker.
    older = with_contact_change(member_data, "C2", last_contact="2026-08-14")
    assert "C2" in eligible_ids(older, "G1")


@pytest.mark.parametrize("last_contact, expected", [
    ("2026-12-12", True),   # exactly 30 days before the demo date
    ("2026-12-13", False),  # 29 days
])
def test_case_02_thirty_day_boundary(member_data, last_contact, expected):
    changed = with_contact_change(member_data, "C2", last_contact=last_contact)
    assert ("C2" in eligible_ids(changed, "G1")) is expected


def test_case_03_dana_asked_not_to_be_contacted(member_data):
    for goal in member_data["goals"]:
        assert "C3" not in eligible_ids(member_data, goal["goal_id"])

    # Permission is the only blocker.
    allowed = with_contact_change(member_data, "C3", can_contact=True)
    assert "C3" in eligible_ids(allowed, "G1")


def test_case_04_dental_goal_has_no_match(member_data):
    step = rules.plan_member_step(member_data, "G2")
    assert step["eligible_contacts"] == []
    assert step["message"] == rules.NO_MATCH_MESSAGE
    assert step["call_claude"] is False
    # No offer, even if she used a suggestion for her other goal.
    assert rules.should_show_upgrade_offer(step, has_used_suggestion=True) is False


def test_upgrade_offer_waits_until_a_suggestion_is_used(member_data):
    step = rules.plan_member_step(member_data, "G1")
    assert rules.should_show_upgrade_offer(step, has_used_suggestion=False) is False
    assert rules.should_show_upgrade_offer(step, has_used_suggestion=True) is True


def test_case_09_small_sample_is_labeled_and_not_ranked(results):
    ranked, not_enough_data = rules.rank_suggestions(results, "bookkeeping")
    assert "S6" not in [r["suggestion_id"] for r in ranked]
    assert [r["suggestion_id"] for r in not_enough_data] == ["S6"]
    assert not_enough_data[0]["label"] == "Not enough data yet"
    assert not_enough_data[0]["paying_per_1000"] is None


@pytest.mark.parametrize("shown, expected", [(499, False), (500, True)])
def test_case_09_five_hundred_member_boundary(results, shown, expected):
    s6 = next(r for r in results if r["suggestion_id"] == "S6")
    assert rules.add_rates({**s6, "shown": shown})["has_enough_data"] is expected


def test_calculated_numbers_match_the_brief(results):
    ranked, _ = rules.rank_suggestions(results, "bookkeeping")
    per_1000 = {r["suggestion_id"]: r["paying_per_1000"] for r in ranked}
    assert list(per_1000) == ["S2", "S3", "S1", "S4", "S5"]
    assert per_1000 == pytest.approx(
        {"S1": 10.0, "S2": 18.8, "S3": 14.2, "S4": 7.9, "S5": 5.0}, abs=0.051
    )
    kept = {r["suggestion_id"]: r["kept_paying_pct"] for r in ranked}
    assert kept["S1"] == 25
    assert kept["S2"] == 75


def test_case_10_dog_grooming_gets_a_general_suggestion(results):
    choice = rules.choose_suggestion(results, "dog grooming")
    assert choice["is_general"] is True
    assert choice["suggestion"] == rules.GENERAL_SUGGESTION
    assert choice["suggestion_id"] is None
    assert choice["basis"] == (
        "This is a general suggestion. We don't have enough results for "
        "dog grooming businesses yet."
    )
    # The contrast: bookkeeping does have results to point to.
    assert rules.choose_suggestion(results, "bookkeeping")["suggestion_id"] == "S2"


def test_case_08_team_view_recommends_s2_not_the_most_used(results):
    analysis = rules.analyze_team_results(results, "bookkeeping")
    assert analysis["recommended"]["suggestion_id"] == "S2"
    assert analysis["most_used"]["suggestion_id"] == "S1"
    # S1 also wins on upgrades, which is what makes it a trap.
    assert max(analysis["ranked"], key=lambda r: r["upgraded_14d"])["suggestion_id"] == "S1"


def test_case_08_proposed_test_matches_the_brief(results):
    test = rules.analyze_team_results(results, "bookkeeping")["test"]
    assert test["members_per_group"] == 2900
    assert (test["current_rate_pct"], test["hoped_for_rate_pct"]) == (1.0, 1.875)
    assert (test["confidence_pct"], test["power_pct"]) == (95, 80)


def test_sample_size_matches_a_textbook_example():
    # 10% against 15%, 95% confidence, 80% power: 686 per group, so 700 rounded.
    assert rules.members_per_group(0.10, 0.15) == 700


def test_no_results_means_no_recommendation_and_no_test(results):
    analysis = rules.analyze_team_results(results, "dog grooming")
    assert analysis["recommended"] is None
    assert analysis["test"] is None
