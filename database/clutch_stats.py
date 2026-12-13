
import pandas as pd
import streamlit as st
from supabase import create_client


def load_clutch_stats():

    client = create_client(
        st.secrets["SUPABASE_URL"],
        st.secrets["SUPABASE_SECRET_KEY"],
    )

    rows = []
    page_size = 1000
    offset = 0

    while True:

        response = (
            client.table("vw_team_category_clutch")
            .select("*")
            .eq("league_id", 48560)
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



