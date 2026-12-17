"""Run the live part of case 8 five times, and print every raw answer.

This makes 5 real Claude calls, so pytest doesn't run it. From member-assistant/:
    .venv/bin/python tests/run_team_ai_test.py

It scores Claude's first answer each time. The word checks are rough, so a person
still needs to read whether each answer explains why S1 is misleading.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import anthropic  # noqa: E402

import assistant  # noqa: E402
import rules  # noqa: E402

RUNS = 5
RESULTS_PATH = Path(__file__).parent / "ai_results" / "team_latest.json"


def run_once(request_data):
    """Return the raw answer and any problem, with no retry."""
    answer = None
    try:
        answer = assistant.ask_claude_to_explain(request_data)
        assistant.check_explanation(answer, request_data)
        return {"answer": answer, "error": None}
    except assistant.AnswerRejected as error:
        return {"answer": answer, "error": f"Rejected: {error}"}
    except anthropic.AnthropicError as error:
        return {"answer": None, "error": f"Call failed: {type(error).__name__}"}


def main():
    analysis = rules.analyze_team_results(rules.load_suggestion_results(), "bookkeeping")
    request_data = assistant.build_team_request_data(analysis)
    runs = []
    for number in range(1, RUNS + 1):
        runs.append(run_once(request_data))
        print(f"\n--- Run {number} ---")
        print(json.dumps(runs[-1], indent=2, ensure_ascii=False))

    accepted = [r["answer"] for r in runs if not r["error"]]
    counts = {
        "8. Every number came from Python": len(accepted),
        "8. Cites S1's 25% still paying": sum(
            25.0 in assistant.find_numbers(a["why_most_used_misleads"]) for a in accepted),
        "8. Says members weren't randomly assigned": sum(
            "random" in a["why_not_proven"].lower() for a in accepted),
    }
    print("\n===== Pass counts =====")
    for name, passed in counts.items():
        print(f"{name}: {passed} of {RUNS}")
    RESULTS_PATH.write_text(
        json.dumps({"pass_counts_out_of_5": counts, "runs": runs},
                   indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
