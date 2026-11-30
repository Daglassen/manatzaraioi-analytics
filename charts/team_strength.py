
import plotly.graph_objects as go
import streamlit as st

from database.category_rankings import load_category_rankings
from database.weekly_stats import load_weekly_team_stats

from analytics.category_rankings import (
    CATEGORY_ORDER,
    calculate_overall_rankings,
    sort_teams,
)


PERIODS = {
    "All Weeks": 0,
    "Last 3 Weeks": 3,
    "Last 5 Weeks": 5,
    "Last 10 Weeks": 10,
    "Last 20 Weeks": 20,
    "Single Week": 1,
}


def render_team_strength():

    st.divider()
    st.subheader("🎯 Team Strength Profiles")

    col1, col2 = st.columns(2)

    with col1:
        period = st.selectbox(
            "Performance period",
            list(PERIODS),
            key="strength_period",
        )

    with col2:
        sort_by = st.selectbox(
            "Sort teams by",
            [
                "Overall Strength",
                "Team Name",
                "Selected Category",
            ],
            key="strength_sort",
        )

    week = None
    category = None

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
                key="strength_week",
            )

            week = int(week)

        data = load_category_rankings(
            period_weeks=PERIODS[period],
            week=week,
        )

    except Exception:
        st.error("Could not load team rankings.")
        return

    if data.empty:
        st.info("No ranking data available.")
        return

    if sort_by == "Selected Category":
        category = st.selectbox(
            "Select category",
            CATEGORY_ORDER,
            key="strength_category",
        )

    overall = calculate_overall_rankings(data)

    team_ids = sort_teams(
        data,
        sort_by=sort_by,
        category=category,
    )

    team_names = (
        overall.set_index("team_id")["team_name"]
        .to_dict()
    )

    selected_teams = st.multiselect(
        "Select teams",
        options=team_ids,
        default=team_ids,
        format_func=lambda team_id: team_names[team_id],
        key="strength_teams",
    )

    team_ids = [
        team_id for team_id in team_ids
        if team_id in selected_teams
    ]

    st.caption(
        f"Performance through Week {int(data['week'].max())} "
        f"• {int(data['weeks_count'].max())} weeks included "
        "• Rankings are relative to the entire league."
    )

    if not team_ids:
        st.info("Select at least one team.")
        return

    columns = st.columns(3)

    for i, team_id in enumerate(team_ids):

        team = (
            data[data["team_id"] == team_id]
            .set_index("category")
            .reindex(CATEGORY_ORDER)
            .reset_index()
        )

        team_overall = overall[
            overall["team_id"] == team_id
        ].iloc[0]

        name = team_overall["team_name"]
        rank = int(team_overall["overall_rank"])
        avg_rank = team_overall["average_rank"]

        categories = team["category"].tolist()
        scores = team["radar_score"].tolist()
        ranks = team["category_rank"].tolist()
        values = team["category_value"].tolist()

        hover_values = []

        for cat, value in zip(categories, values):

            if value is None or value != value:
                hover_values.append("N/A")
            elif cat in ("FG%", "FT%"):
                hover_values.append(f"{value * 100:.2f}%")
            elif cat == "A/T":
                hover_values.append(f"{value:.2f}")
            else:
                hover_values.append(f"{value:,.0f}")

        # Close the polygon.
        categories += categories[:1]
        scores += scores[:1]
        ranks += ranks[:1]
        hover_values += hover_values[:1]

        color = "#3498DB"

        if team_id == 6:
            color = "#2ECC71"

        fig = go.Figure()

        fig.add_trace(
            go.Scatterpolar(
                r=scores,
                theta=categories,
                mode="lines+markers",
                fill="toself",
                line=dict(color=color, width=2),
                marker=dict(size=5),
                customdata=list(zip(ranks, hover_values)),
                hovertemplate=(
                    "%{theta}<br>"
                    "Rank: %{customdata[0]}<br>"
                    "Value: %{customdata[1]}"
                    "<extra></extra>"
                ),
            )
        )

        fig.update_layout(
            polar=dict(
                gridshape="linear",
                radialaxis=dict(
                    visible=True,
                    range=[0, 12],
                    tickvals=[3, 6, 9, 12],
                    showticklabels=False,
                ),
                angularaxis=dict(
                    direction="clockwise",
                    rotation=90,
                ),
            ),
            showlegend=False,
            height=310,
            margin=dict(
                l=40,
                r=40,
                t=25,
                b=25,
            ),
        )

        with columns[i % 3]:

            with st.container(border=True):

                st.markdown(f"**#{rank} · {name}**")

                st.caption(
                    f"Average category rank: {avg_rank:.2f}"
                )

                st.plotly_chart(
                    fig,
                    width="stretch",
                    key=f"team_strength_{team_id}",
                    config={"displayModeBar": False},
                )



