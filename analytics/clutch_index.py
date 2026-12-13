
import pandas as pd


def aggregate_clutch(data, group_column):

    totals = data.groupby(
        group_column,
        as_index=False,
    ).agg(
        close_wins=("close_win", "sum"),
        close_losses=("close_loss", "sum"),
    )

    totals["close_matchups"] = (
        totals["close_wins"] + totals["close_losses"]
    )

    totals["clutch_index"] = (
        totals["close_wins"] - totals["close_losses"]
    )

    totals["clutch_win_rate"] = (
        totals["close_wins"]
        / totals["close_matchups"].replace(0, float("nan"))
        * 100
    )

    return totals


def calculate_clutch_index(data):

    if data.empty:
        return pd.DataFrame()

    totals = aggregate_clutch(data, "team_id")

    names = (
        data.sort_values("week")
        .drop_duplicates("team_id", keep="last")
        [["team_id", "team_name"]]
    )

    totals = totals.merge(
        names,
        on="team_id",
        how="left",
    )

    return totals.sort_values(
        "clutch_index",
        ascending=False,
    ).reset_index(drop=True)


def calculate_category_clutch(data, team_id):

    data = data[data["team_id"] == team_id].copy()

    if data.empty:
        return pd.DataFrame()

    return aggregate_clutch(data, "category")




