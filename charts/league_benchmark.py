
import pandas as pd
import streamlit as st
import logging

from database.league_benchmark import (
    load_league_benchmark,
    load_team_benchmarks,
    load_benchmark_excluded_weeks,
)

from database.weekly_stats import load_weekly_team_stats

from analytics.league_benchmark import (
    calculate_benchmark,
    BENCHMARK_COLUMNS,
)


PERIODS = {
    "All Weeks": 0,
    "Last 3 Weeks": 3,
    "Last 5 Weeks": 5,
    "Last 10 Weeks": 10,
    "Last 20 Weeks": 20,
    "Latest Week": 1,
    "Single Week": 1,
}


def benchmark_color(value):

    if pd.isna(value) or abs(value) < 0.0001:
        return ""

    intensity = min(abs(value) / 30, 1)

    opacity = 0.15 + intensity * 0.55

    if value > 0:
        return f"background-color: rgba(46, 204, 113, {opacity})"

    return f"background-color: rgba(231, 76, 60, {opacity})"


def render_league_benchmark():

    st.divider()
    st.subheader("📊 League Average Benchmark")

    col1, col2 = st.columns(2)

    with col1:
        period = st.selectbox(
            "Performance period",
            list(PERIODS),
            key="benchmark_period",
        )

    with col2:
        display_mode = st.selectbox(
            "Display mode",
            ["Average Values", "Percentage Difference"],
            key="benchmark_display_mode",
        )

    week = None

    try:

        if period == "Single Week":

            weekly_data = load_weekly_team_stats()

            if weekly_data.empty:
                st.info("No weekly data available.")
                return

            weeks = sorted(
                weekly_data["week"].unique(),
                reverse=True,
            )

            week = st.selectbox(
                "Select week",
                weeks,
                format_func=lambda w: f"Week {w}",
                key="benchmark_week",
            )

            week = int(week)

        league = load_league_benchmark()

        teams = load_team_benchmarks(
            period_weeks=PERIODS[period],
            week=week,
        )

        excluded_weeks = load_benchmark_excluded_weeks()

    except Exception:
        logging.exception("Failed to load benchmark data")
        st.error("Could not load benchmark data.")
        return

    if teams.empty or league.empty:
        st.info("No data available for the selected period.")
        return

    team_names = (
        teams.set_index("team_id")["team_name"]
        .to_dict()
    )

    team_ids = sorted(
        team_names,
        key=lambda team_id: team_names[team_id],
    )

    selected_teams = st.multiselect(
        "Select teams",
        options=team_ids,
        default=[6] if 6 in team_ids else team_ids[:1],
        format_func=lambda team_id: team_names[team_id],
        key="benchmark_teams",
    )

    if not selected_teams:
        st.info("Select at least one team.")
        return

    included = teams.iloc[0]["included_weeks"]

    st.caption(
        "Weeks included: "
        + ", ".join(str(w) for w in included)
        + f" | League benchmark: "
        + f"{int(league.iloc[0]['weeks_count'])} regular weeks"
    )

    if not excluded_weeks.empty and PERIODS[period] == 1:

        excluded = excluded_weeks[
            excluded_weeks["week"] == int(teams.iloc[0]["week"])
        ]

        if not excluded.empty:
            st.warning(
                "Selected week is excluded from the regular "
                "league benchmark. "
                + str(excluded.iloc[0]["reason"])
            )

    teams = (
        teams.set_index("team_id")
        .loc[selected_teams]
        .reset_index()
    )

    values, differences = calculate_benchmark(
        teams,
        league,
    )

    categories = list(BENCHMARK_COLUMNS)

    values = values.set_index("team_id")
    differences = differences.set_index("team_id")

    if display_mode == "Percentage Difference":

        display = differences.copy()

        formats = {
            category: "{:+.1f}%"
            for category in categories
        }

    else:

        display = values.copy()

        formats = {
            category: "{:.1f}"
            for category in categories
        }

        formats["FG%"] = "{:.2f}%"
        formats["FT%"] = "{:.2f}%"
        formats["A/T"] = "{:.2f}"

    styles = pd.DataFrame(
        "",
        index=display.index,
        columns=display.columns,
    )

    for team_id in differences.index:

        for category in categories:

            styles.loc[team_id, category] = benchmark_color(
                differences.loc[team_id, category]
            )

    styled = (
        display.style
        .apply(lambda _: styles, axis=None)
        .format(formats, na_rep="—")
    )

    st.dataframe(
        styled,
        width="stretch",
        hide_index=True,
        column_config={
            "team_name": st.column_config.TextColumn(
                "Team",
                pinned=True,
            ),
        },
    )

    st.caption(
        "🟢 Better than league average | "
        "🔴 Worse than league average | "
        "Lower turnovers are better."
    )



