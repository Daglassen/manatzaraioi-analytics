import pandas as pd
import streamlit as st
from supabase import create_client


def load_weekly_team_stats():
    """Fetch only our league's saved statistics from protected Supabase."""
    url = st.secrets.get("SUPABASE_URL")
    key = st.secrets.get("SUPABASE_SECRET_KEY")
    if not url or not key:
        raise RuntimeError("Supabase credentials not configured")
    client = create_client(url, key)

    columns = (
        "league_id,week,team_id,team_name,opponent_id,"
        "fgm,fga,ftm,fta,three_pm,pts,reb,ast,stl,blk,"
        "turnovers,dd,matchup_score"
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

