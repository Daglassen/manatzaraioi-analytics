
import pandas as pd
import streamlit as st
from supabase import create_client


def load_upset_stats(baseline_weeks=0):
    """Load category comparisons for the selected historical baseline."""

    url = st.secrets.get("SUPABASE_URL")
    key = st.secrets.get("SUPABASE_SECRET_KEY")

    if not url or not key:
        raise RuntimeError("Supabase credentials not configured")

    client = create_client(url, key)

    rows = []
    page_size = 1000
    offset = 0

    while True:
        response = (
            client.table("vw_team_category_upsets")
            .select("*")
            .eq("league_id", 48560)
            .eq("baseline_weeks", baseline_weeks)
            .order("week")
            .order("team_id")
            .order("category")
            .range(offset, offset + page_size - 1)
            .execute()
        )

        batch = response.data or []
        rows.extend(batch)

        if len(batch) < page_size:
            break

        offset += page_size

    return pd.DataFrame(rows)


