
import pandas as pd


BENCHMARK_COLUMNS = {
    "PTS": "avg_pts",
    "REB": "avg_reb",
    "AST": "avg_ast",
    "3PM": "avg_three_pm",
    "STL": "avg_stl",
    "BLK": "avg_blk",
    "DD": "avg_dd",
    "FG%": "avg_fg_pct",
    "FT%": "avg_ft_pct",
    "A/T": "avg_ast_to",
    "TO": "avg_turnovers",
}


def calculate_benchmark(teams, league):

    if teams.empty or league.empty:
        return pd.DataFrame(), pd.DataFrame()

    values = teams[
        ["team_id", "team_name"]
    ].copy()

    differences = values.copy()

    for category, column in BENCHMARK_COLUMNS.items():

        team_values = pd.to_numeric(
            teams[column], errors="coerce"
        )

        league_value = float(league.iloc[0][column])

        # Calculate percentage difference.
        if league_value != 0:
            difference = (
                (team_values - league_value)
                / league_value * 100
            )
        else:
            difference = pd.Series(
                float("nan"), index=teams.index
            )

        # Lower turnovers are better.
        if category == "TO":
            difference = -difference

        differences[category] = difference

        # Convert shooting percentages for display.
        if category in ("FG%", "FT%"):
            team_values = team_values * 100
            league_value = league_value * 100

        values[category] = team_values

    # Add league average reference row.
    league_row = {
        "team_id": 0,
        "team_name": "League AVG",
    }

    for category, column in BENCHMARK_COLUMNS.items():

        value = float(league.iloc[0][column])

        if category in ("FG%", "FT%"):
            value *= 100

        league_row[category] = value

    values = pd.concat(
        [pd.DataFrame([league_row]), values],
        ignore_index=True,
    )

    return values, differences




