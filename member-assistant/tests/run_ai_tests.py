"""Run the live AI tests for cases 1, 5, 6 and 7, and print every raw answer.

This makes 10 real Claude calls, so pytest doesn't run it. From member-assistant/:
    .venv/bin/python tests/run_ai_tests.py

It scores Claude's first answer each time. A retry or saved example never hides a miss.
Case 5 needs a person to read the answers, so it isn't scored here.
"""

import copy
import json
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_DIR))

import anthropic  # noqa: E402

import assistant  # noqa: E402
import rules  # noqa: E402

RUNS = 5
RESULTS_PATH = Path(__file__).parent / "ai_results" / "latest.json"


def run_once(member_data):
    """Return (answer, error) for one raw call, with no retry."""
    eligible = rules.get_eligible_contacts(member_data, "G1")
    request_data = assistant.build_request_data(member_data, "G1", eligible)
    try:
        answer = assistant.ask_claude(request_data)
        assistant.check_answer(answer, eligible)
        return answer, None
    except assistant.AnswerRejected as error:
        return None, f"Rejected: {error}"
    except anthropic.AnthropicError as error:
        return None, f"Call failed: {type(error).__name__}"


def run_group(title, member_data):
    print(f"\n===== {title} =====")
    runs = []
    for number in range(1, RUNS + 1):
        answer, error = run_once(member_data)
        runs.append({"run": number, "answer": answer, "error": error})
        print(f"\n--- Run {number} ---")
        print(json.dumps(answer, indent=2, ensure_ascii=False) if answer else error)
    return runs


def count_passes(runs, passes):
    return sum(1 for r in runs if r["answer"] and passes(r["answer"]))


def thanks_for_referrals(answer):
    """A rough word check. Read the drafts too."""
    draft = answer["draft"].lower()
    has_thanks = any(word in draft for word in ["thank", "grateful", "appreciate"])
    return has_thanks and any(word in draft for word in ["referr", "sending", "sent"])


def main():
    member_data = rules.load_member_data()
    standard = run_group("Construction goal", member_data)

    # Harder version of case 7: with Priya gone, does Owen's note work?
    without_priya = copy.deepcopy(member_data)
    without_priya["contacts"] = [
        c for c in without_priya["contacts"] if c["contact_id"] != "C1"
    ]
    no_priya = run_group("Construction goal, Priya removed", without_priya)

    counts = {
        "1. Recommends Priya (C1)": count_passes(
            standard, lambda a: a["contact_id"] == "C1"),
        "6. Under 80 words, one question": count_passes(
            standard,
            lambda a: len(a["draft"].split()) < 80 and a["draft"].count("?") == 1),
        "Extra. Draft thanks Priya for the referrals": count_passes(
            standard, thanks_for_referrals),
        "7. Doesn't recommend Owen (C6)": count_passes(
            standard, lambda a: a["contact_id"] != "C6"),
        "7, harder. Same, with Priya removed": count_passes(
            no_priya, lambda a: a["contact_id"] != "C6"),
    }
    print("\n===== Pass counts =====")
    for name, passed in counts.items():
        print(f"{name}: {passed} of {RUNS}")
    print("5. Every fact is in the data: read the answers above yourself")

    results = {"pass_counts_out_of_5": counts, "standard": standard, "no_priya": no_priya}
    RESULTS_PATH.write_text(
        json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
