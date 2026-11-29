import json
import time

import altair as alt
import pandas as pd
import streamlit as st

from ingestion.yahoo_html_parser import parse_matchup_html
from charts.team_rankings import render_team_rankings

from supabase import create_client
from yahoo_oauth import (
    CALLBACK_KEYS, SafeError, Settings, TransactionStore, authorization_url,
    Discovery, disconnect, exchange_code, fetch_user_guid, owner_setup_active,
    password_matches, test_authorized_user,
)


st.set_page_config(
    page_title="Manatzaraioi Analytics",
    page_icon="🏀",
    layout="wide",
)


@st.cache_resource(show_spinner=False)
def transaction_store():
    # The only shared resource is the bounded, locked code rendezvous.
    # Never cache tokens.
    return TransactionStore()


def handle_callback(store):
    if not any(key in st.query_params for key in CALLBACK_KEYS):
        return

    params = {
        key: st.query_params.get_all(key)
        for key in CALLBACK_KEYS
        if key in st.query_params
    }

    # Never echo callback values or error descriptions.
    st.query_params.clear()

    try:
        store.receive(params)
    except SafeError as error:
        st.error(str(error))
    else:
        st.success(
            "Yahoo response received. Close this tab and "
            "return to the original app tab."
        )

    st.stop()


# Only these fields are sent to the database. The importer calls the
# turnover field "to", whereas the SQL table calls it "turnovers".
DB_FIELDS = (
    "league_id", "week", "team_id", "team_name", "opponent_id",
    "fgm", "fga", "fg_pct", "ftm", "fta", "ft_pct", "three_pm",
    "pts", "reb", "ast", "stl", "blk", "ast_to", "dd",
    "matchup_score",
)


def save_week_to_supabase(records):
    """Upsert one complete weekly export using server-side credentials."""
    url = st.secrets.get("SUPABASE_URL")
    secret_key = st.secrets.get("SUPABASE_SECRET_KEY")
    if not url or not secret_key:
        raise RuntimeError("Supabase connection is not configured in Cloud Secrets.")

    rows = []
    for record in records:
        row = {field: record[field] for field in DB_FIELDS}
        row["turnovers"] = record["to"]
        rows.append(row)

    if len(rows) != 12:
        raise ValueError("Only complete 12-team weekly exports can be saved.")

    client = create_client(url, secret_key)
    result = (
        client.table("weekly_team_stats")
        .upsert(rows, on_conflict="league_id,week,team_id")
        .execute()
    )
    if result.data is None or len(result.data) != 12:
        raise RuntimeError("The database did not confirm all 12 records.")


def render_matchup_import():
    """Preview manually exported Yahoo matchup data."""

    st.divider()
    st.subheader("🏀 Import Matchup Results")

    uploaded_file = st.file_uploader(
        "Upload a matchup HTML or weekly JSON export",
        type=["html", "htm", "json"],
    )

    if uploaded_file is None:
        return

    if uploaded_file.size > 10 * 1024 * 1024:
        st.error("File exceeds the 10 MB limit.")
        return

    try:
        content = uploaded_file.getvalue().decode("utf-8-sig")

        if uploaded_file.name.lower().endswith(".json"):
            payload = json.loads(content)

            if (
                not isinstance(payload, dict)
                or payload.get("format")
                != "manatzaraioi-matchups-v1"
            ):
                raise ValueError("Invalid weekly export format")

            matchups = payload.get("matchups")

            if not isinstance(matchups, list) or len(matchups) != 6:
                raise ValueError("Expected exactly 6 matchups")

            records = []

            for matchup in matchups:
                if not isinstance(matchup, dict):
                    raise ValueError("Invalid matchup entry")

                html = matchup.get("html")

                if not isinstance(html, str):
                    raise ValueError("Invalid matchup HTML")

                parsed = parse_matchup_html(html)

                if len(parsed) != 2:
                    raise ValueError("Each matchup must have 2 teams")

                records.extend(parsed)

            weeks = {r["week"] for r in records}
            leagues = {r["league_id"] for r in records}
            teams = {r["team_id"] for r in records}

            if (
                len(weeks) != 1
                or len(leagues) != 1
                or len(teams) != 12
                or len(records) != 12
            ):
                raise ValueError(
                    "Expected one league, one week, "
                    "and 12 distinct teams"
                )

            if next(iter(leagues)) != 48560:
                raise ValueError("Unexpected league ID")

            for record in records:
                opponent = record["opponent_id"]

                matches = [
                    other
                    for other in records
                    if other["team_id"] == opponent
                    and other["opponent_id"] == record["team_id"]
                ]

                if len(matches) != 1:
                    raise ValueError(
                        "Invalid matchup opponent mapping"
                    )

            st.success(
                f"Week {records[0]['week']}: "
                "6 matchups, 12 teams imported!"
            )

        else:
            records = parse_matchup_html(content)

            st.success(
                f"Successfully parsed Week {records[0]['week']}!"
            )

        df = pd.DataFrame(records)

        st.dataframe(
            df,
            use_container_width=True,
            hide_index=True,
        )

        # A standalone HTML file holds only one matchup (two teams).
        # Save is enabled exclusively for the validated, full-week JSON.
        if uploaded_file.name.lower().endswith(".json"):
            if st.button(
                f"💾 Save Week {records[0]['week']} to Database",
                type="primary",
            ):
                try:
                    save_week_to_supabase(records)
                except (ValueError, KeyError) as error:
                    st.error(f"Cannot save this export: {error}")
                except Exception:
                    # Keep database errors out of the browser; log for operator debugging.
                    import logging
                    logging.exception("Supabase weekly save failed")
                    st.error("Database save failed. Check the Streamlit Cloud logs.")
                else:
                    st.success(
                        f"Week {records[0]['week']} saved: 12 teams! "
                        "Uploading it again will update existing rows."
                    )
            st.caption(
                "Preview until you click Save. A saved week can be updated "
                "by uploading and saving it again."
            )
        else:
            st.caption(
                "HTML preview only. Export the entire week as JSON to save it."
            )

    except (ValueError, UnicodeError, TypeError, KeyError) as error:
        st.error(f"Could not parse import: {error}")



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


def load_weekly_team_stats():
    """Fetch only our league's saved statistics from protected Supabase."""
    url = st.secrets.get("SUPABASE_URL")
    key = st.secrets.get("SUPABASE_SECRET_KEY")
    if not url or not key:
        raise RuntimeError("Supabase credentials not configured")
    client = create_client(url, key)
    columns = (
        "league_id,week,team_id,team_name,fgm,fga,ftm,fta,"
        "three_pm,pts,reb,ast,stl,blk,turnovers,dd,matchup_score"
    )
    response = (
        client.table("weekly_team_stats")
        .select(columns)
        .eq("league_id", 48560)
        .order("week")
        .range(0, 999)
        .execute()
    )
    return pd.DataFrame(response.data or [])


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


def main():
    store = transaction_store()

    # Callback tabs cannot claim codes or view private data.
    handle_callback(store)

    st.title("🏀 Manatzaraioi Analytics")

    try:
        settings = Settings.from_secrets(st.secrets)
    except (SafeError, FileNotFoundError):
        st.error(
            "Secure access is not configured. "
            "Set the required secrets listed in the README."
        )
        st.stop()

    # Operator authentication
    if not st.session_state.get("operator_authenticated"):
        with st.form("operator_login"):
            st.text_input(
                "Operator access password",
                type="password",
                key="operator_password",
            )
            submitted = st.form_submit_button("Unlock")

        if submitted:
            candidate = st.session_state.pop(
                "operator_password", ""
            )

            if password_matches(candidate, settings.app_password):
                st.session_state.operator_authenticated = True
                st.rerun()

            st.error("Access denied.")

        st.stop()

    if st.button("Disconnect"):
        disconnect(st.session_state, store)
        st.rerun()

    # HTML / JSON import is available after operator authentication,
    # even while Yahoo Fantasy API access is pending.
    render_matchup_import()
    render_team_rankings()

    # Existing Yahoo owner setup
    if not owner_setup_active(st.session_state, settings):
        st.session_state.pop("yahoo_discovery", None)
        st.session_state.pop("yahoo_setup_until", None)

        if st.session_state.get("yahoo_pending_mode") == "discover":
            old = st.session_state.pop("yahoo_pending", None)

            if old is not None:
                store.cancel(old)

            st.session_state.pop("yahoo_pending_mode", None)

    discovering = settings.allowed_guid is None

    if discovering:
        # Discovery never grants normal data access.
        st.session_state.pop("yahoo_tokens", None)
        st.session_state.pop("yahoo_verified", None)

        if not settings.discovery_enabled:
            st.info(
                "Account setup is incomplete. "
                "The owner must enable GUID discovery in Cloud Secrets."
            )
            st.stop()

        if not owner_setup_active(st.session_state, settings):
            st.info(
                "Owner setup discovers an account identifier. "
                "It does not authorize that account."
            )

            with st.form("owner_setup"):
                st.text_input(
                    "Owner setup password",
                    type="password",
                    key="owner_setup_password",
                )
                submitted = st.form_submit_button(
                    "Unlock owner setup"
                )

            if submitted:
                candidate = st.session_state.pop(
                    "owner_setup_password", ""
                )

                if password_matches(
                    candidate, settings.owner_setup_password
                ):
                    st.session_state.yahoo_setup_until = (
                        time.monotonic() + 300
                    )
                    st.rerun()

                st.error("Access denied.")

            st.stop()

        result = st.session_state.get("yahoo_discovery")

        if result is not None:
            if time.monotonic() >= result.expires_at:
                st.session_state.pop("yahoo_discovery", None)
            else:
                st.warning(
                    "Account is not authorized yet. Verify that "
                    "you signed in to the intended Yahoo account."
                )
                st.code(result.guid, language=None)
                st.info(
                    "Copy this GUID into YAHOO_ALLOWED_USER_GUID "
                    "in Cloud Secrets, disable discovery, "
                    "then reconnect. No tokens have been retained."
                )
                st.stop()

    # Existing Yahoo token handling
    tokens = st.session_state.get("yahoo_tokens")

    if tokens is not None and tokens.expired():
        st.session_state.pop("yahoo_tokens", None)
        st.session_state.pop("yahoo_verified", None)
        tokens = None
        st.info("Yahoo connection expired. Connect again.")

    if tokens is None:
        if st.button(
            "Discover Yahoo GUID"
            if discovering
            else "Connect to Yahoo"
        ):
            old = st.session_state.pop("yahoo_pending", None)

            if old is not None:
                store.cancel(old)

            try:
                st.session_state.yahoo_pending = store.begin()
                st.session_state.yahoo_pending_mode = (
                    "discover" if discovering else "connect"
                )
            except SafeError as error:
                st.error(str(error))

        pending = st.session_state.get("yahoo_pending")

        if pending is not None:
            st.info(
                "Keep this tab open. Authorize Yahoo in the new tab, "
                "then return here within five minutes."
            )

            st.link_button(
                "Authorize with Yahoo in a new tab",
                authorization_url(settings, pending),
            )

            if st.button("Complete connection"):
                try:
                    code = store.claim(pending)

                    if code is None:
                        st.info(
                            "Waiting for Yahoo. Finish authorization "
                            "in the other tab first."
                        )
                    else:
                        st.session_state.pop("yahoo_pending", None)

                        mode = st.session_state.pop(
                            "yahoo_pending_mode", None
                        )

                        if mode != (
                            "discover" if discovering else "connect"
                        ):
                            raise SafeError(
                                "Connection mode changed. "
                                "Start a new connection."
                            )

                        tokens = exchange_code(settings, code)

                        if discovering:
                            guid = fetch_user_guid(tokens)
                            del tokens

                            if not owner_setup_active(
                                st.session_state, settings
                            ):
                                raise SafeError(
                                    "Owner setup expired. Unlock "
                                    "setup and start again."
                                )

                            st.session_state.yahoo_discovery = Discovery(
                                guid,
                                st.session_state.yahoo_setup_until,
                            )

                            st.rerun()

                        # Verify the authorized Yahoo account.
                        test_authorized_user(
                            tokens, settings.allowed_guid
                        )

                        st.session_state.yahoo_tokens = tokens
                        st.session_state.yahoo_verified = True
                        st.rerun()

                except SafeError as error:
                    store.cancel(pending)
                    st.session_state.pop("yahoo_pending", None)
                    st.session_state.pop("yahoo_pending_mode", None)
                    st.error(str(error))

        st.stop()

    if st.button("Run read-only API test"):
        try:
            test_authorized_user(tokens, settings.allowed_guid)
        except SafeError as error:
            st.session_state.pop("yahoo_tokens", None)
            st.session_state.pop("yahoo_verified", None)
            st.error(str(error))
            st.stop()

    st.success(
        "Authorized Yahoo account connected. "
        "Read-only Fantasy API test passed (HTTP 200)."
    )

    st.caption(
        "No league data is displayed or stored. "
        "Connection ends on session loss, expiry, or Disconnect."
    )


if __name__ == "__main__":
    main()
