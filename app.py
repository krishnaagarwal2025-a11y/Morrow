import streamlit as st

from src.ui.branding import LOGO_PATH


st.set_page_config(page_title="Morrow", page_icon=str(LOGO_PATH))

navigation = st.navigation(
    [
        st.Page("src/ui/home.py", title="Morrow", default=True),
        st.Page("src/ui/workspace.py", title="Workspace", url_path="workspace"),
    ],
    position="hidden",
)
navigation.run()
