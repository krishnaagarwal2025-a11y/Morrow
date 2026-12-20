from base64 import b64encode
from pathlib import Path

import streamlit as st


LOGO_PATH = Path(__file__).with_name("morrow-logo.png")
EDITORIAL_CSS = Path(__file__).with_name("editorial.css")


def load_editorial_styles():
    logo = b64encode(LOGO_PATH.read_bytes()).decode("ascii")
    css = EDITORIAL_CSS.read_text(encoding="utf-8")
    st.html(f'<style>{css}\n:root {{ --morrow-logo: url("data:image/png;base64,{logo}"); }}</style>')
