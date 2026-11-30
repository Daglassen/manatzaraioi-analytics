
import pandas as pd
import math

from analytics.team_rankings import calculate_team_rankings


CATEGORIES = {
    "PTS": "pts",
    "REB": "reb",
    "AST": "ast",
    "3PM": "three_pm",
    "STL": "stl",
    "BLK": "blk",
    "DD": "dd",
    "FG%": "fg_pct",
    "FT%": "ft_pct",
    "A/T": "ast_to",
    "TO": "turnovers",
}

RATIO_COLUMNS = {"fg_pct", "ft_pct", "ast_to"}


def calculate_upset_index(data, threshold=0.10):

    results = []
    weeks = sorted(data["week"].unique())

    # Compare each week against previous weeks only.
    for week in weeks:

        history = data[data["week"] < week]
        current = data[data["week"] == week]

        if history.empty:
            continue

        expected = calculate_team_rankings(history)

        # Convert cumulative totals to weekly averages.
        games = history.groupby("team_id").size()
        expected = expected.set_index("team_id")

        for col in CATEGORIES.values():
            if col not in RATIO_COLUMNS:
                expected[col] = expected[col] / games

        actual = calculate_team_rankings(current)
        actual = actual.set_index("team_id")

        for _, team in current.iterrows():

            team_id = team["team_id"]
            opponent_id = team["opponent_id"]

            if team_id not in expected.index:
                continue

            if opponent_id not in expected.index:
                continue

            if opponent_id not in actual.index:
                continue

            for category, col in CATEGORIES.items():

                exp_team = expected.loc[team_id, col]
                exp_opp = expected.loc[opponent_id, col]

                act_team = actual.loc[team_id, col]
                act_opp = actual.loc[opponent_id, col]

                if any(pd.isna(v) for v in [
                    exp_team, exp_opp, act_team, act_opp
                ]):
                    continue

                # Skip ties.
                if exp_team == exp_opp or act_team == act_opp:
                    continue

                # Turnovers: lower is better.
                if col == "turnovers":
                    expected_win = exp_team < exp_opp
                    actual_win = act_team < act_opp
                else:
                    expected_win = exp_team > exp_opp
                    actual_win = act_team > act_opp

                # Relative historical difference.
                lower = min(exp_team, exp_opp)

                if lower == 0:
                    gap = math.inf
                else:
                    gap = abs(exp_team - exp_opp) / lower

                significant = gap >= threshold

                upset_win = not expected_win and actual_win
                upset_loss = expected_win and not actual_win

                results.append({
                    "week": week,
                    "team_id": team_id,
                    "team_name": team["team_name"],
                    "opponent_id": opponent_id,
                    "category": category,
                    "expected_team": exp_team,
                    "expected_opponent": exp_opp,
                    "actual_team": act_team,
                    "actual_opponent": act_opp,
                    "expected_gap_pct": gap * 100,
                    "expected_win": expected_win,
                    "actual_win": actual_win,
                    "upset_win": int(upset_win),
                    "upset_loss": int(upset_loss),
                    "lucky_win": int(upset_win and significant),
                    "unlucky_loss": int(upset_loss and significant),
                })

    return pd.DataFrame(results)

