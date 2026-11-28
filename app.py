
import streamlit as st

st.set_page_config(
    page_title="Lost Angeloi Analytics",
    page_icon="🏀",
    layout="wide",
)

st.title("🏀 Lost Angeloi Analytics")
st.subheader("Manatzaraioi Fantasy League | 2026–27")

st.success("Our fantasy analytics headquarters is online!")

st.divider()

col1, col2, col3 = st.columns(3)

col1.metric("League Teams", 12)
col2.metric("Categories", 11)
col3.metric("Our Team", "Lost Angeloi")

st.info("Weekly rankings and all-play analytics are coming soon.")

st.caption("Μπορεί να είμαστε Lost, αλλά δεν είμαστε χαμένοι! 🏆")
