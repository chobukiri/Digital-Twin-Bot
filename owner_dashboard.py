# owner_dashboard.py
"""The owner's dashboard: read-only, on this computer only. Start it with start_dashboard.bat.

It shows private notes, so it must never be deployed (the public site is app.py). Nothing can be changed
here: owner_readonly locks the database clients, and Discord is the only place to edit.
"""
import logging

import streamlit as st

st.set_page_config(page_title="Owner dashboard", page_icon=":material/lock:", layout="wide")

import owner_readonly  # noqa: E402

problem = owner_readonly.guard(st.get_option("server.address"), st.context.headers.get("Host"))
if problem:
    st.error(problem, icon=":material/lock:")
    st.stop()
owner_readonly.lock()  # before every other project module

import pandas as pd  # noqa: E402

import facts_store  # noqa: E402
import owner_data as data  # noqa: E402

PURPLE, ORANGE = "#6D4AFF", "#D97706"  # two series, checked for colour blindness
PURPLES, GREYS = ("#C9BCFF", "#DDD5FF", "#EDE9FF"), ("#D4D4D8", "#E7E7EA", "#F1F1F3")  # the map, per level
INK = "#52525B"


@st.cache_resource(ttl=60, show_spinner="Reading the database…")
def load(days: int):
    return data.load(days)


def table(rows, empty: str, alt: str, **columns) -> None:
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, alt=alt, column_config=columns or None)
    else:
        st.caption(empty)


def bars(rows, name: str, series: list[tuple[str, str]], alt: str, across: bool = False, height: int = 300) -> None:
    """A bar chart, stacked when there are two series. `across` = horizontal, for names."""
    ink = {"color": INK}
    category = {"type": "category", "axisTick": {"show": False}, "axisLabel": ink, "inverse": across}
    value = {"type": "value", "minInterval": 1, "axisLabel": ink, "splitLine": {"lineStyle": {"color": "#E7E7E7"}}}
    spec = {
        "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
        "grid": {"left": 8, "right": 24, "top": 40 if len(series) > 1 else 12, "bottom": 8, "containLabel": True},
        "dataset": {"source": pd.DataFrame(rows)},
        "xAxis": value if across else category,
        "yAxis": category if across else value,
        "series": [{"type": "bar", "name": s, "stack": "all", "barMaxWidth": 24,
                    "itemStyle": {"color": colour, "borderColor": "#FFFFFF", "borderWidth": 1},
                    "encode": {"y": name, "x": s} if across else {"x": name, "y": s}} for s, colour in series],
    }
    if len(series) > 1:
        spec["legend"] = {"top": 0, "left": 0, "textStyle": ink}
    st.echarts_chart(spec, alt=alt, height=height)


def paint(row, shades) -> None:
    row["itemStyle"] = {"color": shades[0]}
    for child in row.get("children", []):
        paint(child, shades[1:] or shades)


st.title("Owner dashboard")
with st.container(horizontal=True, vertical_alignment="bottom"):
    days = st.segmented_control("Visitors of the last", [7, 30, 90], default=30, format_func=lambda d: f"{d} days") or 30
    if st.button("Read again", icon=":material/refresh:"):
        load.clear()
    st.caption(":material/lock: Only on this computer · read-only · change things in Discord")

try:
    snap = load(days)
except Exception as exc:
    logging.getLogger(__name__).exception("The dashboard could not be loaded")
    st.error(f"The database can't be read ({type(exc).__name__}). Check the connection and .env.")
    st.stop()
if snap.missing:
    st.warning("Could not read: " + ", ".join(snap.missing) + ". These parts are empty.")

facts = data.active(snap)
public = sum(f["visibility"] == "public" for f in facts)
waiting, words = data.waiting_cards(snap), data.word_table(snap, "pending")
with st.grid(4, min_column_width=180):
    st.metric("Active facts", len(facts), border=True)
    st.metric("Public / owner only", f"{public} / {len(facts) - public}", border=True)
    st.metric("Cards waiting", len(waiting), border=True)
    st.metric("Words waiting", len(words), border=True)
    st.metric(f"Visitors / messages, {days} days", f"{data.visitors(snap)} / {len(snap.messages)}", border=True)
    st.metric("Comparisons / job scopes", f"{snap.matches} / {snap.offers}", border=True)
    st.metric(f"Feedback, {days} days / not done", f"{snap.feedback} / {snap.feedback_open}", border=True)
    st.metric("Bot's own model calls today", data.calls_today(snap), border=True)

overview, map_tab, list_tab, review, people = st.tabs(["Overview", "Category map", "All facts", "Review", "Visitors"])

with overview:
    left, right = st.columns(2, gap="medium")
    with left.container(border=True):
        st.subheader("Facts by topic")
        bars(data.by_topic(snap), "Topic", [("Public", PURPLE), ("Owner only", ORANGE)],
             "Active facts by topic, public and owner only", across=True)
    with right.container(border=True):
        st.subheader("Facts saved per week")
        growth = data.growth(snap)
        if growth:
            bars(growth, "Week", [("New", PURPLE), ("New version", ORANGE)], "Facts saved per week, new ones and new versions")
        else:
            st.caption("No facts yet.")
    few = data.gaps(snap)
    if few:
        st.info("Few facts about: " + ", ".join(few) + ". Try `!interview <topic>` in Discord.", icon=":material/lightbulb:")
    st.subheader("Facts to look at")
    table(data.to_check(snap), "Nothing is due for a check.", "Facts due for a check")

with map_tab:
    tree = data.category_tree(snap)
    if tree:
        for row in tree:
            paint(row, GREYS if row["name"] == data.NOT_FILED else PURPLES)
        st.caption("A bigger block holds more facts. Grey: not filed in a category yet, shown by topic.")
        st.echarts_chart({
            "tooltip": {"formatter": "{b}: {c}"},
            "series": [{
                "type": "treemap", "data": tree, "left": 0, "right": 0, "top": 0, "bottom": 0, "roam": False, "nodeClick": False,
                "breadcrumb": {"show": False}, "itemStyle": {"borderColor": "#FFFFFF", "borderWidth": 2, "gapWidth": 2},
                "label": {"color": "#191919", "formatter": "{b} ({c})", "overflow": "truncate"},
                "upperLabel": {"show": True, "height": 24, "color": "#191919", "formatter": "{b} ({c})"},
                "levels": [{"upperLabel": {"show": False}}]}],
        }, alt="Active facts by category", height=420)
        where = st.selectbox("Facts in", data.all_paths(snap), index=None, placeholder="Choose a category…")
        if where:
            table(data.fact_table(snap, path=where), "No facts.", f"Facts in {where}")
    else:
        st.caption("No facts yet.")

with list_tab:
    with st.grid(4, min_column_width=200):
        topics = st.multiselect("Topics", facts_store.TOPICS, placeholder="All topics")
        who = st.selectbox("Who can see it", ["All", "Public", "Owner only"])
        status = st.selectbox("Status", ["active", "superseded", "rejected", "pending", "all"])
        search = st.text_input("Search", placeholder="words or a number")
    vis = {"Public": "public", "Owner only": "owner_only"}.get(who)
    rows = data.fact_table(snap, topics, vis, status, words=search or "")
    st.caption(f"{len(rows)} fact{'' if len(rows) == 1 else 's'}")
    table(rows, "No facts match.", "Facts", Fact=st.column_config.TextColumn(width="large"))

with review:
    st.subheader("Cards waiting for you")
    table(waiting, "Nothing is waiting.", "Cards waiting")
    st.subheader("Words waiting for you")
    table(words, "No words are waiting.", "Unknown words waiting")
    st.subheader("Cards so far")
    st.caption(" · ".join(f"{name}: {n}" for name, n in data.decided(snap).items()))
    st.subheader("Words ignored by themselves")
    table(data.word_table(snap, "expired"), "None.", "Words ignored by themselves")

with people:
    if snap.messages:
        with st.container(border=True):
            st.subheader("Messages per day")
            bars(data.per_day(snap, days), "Day", [("Messages", PURPLE)], "Visitors' messages per day", height=240)
        left, right = st.columns(2, gap="medium")
        with left.container(border=True):
            st.subheader("What they asked about")
            asked = data.asked_topics(snap)
            if asked:
                bars(asked, "Topic", [("Questions", PURPLE)], "Questions by topic", across=True)
            else:
                st.caption("No questions yet.")
        with right.container(border=True):
            st.subheader("Asked most")
            table(data.asked_most(snap), "No questions yet.", "Questions asked most")
    else:
        st.caption("No visitor wrote in this time. Your own tests are left out.")
    st.subheader("Couldn't be answered")
    table(data.unanswered(snap), "Every question had a fact.", "Unanswered questions")
    st.subheader("What interviewers looked for (A good fit?)")
    table(data.looked_for(snap), "No comparison in this time.", "Requirements from comparisons")
