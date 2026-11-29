import json
import time

import pandas as pd
import streamlit as st

from ingestion.yahoo_html_parser import parse_matchup_html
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
