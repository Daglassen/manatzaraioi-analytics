
import pandas as pd


def calculate_upset_index(data, threshold=10):

    data = data.copy()

    if data.empty:
        return pd.DataFrame()

    # Apply the selected significance threshold.
    significant = (
        (data["expected_gap_pct"] >= threshold)
        | data["zero_baseline_gap"]
    )

    data["lucky_win"] = (
        (data["upset_win"] == 1) & significant
    ).astype(int)

    data["unlucky_loss"] = (
        (data["upset_loss"] == 1) & significant
    ).astype(int)

    # Aggregate results by team.
    totals = data.groupby("team_id", as_index=False).agg(
        upset_wins=("upset_win", "sum"),
        upset_losses=("upset_loss", "sum"),
        lucky_wins=("lucky_win", "sum"),
        unlucky_losses=("unlucky_loss", "sum"),
    )

    # Get the latest available team name.
    names = (
        data.sort_values("week")
        .drop_duplicates("team_id", keep="last")
        [["team_id", "team_name"]]
    )

    totals = totals.merge(names, on="team_id", how="left")

    # Net indices.
    totals["upset_index"] = (
        totals["upset_wins"] - totals["upset_losses"]
    )

    totals["luck_index"] = (
        totals["lucky_wins"] - totals["unlucky_losses"]
    )
    

    return totals.sort_values(
        "luck_index", ascending=False
    ).reset_index(drop=True)




def calculate_category_luck(data, team_id, threshold=10):

    data = data[data["team_id"] == team_id].copy()

    if data.empty:
        return pd.DataFrame()

    significant = (
        (data["expected_gap_pct"] >= threshold)
        | data["zero_baseline_gap"]
    )

    data["lucky_win"] = (
        (data["upset_win"] == 1) & significant
    ).astype(int)

    data["unlucky_loss"] = (
        (data["upset_loss"] == 1) & significant
    ).astype(int)

    totals = data.groupby("category", as_index=False).agg(
        lucky_wins=("lucky_win", "sum"),
        unlucky_losses=("unlucky_loss", "sum"),
    )

    totals["luck_index"] = (
        totals["lucky_wins"] - totals["unlucky_losses"]
    )

    return totals

