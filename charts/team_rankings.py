import altair as alt
import pandas as pd
import streamlit as st

from database.weekly_stats import load_weekly_team_stats


# Ranking columns. Values are TOTALS across saved weeks, except shooting
# percentages and assist/turnover ratio, which are recomputed from totals.
RANKING_CATEGORIES = {
    "Points (PTS)": ("pts", False),
    "Rebounds (REB)": ("reb", False),
    "Assists (AST)": ("ast", False),
    "Three-pointers (3PM)": ("three_pm", False),
    "Steals (STL)": ("stl", False),
    "Blocks (BLK)": ("blk", False),
    "Double-doubles (DD)": ("dd", False),
    "Field Goal % (FG%)": ("fg_pct", False),
    "Free Throw % (FT%)": ("ft_pct", False),
    "Assist / Turnover (A/T)": ("ast_to", False),
    "Turnovers (TO)": ("turnovers", True),
    "Matchup category wins": ("matchup_score", False),
}



def render_team_rankings():
    """Rank all fantasy teams by cumulative category performance."""
    st.divider()
    st.subheader("🏆 League Rankings")

    try:
        data = load_weekly_team_stats()
    except Exception:
        import logging
        logging.exception("Failed to read Supabase rankings")
        st.error("Could not load league rankings. Check Streamlit Cloud logs.")
        return

    if data.empty:
        st.info("No saved weeks yet. Import and save a weekly JSON first.")
        return
    
    weeks = sorted(data["week"].unique())
    
    selected_week = st.selectbox(
        "Choose a week",
        ["All Weeks"] + [f"Week {int(w)}" for w in weeks],
    )
    
    if selected_week != "All Weeks":
        week_number = int(selected_week.split()[-1])
        data = data[data["week"] == week_number].copy()


    
    # The team ID is stable across name changes.
    numeric_cols = [
        "fgm", "fga", "ftm", "fta", "three_pm", "pts", "reb", "ast",
        "stl", "blk", "turnovers", "dd", "matchup_score",
    ]
    for col in numeric_cols:
        data[col] = pd.to_numeric(data[col], errors="coerce").fillna(0)

    totals = data.groupby("team_id", as_index=False)[numeric_cols].sum()
    names = (data.sort_values("week")
             .drop_duplicates("team_id", keep="last")[["team_id", "team_name"]])
    totals = totals.merge(names, on="team_id", how="left")

    # Don't sum/average percentages: use all attempts over all saved weeks.
    totals["fg_pct"] = totals["fgm"].div(totals["fga"].replace(0, float("nan"))) * 100
    totals["ft_pct"] = totals["ftm"].div(totals["fta"].replace(0, float("nan"))) * 100
    totals["ast_to"] = totals["ast"].div(totals["turnovers"].replace(0, float("nan")))

    weeks = sorted(data["week"].unique())
    st.caption(
        f"{len(weeks)} saved weeks (Week {weeks[0]}–{weeks[-1]}) · "
        f"{totals['team_id'].nunique()} fantasy teams. "
        "Totals across all saved weeks; percentages are attempt-weighted."
    )

    category = st.selectbox("Choose a category", list(RANKING_CATEGORIES))
    key, lower_is_better = RANKING_CATEGORIES[category]
    ranked = totals[["team_name", key]].rename(columns={key: "value"})
    ranked = ranked.dropna(subset=["value"]).sort_values(
        "value", ascending=lower_is_better, kind="stable"
    ).reset_index(drop=True)

    if ranked.empty:
        st.info("This category has no valid data yet.")
        return

    ordered_teams = ranked["team_name"].tolist()
    chart = (
        alt.Chart(ranked)
        .mark_bar(cornerRadiusEnd=4)
        .encode(
            x=alt.X("value:Q", title=category),
            y=alt.Y("team_name:N", sort=ordered_teams, title=None),
            tooltip=[
                alt.Tooltip("team_name:N", title="Team"),
                alt.Tooltip("value:Q", title=category, format=",.2f"),
            ],
        )
        .properties(height=max(340, 35 * len(ranked)))
    )
    st.altair_chart(chart, width="stretch")

    table = ranked.copy()
    table.insert(0, "Rank", range(1, len(table) + 1))
    table.columns = ["Rank", "Team", "Value"]
    if key in ("fg_pct", "ft_pct"):
        table["Value"] = table["Value"].map(lambda v: f"{v:.2f}%")
    elif key == "ast_to":
        table["Value"] = table["Value"].map(lambda v: f"{v:.2f}")
    else:
        table["Value"] = table["Value"].map(lambda v: f"{v:,.0f}")
    st.dataframe(table, width="stretch", hide_index=True)
    if lower_is_better:
        st.caption("For turnovers, fewer is better. Raw totals are not pace-adjusted.")



import pandas as pd


def calculate_team_rankings(data):
    """Calculate cumulative team statistics for the selected weeks."""

    numeric_cols = [
        "fgm", "fga", "ftm", "fta", "three_pm", "pts", "reb", "ast",
        "stl", "blk", "turnovers", "dd", "matchup_score",
    ]

    data = data.copy()

    for col in numeric_cols:
        data[col] = pd.to_numeric(data[col], errors="coerce").fillna(0)

    totals = data.groupby("team_id", as_index=False)[numeric_cols].sum()

    names = (
        data.sort_values("week")
        .drop_duplicates("team_id", keep="last")[["team_id", "team_name"]]
    )

    totals = totals.merge(names, on="team_id", how="left")

    # Percentages must be calculated from total makes and attempts.
    totals["fg_pct"] = (
        totals["fgm"] / totals["fga"].replace(0, float("nan")) * 100
    )
    totals["ft_pct"] = (
        totals["ftm"] / totals["fta"].replace(0, float("nan")) * 100
    )
    totals["ast_to"] = (
        totals["ast"] / totals["turnovers"].replace(0, float("nan"))
    )

    return totals


