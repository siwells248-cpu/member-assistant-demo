"""Plain Python rules for the demo. Nothing in this file calls an AI.

Concept demo: the people, businesses and usage data are fictional.

Part 1  Load the two data files
Part 2  Decide who Marisol can contact
Part 3  Decide what the member sees next, including the upgrade offer
Part 4  Calculate and rank the suggestion results
Part 5  Choose a suggestion for a type of business
"""

import csv
import json
from datetime import date
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"

MIN_DAYS_SINCE_CONTACT = 30
MIN_MEMBERS_SHOWN = 500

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
