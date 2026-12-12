"""Cliente do LLM (API compatível com OpenAI; padrão Groq). Mesma configuração de antes."""
import os
import time

from openai import OpenAI

BASE_URL = os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1")
MODEL = os.getenv("LLM_MODEL", "llama-3.3-70b-versatile")


def chave_api() -> str | None:
    """Lê LLM_API_KEY das variáveis de ambiente ou dos secrets do Streamlit."""
    chave = os.getenv("LLM_API_KEY") or os.getenv("GROQ_API_KEY")
    if chave:
        return chave
    try:
        import streamlit as st
        return st.secrets.get("LLM_API_KEY")
    except Exception:
        return None


def criar_chat(api_key: str):
    """Devolve chat(messages, json_mode) -> texto. Tenta de novo em caso de limite (429)."""
    # timeout curto e sem retry interno do SDK: o laço abaixo cuida das tentativas (evita travar ~10 min numa chamada)
    client = OpenAI(api_key=api_key, base_url=BASE_URL, timeout=60, max_retries=0)

    def chat(messages, json_mode=False):
        kwargs = {"model": MODEL, "messages": messages, "temperature": 0.1}
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        for i in range(4):
            try:
                return client.chat.completions.create(**kwargs).choices[0].message.content or ""
            except Exception as e:
                if "429" in str(e) and i < 3:
                    time.sleep(4 * (i + 1))
                    continue
                raise

    return chat
