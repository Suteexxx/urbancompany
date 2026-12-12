"""One place to read API keys: environment variable first, then st.secrets."""
import os


def get_secret(name: str):
    v = os.environ.get(name)
    if v:
        return v
    try:
        import streamlit as st
        return st.secrets.get(name)
    except Exception:
        return None
