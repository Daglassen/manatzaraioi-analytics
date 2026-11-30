
import pandas as pd
import streamlit as st
from supabase import create_client


def load_category_rankings(period_weeks=0, week=None):

    url = st.secrets.get("SUPABASE_URL")
    key = st.secrets.get("SUPABASE_SECRET_KEY")

    if not url or not key:
        raise RuntimeError("Supabase credentials not configured")

    client = create_client(url, key)

    # Find the latest available week.
    if week is None:
        response = (
            client.table("weekly_team_stats")
            .select("week")
            .eq("league_id", 48560)
            .order("week", desc=True)
            .limit(1)
            .execute()
        )

        if not response.data:
            return pd.DataFrame()

        week = response.data[0]["week"]

    # Load rankings for the selected period.
    response = (
        client.table("vw_team_category_rankings")
        .select("*")
        .eq("league_id", 48560)
        .eq("week", week)
        .eq("period_weeks", period_weeks)
        .execute()
    )

    return pd.DataFrame(response.data or [])


