"""The screen for the demo: a Member tab and a Team tab.

This file only shows things and remembers clicks. rules.py makes the decisions and
does the math. assistant.py talks to Claude and checks the answers.

Run it from member-assistant/:
    .venv/bin/streamlit run app.py
"""

import re
from datetime import date

import streamlit as st

import assistant
import rules

NOTICE = (
    "Concept demo. The people, businesses and usage data are fictional. "
    "The AI responses are live."
)

FACT_LABELS = {
    "name": "Name",
    "business": "Business",
    "past_referrals": "Past referrals",
    "last_contact": "Last contact",
    "days_since_last_contact": "Days since last contact",
    "can_reach": "Can reach",
    "notes": "Notes",
}


# --- Helpers -----------------------------------------------------------------

def plain(text):
    """Show text exactly as written, so data or AI text can't add links or formatting."""
    return re.sub(r"([!-/:-@\[-`{-~])", r"\\\1", str(text))


def start_session():
    """Set up what the app remembers. Refreshing the page starts over."""
    defaults = {
        "ai_calls": 0,
        "recommendations": {},  # goal_id -> result
        "drafts": {},           # goal_id -> Marisol's edited message
        "used": set(),          # goal_ids whose suggestion was used
        "explanation": None,
        "decision": None,
    }
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)


@st.cache_resource
def shared_call_count():
    """One counter shared by every visitor. It starts over if the app restarts."""
    return {"day": None, "calls": 0}


def with_call_limit(ask):
    """Count each AI call, and refuse once the session or daily limit is reached."""
    def limited(request_data):
        shared = shared_call_count()
        if shared["day"] != date.today():
            shared.update(day=date.today(), calls=0)
        if st.session_state.ai_calls >= assistant.MAX_CALLS_PER_SESSION:
            raise assistant.AnswerRejected("This session reached its AI call limit")
        if shared["calls"] >= assistant.MAX_CALLS_PER_DAY:
            raise assistant.AnswerRejected("The app reached its daily AI call limit")
        st.session_state.ai_calls += 1
        shared["calls"] += 1
        return ask(request_data)
    return limited


# --- Member tab --------------------------------------------------------------

def show_member_tab(member_data):
    member = member_data["member"]
    today = date.fromisoformat(member_data["demo_date"])
    st.info(NOTICE)
    st.header(f"Welcome, {plain(member['name'].split()[0])}")
    st.caption(
        f"{plain(member['business_name'])} · {plain(member['business_type'])} · "
        f"{plain(member['plan'])} plan · Demo date: {today:%B} {today.day}, {today.year}"
    )

    labels = {g["goal_id"]: g["label"] for g in member_data["goals"]}
    goal_id = st.radio(
        "What do you want to work on?", list(labels), format_func=lambda goal: plain(labels[goal]), index=None,
    )
    if goal_id is None:
        return

    if goal_id not in st.session_state.recommendations:
        if not st.button("Suggest my next step", type="primary"):
            return
        with st.spinner("Looking through your contacts..."):
            st.session_state.recommendations[goal_id] = assistant.recommend(
                member_data, goal_id, ask=with_call_limit(assistant.ask_claude))
        st.rerun()

    result = st.session_state.recommendations[goal_id]
    if result["source"] == "no_match":
        st.subheader(result["message"])
        st.write(
            "Nobody you can message right now has a connection to this group. "
            "It's better to wait than to send a message that won't help."
        )
    elif result["source"] == "unavailable":
        st.warning(result["message"])
        if st.button("Try again"):
            del st.session_state.recommendations[goal_id]
            st.rerun()
    else:
        show_recommendation(member_data, goal_id, result, today)


def show_recommendation(member_data, goal_id, result, today):
    answer = result["answer"]
    contact = next(
        c for c in member_data["contacts"] if c["contact_id"] == answer["contact_id"])
    days = rules.days_since_contact(contact, today)

    if result["source"] == "saved":
        st.warning(result["message"])
    st.subheader(f"Reach out to {plain(contact['name'])}")
    st.caption(f"{plain(contact['business'])} · Last contacted {days} days ago")
    st.markdown(f"**Why this person:** {plain(answer['reason'])}")
    st.markdown(f"**Why now:** {plain(answer['why_now'])}")

    with st.expander("Facts used"):
        # Values come from the data file. Claude only says which ones it used.
        details = {**contact, "days_since_last_contact": days}
        for field in dict.fromkeys(answer["facts_used"]):
            value = details[field]
            value = ", ".join(value) if isinstance(value, list) else value
            st.markdown(f"- {FACT_LABELS[field]}: {plain(value)}")

    # Keep her edits when she switches goals and comes back.
    box = f"draft_box_{goal_id}"
    if box not in st.session_state:
        st.session_state[box] = st.session_state.drafts.get(goal_id, answer["draft"])
    st.session_state.drafts[goal_id] = st.text_area(
        "Your message (edit anything you like)", key=box, height=200)
    st.caption("This demo doesn't send messages.")

    if goal_id not in st.session_state.used:
        if st.button("I used this", type="primary"):
            st.session_state.used.add(goal_id)
            st.rerun()
    else:
        st.success("Marked as used.")

    step = rules.plan_member_step(member_data, goal_id)
    if rules.should_show_upgrade_offer(step, goal_id in st.session_state.used):
        with st.container(border=True):
            st.markdown("**Want a new suggestion like this each week?**")
            st.write("Upgrade to get one useful next step every week.")
            if st.button("See the paid plan"):
                st.caption("This is a concept demo, so there's nothing to buy.")


# --- Team tab ----------------------------------------------------------------

def show_team_tab(results):
    st.info(NOTICE)
    st.header("Which suggestions lead to members who stay?")
    business_type = st.selectbox(
        "Business type", ["bookkeeping", "dog grooming"],
        help="Dog grooming has no results, to show what happens without data.",
    )
    analysis = rules.analyze_team_results(results, business_type)
    if analysis["recommended"] is None:
        choice = rules.choose_suggestion(results, business_type)
        st.subheader(choice["suggestion"])
        st.write(choice["basis"])
        return

    show_results(analysis)
    if analysis["test"]:
        show_proposed_test(analysis)


def show_results(analysis):
    best, most_used = analysis["recommended"], analysis["most_used"]
    st.markdown(f"**Most used:** {plain(most_used['suggestion'])}")
    st.markdown(f"**Recommended to test:** {plain(best['suggestion'])}")
    st.caption("Ranked by members still paying at 90 days per 1,000 shown.")
    st.table([
        {
            "Suggestion": plain(row["suggestion"]),
            "Shown": f"{row['shown']:,}",
            "Used": f"{row['used']:,}",
            "Upgraded in 14 days": str(row["upgraded_14d"]),
            "Paying at 90 days": str(row["paying_90d"]),
            "Paying per 1,000 shown": row["label"] or f"{row['paying_per_1000']:.1f}",
        }
        for row in analysis["ranked"] + analysis["not_enough_data"]
    ])
    st.caption(
        f"A suggestion needs at least {rules.MIN_MEMBERS_SHOWN} members shown to be ranked.")


def show_proposed_test(analysis):
    test = analysis["test"]
    st.subheader("Proposed test")
    st.markdown(
        f"**{plain(test['question'])}**\n\n"
        f"- **Setup:** {plain(test['setup'])}\n"
        f"- **Main measure:** {plain(test['main_measure'])}\n"
        f"- **Early signals:** {plain(test['early_signals'])}\n"
        f"- **Watch for:** {plain(test['watch_for'])}\n"
        f"- **Size:** about {test['members_per_group']:,} members per group, to detect a "
        f"move from {test['current_rate_pct']:g}% to {test['hoped_for_rate_pct']:g}% "
        f"({test['confidence_pct']}% confidence, {test['power_pct']}% power)\n"
        f"- **Keep learning:** {plain(test['keep_learning'])}"
    )
    show_explanation(analysis)
    show_decision()


def show_explanation(analysis):
    result = st.session_state.explanation
    if result is None or result["source"] == "unavailable":
        if result:
            st.warning(result["message"])
        if st.button("Explain this in plain English"):
            with st.spinner("Writing the explanation..."):
                st.session_state.explanation = assistant.explain_team_results(
                    analysis, ask=with_call_limit(assistant.ask_claude_to_explain))
            st.rerun()
        return

    with st.container(border=True):
        if result["source"] == "saved":
            st.warning(result["message"])
        answer = result["answer"]
        st.markdown(f"**Why the most-used one misleads:** "
                    f"{plain(answer['why_most_used_misleads'])}")
        st.markdown(f"**Why this isn't proof:** {plain(answer['why_not_proven'])}")
        st.markdown(f"**What the test does:** {plain(answer['test_in_plain_english'])}")


def show_decision():
    st.markdown("**Your decision**")
    approve, reject = st.columns(2)
    if approve.button("Approve test", width="stretch"):
        st.session_state.decision = "approved"
    if reject.button("Reject test", width="stretch"):
        st.session_state.decision = "rejected"
    if st.session_state.decision:
        st.success(f"Decision recorded: {st.session_state.decision}. Nothing launches.")
    else:
        st.caption("This only records your decision on screen. Nothing launches.")


# --- Page --------------------------------------------------------------------

st.set_page_config(page_title="Member Assistant demo", layout="centered")
start_session()
st.title("Member Assistant")
member_tab, team_tab = st.tabs(["Member", "Team"])
with member_tab:
    show_member_tab(rules.load_member_data())
with team_tab:
    show_team_tab(rules.load_suggestion_results())
