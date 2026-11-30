
import pandas as pd


CATEGORY_ORDER = [
    "PTS",
    "REB",
    "AST",
    "3PM",
    "STL",
    "BLK",
    "DD",
    "FG%",
    "FT%",
    "A/T",
    "TO",
]


def calculate_overall_rankings(data):

    if data.empty:
        return pd.DataFrame()

    totals = (
        data.groupby(
            ["team_id", "team_name"],
            as_index=False
        )
        .agg(
            average_rank=("category_rank", "mean"),
            total_score=("radar_score", "sum"),
        )
    )

    totals["overall_rank"] = (
        totals["average_rank"]
        .rank(method="min", ascending=True)
        .astype(int)
    )

    return totals.sort_values(
        "overall_rank"
    ).reset_index(drop=True)


def sort_teams(data, sort_by="Overall Strength", category=None):

    teams = calculate_overall_rankings(data)

    if teams.empty:
        return []

    if sort_by == "Team Name":
        teams = teams.sort_values("team_name")

    elif sort_by == "Selected Category" and category:
        teams = (
            data[data["category"] == category]
            .sort_values("category_rank")
        )

    return teams["team_id"].tolist()

