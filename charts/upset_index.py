
import altair as alt
import streamlit as st
import logging

from database.upset_stats import load_upset_stats
from analytics.upset_index import calculate_upset_index
from analytics.upset_index import calculate_category_luck
from analytics.category_rankings import CATEGORY_ORDER

BASELINES = {
    "All previous weeks": 0,
    "Last 3 weeks": 3,
    "Last 5 weeks": 5,
    "Last 10 weeks": 10,
}

METRICS = {
    "Net Luck Index": "luck_index",
    "Lucky Wins": "lucky_wins",
    "Unlucky Losses": "unlucky_losses",
    "Net Upset Index": "upset_index",
    "Upset Wins": "upset_wins",
    "Upset Losses": "upset_losses",
}


def render_upset_index():

    st.divider()
    st.subheader("🍀 Luck & Upset Index")

    col1, col2 = st.columns(2)

    with col1:
        baseline = st.selectbox(
            "Historical baseline",
            list(BASELINES),
            key="upset_baseline",
        )

    with col2:
        threshold = st.slider(
            "Minimum historical difference (%)",
            min_value=0,
            max_value=50,
            value=10,
            step=1,
            key="upset_threshold",
        )

    try:
        data = load_upset_stats(BASELINES[baseline])

    except Exception:
        logging.exception("Failed to load upset statistics")
        st.error("Could not load upset statistics.")
        return

    if data.empty:
        st.info("Not enough historical data yet.")
        return

    weeks = sorted(data["week"].unique())

    col3, col4 = st.columns(2)

    with col3:
        selected_week = st.selectbox(
            "Choose a week",
            ["All Weeks"] + [f"Week {int(w)}" for w in weeks],
            key="upset_week",
        )

    with col4:
        selected_category = st.selectbox(
            "Choose a category",
            ["All Categories"] + sorted(data["category"].unique()),
            key="upset_category",
        )

    
    if selected_week != "All Weeks":
        week = int(selected_week.split()[-1])
        data = data[data["week"] == week].copy()

    category_luck_data = data.copy()

    if selected_category != "All Categories":
        data = data[data["category"] == selected_category].copy()

    
    totals = calculate_upset_index(data, threshold)

    if totals.empty:
        st.info("No data for the selected filters.")
        return

    metric = st.selectbox(
        "Choose a metric",
        list(METRICS),
        key="upset_metric",
    )

    metric_col = METRICS[metric]

    ranked = totals.sort_values(
        metric_col, ascending=False
    ).copy()

    chart = (
        alt.Chart(ranked)
        .mark_bar(cornerRadiusEnd=4)
        .encode(
            x=alt.X(
                f"{metric_col}:Q",
                title=metric,
                axis=alt.Axis(format="d", tickMinStep=1),
            ),
            y=alt.Y(
                "team_name:N",
                sort=ranked["team_name"].tolist(),
                title=None,
            ),
            color=alt.condition(
                alt.datum[metric_col] < 0,
                alt.value("#E05252"),
                alt.value(
                    "#E05252"
                    if metric_col in ("unlucky_losses", "upset_losses")
                    else "#2BAE66"
                ),
            ),
            tooltip=[
                alt.Tooltip("team_name:N", title="Team"),
                alt.Tooltip(f"{metric_col}:Q", title=metric),
            ],
        )
        .properties(height=max(340, 35 * len(ranked)))
    )

    st.altair_chart(chart, width="stretch")

    table = ranked[
        [
            "team_name",
            "upset_wins",
            "upset_losses",
            "lucky_wins",
            "unlucky_losses",
            "upset_index",
            "luck_index",
        ]
    ].copy()

    table.columns = [
        "Team",
        "Upset Wins",
        "Upset Losses",
        "Lucky Wins",
        "Unlucky Losses",
        "Upset Index",
        "Luck Index",
    ]

    st.dataframe(table, width="stretch", hide_index=True)

    st.caption(
        "Expected results are based on previous weeks only. "
        "Week 1 is excluded. Luck Index = Lucky Wins - Unlucky Losses."
    )

    st.divider()
    st.subheader("🍀 Luck by Category")

    teams = (
        category_luck_data.sort_values("week")
        .drop_duplicates("team_id", keep="last")
        .sort_values("team_name")
    )

    team_names = teams.set_index("team_id")["team_name"].to_dict()
    team_ids = teams["team_id"].tolist()

    selected_team = st.selectbox(
        "Select team",
        options=team_ids,
        index=team_ids.index(6) if 6 in team_ids else 0,
        format_func=lambda team_id: team_names[team_id],
        key="luck_category_team",
    )

    category_totals = calculate_category_luck(
        category_luck_data,
        selected_team,
        threshold,
    )


    max_abs = max(
        1,
        int(category_totals["lucky_wins"].max()),
        int(category_totals["unlucky_losses"].max()),
    )

    chart = (
        alt.Chart(category_totals)
        .transform_fold(
            ["lucky_wins", "unlucky_losses"],
            as_=["result_type", "count"],
        )
        .transform_calculate(
            signed_count=(
                "datum.result_type === 'unlucky_losses' "
                "? -datum.count : datum.count"
            )
        )
        .mark_bar(cornerRadiusEnd=4)
        .encode(
            x=alt.X(
                "signed_count:Q",
                title="Unlucky Losses / Lucky Wins",
                scale=alt.Scale(domain=[-max_abs, max_abs]),
                axis=alt.Axis(format="d", tickMinStep=1),
                stack=None,
            ),
            y=alt.Y(
                "category:N",
                sort=CATEGORY_ORDER,
                title=None,
            ),
            color=alt.Color(
                "result_type:N",
                scale=alt.Scale(
                    domain=["lucky_wins", "unlucky_losses"],
                    range=["#2BAE66", "#E05252"],
                ),
                legend=None,
            ),
            tooltip=[
                alt.Tooltip("category:N", title="Category"),
                alt.Tooltip("lucky_wins:Q", title="Lucky Wins"),
                alt.Tooltip("unlucky_losses:Q", title="Unlucky Losses"),
                alt.Tooltip("luck_index:Q", title="Net Luck Index"),
            ],
        )
        .properties(height=385)
    )

    st.altair_chart(chart, width="stretch")

    st.caption(
        "Category luck is calculated using the selected "
        "historical baseline, week and threshold."
    )


