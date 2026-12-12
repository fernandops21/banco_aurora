"""Página /painel do app: painel interno com senha (PAINEL_SENHA nos Secrets)."""
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

st.set_page_config(page_title="Painel · Banco Aurora (interno)", page_icon="📊", layout="wide")

from painel_view import render  # noqa: E402

render()
