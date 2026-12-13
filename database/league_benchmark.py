
import pandas as pd
import streamlit as st
from supabase import create_client


def load_league_benchmark():

    client = create_client(
        st.secrets["SUPABASE_URL"],
        st.secrets["SUPABASE_SECRET_KEY"],
    )

    response = (
        client.table("vw_league_category_averages")
        .select("*")
        .eq("league_id", 48560)
        .execute()
    )

    return pd.DataFrame(response.data or [])


def load_team_benchmarks(period_weeks=0, week=None):

    client = create_client(
        st.secrets["SUPABASE_URL"],
        st.secrets["SUPABASE_SECRET_KEY"],
    )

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

    response = (
        client.table("vw_team_category_averages")
        .select("*")
        .eq("league_id", 48560)
        .eq("week", week)
        .eq("period_weeks", period_weeks)
        .execute()
    )

    return pd.DataFrame(response.data or [])


def load_benchmark_excluded_weeks():

    client = create_client(
        st.secrets["SUPABASE_URL"],
        st.secrets["SUPABASE_SECRET_KEY"],
    )

    response = (
        client.table("benchmark_excluded_weeks")
        .select("week,reason")
        .eq("league_id", 48560)
        .order("week")
        .execute()
    )

    return pd.DataFrame(response.data or [])



