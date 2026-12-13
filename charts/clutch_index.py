
import altair as alt
import streamlit as st
import logging

from database.clutch_stats import load_clutch_stats

from analytics.clutch_index import (
    calculate_clutch_index,
    calculate_category_clutch,
)

from analytics.category_rankings import CATEGORY_ORDER


METRICS = {
    "Net Clutch Index": "clutch_index",
    "Close Wins": "close_wins",
    "Close Losses": "close_losses",
    "Clutch Win Rate": "clutch_win_rate",
    "Wins / Losses": "both",
}

CLUTCH_CATEGORIES = [
    category for category in CATEGORY_ORDER
    if category != "DD"
]


def build_diverging_chart(data, label_column, sort_order, height):

    max_abs = max(
        1,
        int(data["close_wins"].max()),
        int(data["close_losses"].max()),
    )

    return (
        alt.Chart(data)
        .transform_fold(
            ["close_wins", "close_losses"],
            as_=["result_type", "count"],
        )
        .transform_calculate(
            signed_count=(
                "datum.result_type === 'close_losses' "
                "? -datum.count : datum.count"
            )
        )
        .mark_bar(cornerRadiusEnd=4)
        .encode(
            x=alt.X(
                "signed_count:Q",
                title="Close Losses / Close Wins",
                scale=alt.Scale(
                    domain=[-max_abs, max_abs]
                ),
                axis=alt.Axis(format="d", tickMinStep=1),
                stack=None,
            ),
            y=alt.Y(
                f"{label_column}:N",
                sort=sort_order,
                title=None,
                axis=alt.Axis(labelLimit=250),
            ),
            color=alt.Color(
                "result_type:N",
                scale=alt.Scale(
                    domain=["close_wins", "close_losses"],
                    range=["#2BAE66", "#E05252"],
                ),
                legend=None,
            ),
            tooltip=[
                alt.Tooltip(
                    f"{label_column}:N",
                    title="Name",
                ),
                alt.Tooltip(
                    "close_wins:Q",
                    title="Close Wins",
                ),
                alt.Tooltip(
                    "close_losses:Q",
                    title="Close Losses",
                ),
                alt.Tooltip(
                    "clutch_index:Q",
                    title="Clutch Index",
                ),
                alt.Tooltip(
                    "clutch_win_rate:Q",
                    title="Win Rate (%)",
                    format=".1f",
                ),
            ],
        )
        .properties(height=height)
    )


def render_clutch_index():

    st.divider()
    st.subheader("🎯 Clutch Index")

    try:
        data = load_clutch_stats()

    except Exception:
        logging.exception("Failed to load clutch statistics")
        st.error("Could not load clutch statistics.")
        return

    if data.empty:
        st.info("No clutch data available.")
        return

    weeks = sorted(data["week"].unique())

    col1, col2 = st.columns(2)

    with col1:
        selected_week = st.selectbox(
            "Choose a week",
            ["All Weeks", "Latest Week"]
            + [f"Week {int(w)}" for w in weeks],
            key="clutch_week",
        )

    with col2:
        selected_category = st.selectbox(
            "Choose a category",
            ["All Categories"] + CLUTCH_CATEGORIES,
            key="clutch_category",
        )

    if selected_week == "Latest Week":
        data = data[
            data["week"] == max(weeks)
        ].copy()

    elif selected_week != "All Weeks":
        week = int(selected_week.split()[-1])
        data = data[data["week"] == week].copy()

    # Preserve all categories for the second chart.
    category_clutch_data = data.copy()

    if selected_category != "All Categories":
        data = data[
            data["category"] == selected_category
        ].copy()

    totals = calculate_clutch_index(data)

    if totals.empty:
        st.info("No data for the selected filters.")
        return

    metric = st.selectbox(
        "Choose a metric",
        list(METRICS),
        key="clutch_metric",
    )

    metric_col = METRICS[metric]

    sort_column = (
        "clutch_index"
        if metric_col == "both"
        else metric_col
    )

    ranked = totals.sort_values(
        sort_column,
        ascending=False,
    ).copy()

    height = max(340, 35 * len(ranked))

    if metric_col == "both":

        chart = build_diverging_chart(
            ranked,
            "team_name",
            ranked["team_name"].tolist(),
            height,
        )

    else:

        if metric_col == "clutch_index":

            max_abs = max(
                1,
                int(ranked[metric_col].abs().max()),
            )

            scale = alt.Scale(
                domain=[-max_abs, max_abs]
            )

        elif metric_col == "clutch_win_rate":

            scale = alt.Scale(domain=[0, 100])

        else:

            scale = alt.Scale(zero=True)

        axis = (
            alt.Axis(format=".0f", labelExpr="datum.label + '%'")
            if metric_col == "clutch_win_rate"
            else alt.Axis(format="d", tickMinStep=1)
        )

        color = (
            alt.value("#E05252")
            if metric_col == "close_losses"
            else alt.condition(
                alt.datum[metric_col] < (
                    50 if metric_col == "clutch_win_rate" else 0
                ),
                alt.value("#E05252"),
                alt.value("#2BAE66"),
            )
        )

        chart = (
            alt.Chart(ranked)
            .mark_bar(cornerRadiusEnd=4)
            .encode(
                x=alt.X(
                    f"{metric_col}:Q",
                    title=metric,
                    scale=scale,
                    axis=axis,
                ),
                y=alt.Y(
                    "team_name:N",
                    sort=ranked["team_name"].tolist(),
                    title=None,
                    axis=alt.Axis(labelLimit=250),
                ),
                color=color,
                tooltip=[
                    alt.Tooltip("team_name:N", title="Team"),
                    alt.Tooltip("close_wins:Q", title="Close Wins"),
                    alt.Tooltip("close_losses:Q", title="Close Losses"),
                    alt.Tooltip("clutch_index:Q", title="Clutch Index"),
                    alt.Tooltip(
                        "clutch_win_rate:Q",
                        title="Win Rate (%)",
                        format=".1f",
                    ),
                ],
            )
            .properties(height=height)
        )

    st.altair_chart(chart, width="stretch")

    table = ranked[
        [
            "team_name",
            "close_wins",
            "close_losses",
            "close_matchups",
            "clutch_index",
            "clutch_win_rate",
        ]
    ].copy()

    table.columns = [
        "Team",
        "Close Wins",
        "Close Losses",
        "Close Matchups",
        "Clutch Index",
        "Win Rate",
    ]

    st.dataframe(
        table,
        width="stretch",
        hide_index=True,
        column_config={
            "Win Rate": st.column_config.NumberColumn(
                format="%.1f%%",
            ),
        },
    )

    st.caption(
        "Clutch Index = Close Wins - Close Losses. "
        "Double-doubles and tied categories are excluded."
    )

    # ------------------------------------------
    # Clutch by Category
    # ------------------------------------------

    st.divider()
    st.subheader("🎯 Clutch by Category")

    teams = (
        category_clutch_data.sort_values("week")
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
        key="clutch_category_team",
    )

    category_totals = calculate_category_clutch(
        category_clutch_data,
        selected_team,
    )

    if category_totals.empty:
        st.info("No category data available.")
        return

    wins = int(category_totals["close_wins"].sum())
    losses = int(category_totals["close_losses"].sum())

    win_rate = (
        f"{wins / (wins + losses):.1%}"
        if wins + losses > 0
        else "—"
    )

    m1, m2, m3, m4 = st.columns(4)

    m1.metric("Close Wins", wins)
    m2.metric("Close Losses", losses)
    m3.metric("Clutch Index", wins - losses)
    m4.metric("Win Rate", win_rate)

    chart = build_diverging_chart(
        category_totals,
        "category",
        CLUTCH_CATEGORIES,
        350,
    )

    st.altair_chart(chart, width="stretch")

    st.caption(
        "🟢 Close Wins | 🔴 Close Losses. "
        "Both results are displayed separately."
    )

    # ------------------------------------------
    # Clutch threshold reference
    # ------------------------------------------

    with st.expander("Clutch thresholds"):

        thresholds = (
            category_clutch_data[
                ["category", "threshold"]
            ]
            .drop_duplicates()
            .copy()
        )

        st.dataframe(
            thresholds,
            width="stretch",
            hide_index=True,
        )





