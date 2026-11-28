# Pergunte ao nosso CEO · Banco Aurora

POC de RAG: busca BM25 nas regras vigentes da planilha `base_banco_aurora.xlsx` e o modelo responde
como o Vorcarlos, citando o ID da regra. Dados 100% fictícios.

Deploy no Streamlit Community Cloud: arquivo principal `app.py`. Em *Advanced settings → Secrets*:

```toml
LLM_API_KEY = "sua-chave-da-groq"
# opcionais
# LLM_MODEL = "llama-3.3-70b-versatile"
# LLM_BASE_URL = "https://api.groq.com/openai/v1"
```
