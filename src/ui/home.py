from pathlib import Path

import streamlit as st

from src.ui.branding import load_editorial_styles


load_editorial_styles()
st.html(Path(__file__).with_name("home.html"))
