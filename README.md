# Vorcarlos · Assistente de tarifas e regras · Banco Aurora

MVP com dados 100% fictícios. Responde dúvidas de clientes sobre tarifas e regras (conta, cartão, Pix e crédito pessoal) com base nas regras vigentes da planilha `base_banco_aurora.xlsx`, citando a fonte de cada resposta.

## Partes
- **App do cliente (`app.py`):** chat, 👍/👎 em cada resposta, transbordo para atendente (fictício, com resumo) e encerramento com nota de 1 a 5.
- **Painel interno (`painel.py`):** fila de transbordos, KPIs e avaliação contra o gabarito. Não é para o cliente: publique como um segundo app.

## Como funciona
1. Mascara CPF, cartão, telefone e e-mail antes de tudo.
2. Se for pergunta de acompanhamento, o modelo reescreve a pergunta como completa (ex.: "e no Black?" vira "mensalidade do cartão Aurora Black?").
3. Busca BM25 só nas regras vigentes (status e datas).
4. O modelo responde em JSON (`resposta`, `fontes`, `acao`, `motivo`), com base em `prompts/sistema.md`.

## Configuração (secrets do Streamlit Cloud ou variáveis de ambiente)
```toml
LLM_API_KEY = "sua-chave-da-groq"
# opcionais
# LLM_MODEL = "llama-3.3-70b-versatile"
# LLM_BASE_URL = "https://api.groq.com/openai/v1"
# RAG_TOP_K = "4"
# RAG_LIMIAR = "1.0"
# HISTORICO_TROCAS = "5"
# SQLITE_PATH = "aurora.db"
```

## Rodar localmente
```powershell
python -m pip install -r requirements.txt
```
```powershell
$env:LLM_API_KEY = "sua-chave"; streamlit run app.py
```
```powershell
streamlit run painel.py
```

## Limites
- Métricas e conversas ficam em SQLite (`aurora.db`). No Streamlit Cloud o disco é temporário: os dados somem quando o app reinicia.
- O painel não tem login. Quem tiver o link consegue ver a fila e as métricas.
- A avaliação usa o próprio LLM como juiz do acerto.
