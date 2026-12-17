"""Plain Python rules for the demo. Nothing in this file calls an AI.

Concept demo: the people, businesses and usage data are fictional.

Part 1  Load the two data files
Part 2  Decide who Marisol can contact
Part 3  Decide what the member sees next, including the upgrade offer
Part 4  Calculate and rank the suggestion results
Part 5  Choose a suggestion for a type of business
Part 6  Team view: compare the suggestions and propose a test
"""

import csv
import json
from datetime import date
from math import sqrt
from pathlib import Path
from statistics import NormalDist

DATA_DIR = Path(__file__).parent / "data"

MIN_DAYS_SINCE_CONTACT = 30
MIN_MEMBERS_SHOWN = 500

# Settings for the proposed test.
CONFIDENCE = 0.95
POWER = 0.80

NO_MATCH_MESSAGE = "No good match for this goal right now."
NOT_ENOUGH_DATA = "Not enough data yet"

# Used when we have no reliable results for a type of business.
GENERAL_SUGGESTION = "Reconnect with someone you already know"


# --- Part 1: load the data ---------------------------------------------------

def load_member_data(path=DATA_DIR / "member_and_contacts.json"):
    """Return Marisol, her goals, her contacts and the fixed demo date."""
    with open(path, encoding="utf-8") as file:
        return json.load(file)


def load_suggestion_results(path=DATA_DIR / "suggestion_results.csv"):
    """Return one dictionary per suggestion, with the counts as whole numbers."""
    count_columns = ["shown", "used", "replied", "upgraded_14d", "paying_90d"]
    with open(path, newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    for row in rows:
        for column in count_columns:
            row[column] = int(row[column])  # CSV values arrive as text
    return rows


# --- Part 2: who can be contacted --------------------------------------------

def days_since_contact(contact, today):
    """Count the days from the last contact to the demo date."""
    return (today - date.fromisoformat(contact["last_contact"])).days


def is_eligible(contact, need, today):
    """A contact must pass all three checks. Their notes are never read here.

    "last_contact" is the last day Marisol messaged or spoke with this person.
    "today" is the demo date, not the real date on your computer.
    """
    return (
        contact["can_contact"] is True
        and days_since_contact(contact, today) >= MIN_DAYS_SINCE_CONTACT
        and need in contact["can_reach"]
    )


def get_eligible_contacts(member_data, goal_id):
    """Return every contact who passes the checks for one goal."""
    goal = next((g for g in member_data["goals"] if g["goal_id"] == goal_id), None)
    if goal is None:
        raise ValueError(f"Unknown goal: {goal_id}")

    # The data file's date stands in for today, so results never drift.
    today = date.fromisoformat(member_data["demo_date"])
    return [c for c in member_data["contacts"] if is_eligible(c, goal["needs"], today)]


# --- Part 3: what the member sees next ---------------------------------------

def plan_member_step(member_data, goal_id):
    """Decide whether Claude is needed at all.

    The app should call Claude only when "call_claude" is True.
    """
    eligible = get_eligible_contacts(member_data, goal_id)
    return {
        "eligible_contacts": eligible,
        "call_claude": bool(eligible),
        "message": None if eligible else NO_MATCH_MESSAGE,
    }


def should_show_upgrade_offer(step, has_used_suggestion):
    """Show the offer only after a real suggestion was used, never on a no-match."""
    return bool(step["eligible_contacts"]) and has_used_suggestion


# --- Part 4: suggestion results ----------------------------------------------

def add_rates(row):
    """Return a copy of one suggestion's results with its rates worked out."""
    shown, upgraded, paying = row["shown"], row["upgraded_14d"], row["paying_90d"]
    has_enough_data = shown >= MIN_MEMBERS_SHOWN
    return {
        **row,
        "has_enough_data": has_enough_data,
        "label": None if has_enough_data else NOT_ENOUGH_DATA,
        # Below the minimum these stay empty, so a flattering rate can't reach the screen.
        "used_pct": 100 * row["used"] / shown if has_enough_data else None,
        "paying_per_1000": 1000 * paying / shown if has_enough_data else None,
        "kept_paying_pct": (
            100 * paying / upgraded if has_enough_data and upgraded else None
        ),
    }


def rank_suggestions(results, business_type):
    """Split one business type's suggestions into (ranked, not enough data).

    Ranked means best first, by members still paying at 90 days per 1,000 shown.
    """
    rows = [add_rates(r) for r in results if r["business_type"] == business_type]
    ranked = [r for r in rows if r["has_enough_data"]]
    ranked.sort(key=lambda r: r["paying_per_1000"], reverse=True)
    not_enough_data = [r for r in rows if not r["has_enough_data"]]
    return ranked, not_enough_data


# --- Part 5: choose a suggestion for a type of business ----------------------

def choose_suggestion(results, business_type):
    """Return the top-ranked suggestion, or a general one if there are no results."""
    ranked, _ = rank_suggestions(results, business_type)
    if ranked:
        return {
            "suggestion": ranked[0]["suggestion"],
            "suggestion_id": ranked[0]["suggestion_id"],
            "is_general": False,
            "basis": f"Based on past results from {business_type} businesses.",
        }
    return {
        "suggestion": GENERAL_SUGGESTION,
        "suggestion_id": None,
        "is_general": True,
        "basis": f"This is a general suggestion. We don't have enough results for "
                 f"{business_type} businesses yet.",
    }


# --- Part 6: team view -------------------------------------------------------

def members_per_group(current_rate, hoped_for_rate):
    """Return how many members each group needs, rounded to the nearest 100.

    This is the standard formula for comparing two rates. A smaller gap between the
    rates, or rarer results, means more members are needed to tell luck from a real
    difference.
    """
    confidence_z = NormalDist().inv_cdf(1 - (1 - CONFIDENCE) / 2)
    power_z = NormalDist().inv_cdf(POWER)
    average = (current_rate + hoped_for_rate) / 2
    spread_if_same = sqrt(2 * average * (1 - average))
    spread_if_different = sqrt(
        current_rate * (1 - current_rate) + hoped_for_rate * (1 - hoped_for_rate)
    )
    gap = hoped_for_rate - current_rate
    exact = ((confidence_z * spread_if_same + power_z * spread_if_different) / gap) ** 2
    return round(exact / 100) * 100


def propose_test(recommended, most_used, business_type):
    """Describe the test that would show whether the recommended suggestion is better."""
    current_rate = most_used["paying_90d"] / most_used["shown"]
    hoped_for_rate = recommended["paying_90d"] / recommended["shown"]
    return {
        "question": (
            f"Does showing \"{recommended['suggestion']}\" first produce more lasting "
            f"members than showing \"{most_used['suggestion']}\" first?"
        ),
        "setup": f"Randomly split new free {business_type} members in half.",
        "main_measure": "Still paying at 90 days, per member shown.",
        "early_signals": "Replies, and upgrades within 14 days.",
        "watch_for": "Fewer members using any suggestion at all.",
        "members_per_group": members_per_group(current_rate, hoped_for_rate),
        "current_rate_pct": round(100 * current_rate, 3),
        "hoped_for_rate_pct": round(100 * hoped_for_rate, 3),
        "confidence_pct": round(100 * CONFIDENCE),
        "power_pct": round(100 * POWER),
        "keep_learning": (
            "Outside the test, show 10% of members a random eligible suggestion, so "
            "popular ones don't crowd out the rest."
        ),
    }


def analyze_team_results(results, business_type):
    """Return everything the team view shows. "test" is None if there's nothing to test."""
    ranked, not_enough_data = rank_suggestions(results, business_type)
    recommended = ranked[0] if ranked else None
    most_used = max(ranked, key=lambda r: r["used_pct"]) if ranked else None
    needs_test = bool(ranked) and recommended is not most_used
    return {
        "business_type": business_type,
        "ranked": ranked,
        "not_enough_data": not_enough_data,
        "recommended": recommended,
        "most_used": most_used,
        "test": propose_test(recommended, most_used, business_type) if needs_test else None,
    }
