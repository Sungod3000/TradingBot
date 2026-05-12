"""Streamlit entrypoint.

Run via `streamlit run app.py` or via the `start.bat` launcher.
"""

from __future__ import annotations

import streamlit as st

import ui


def main() -> None:
    st.set_page_config(
        page_title="Trading Research Workbench",
        page_icon="📈",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    ui.render()


if __name__ == "__main__":
    main()
