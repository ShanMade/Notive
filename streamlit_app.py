"""Compatibility entry point for Streamlit Community Cloud."""

from runpy import run_path


run_path("app.py", run_name="__main__")
