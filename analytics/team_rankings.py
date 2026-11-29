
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
