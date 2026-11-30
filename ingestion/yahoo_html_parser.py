
"""Parse a manually saved Yahoo Fantasy Basketball matchup HTML file."""

import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup


STAT_COLUMNS = [
    "fgm_a", "fg_pct", "ftm_a", "ft_pct",
    "three_pm", "pts", "reb", "ast",
    "stl", "blk", "to", "ast_to", "dd",
]

INTEGER_COLUMNS = {"three_pm", "pts", "reb", "ast", "stl", "blk", "to", "dd"}
DECIMAL_COLUMNS = {"fg_pct", "ft_pct", "ast_to"}


def parse_matchup_html(html: str) -> list[dict]:
    """Return two structured team records from one Yahoo matchup."""

    soup = BeautifulSoup(html, "html.parser")

    canonical = soup.select_one('link[rel="canonical"]')
    if canonical is None:
        raise ValueError("Missing canonical URL")

    url = urlparse(canonical.get("href", ""))
    params = parse_qs(url.query)

    league_match = re.search(r"/nba/(\d+)/matchup", url.path)
    if not league_match or "week" not in params:
        raise ValueError("Invalid Yahoo matchup URL")

    league_id = int(league_match.group(1))
    week = int(params["week"][0])

    table = soup.select_one("#matchup-wall-header table")
    if table is None:
        raise ValueError("Matchup statistics table not found")

    headers = table.select("thead th")
    expected_columns = len(STAT_COLUMNS) + 2

    if len(headers) != expected_columns:
        raise ValueError("Unexpected matchup table structure")

    rows = table.select("tbody > tr")
    if len(rows) != 2:
        raise ValueError(f"Expected 2 teams, found {len(rows)}")

    results = []

    for row in rows:
        cells = row.find_all("td", recursive=False)

        if len(cells) != expected_columns:
            raise ValueError("Unexpected number of statistic cells")

        team_link = next(
            (
                link
                for link in cells[0].select(
                    f'a[href*="/nba/{league_id}/"]'
                )
                if link.get_text(" ", strip=True)
            ),
            None,
        )

        if team_link is None:
            raise ValueError("Team name link not found")

        team_name = team_link.get_text(" ", strip=True)
        team_url = urlparse(team_link.get("href", ""))

        team_match = re.fullmatch(
            rf"/nba/{league_id}/(\d+)/?",
            team_url.path,
        )
        if not team_match or not team_name:
            raise ValueError("Invalid team information")

        record = {
            "league_id": league_id,
            "week": week,
            "team_id": int(team_match.group(1)),
            "team_name": team_name,
        }

        for column, cell in zip(STAT_COLUMNS, cells[1:-1]):
            value = cell.get_text(" ", strip=True)

            if column in {"fgm_a", "ftm_a"}:
                parts = value.split("/")
                if len(parts) != 2:
                    raise ValueError(f"Invalid {column}: {value}")

                prefix = "fg" if column == "fgm_a" else "ft"
                record[f"{prefix}m"] = int(parts[0])
                record[f"{prefix}a"] = int(parts[1])

            elif column in INTEGER_COLUMNS:
                record[column] = int(value)

            elif column in DECIMAL_COLUMNS:
                record[column] = float(value.rstrip("*").strip())

        record["matchup_score"] = int(
            cells[-1].get_text(" ", strip=True)
        )

        results.append(record)

    if results[0]["team_id"] == results[1]["team_id"]:
        raise ValueError("Duplicate team IDs")

    results[0]["opponent_id"] = results[1]["team_id"]
    results[1]["opponent_id"] = results[0]["team_id"]

    return results


def parse_matchup_file(file_path: str | Path) -> list[dict]:
    """Parse a saved HTML file without making network requests."""

    html = Path(file_path).read_text(encoding="utf-8")
    return parse_matchup_html(html)
