# discord-ai-sheets-agent

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![Discord.py](https://img.shields.io/badge/discord.py-2.4%2B-5865F2?logo=discord&logoColor=white)
![Pydantic](https://img.shields.io/badge/Pydantic-v2-E92063?logo=pydantic&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

Bot de **Discord** com agente de IA em Python para consultar, somar, exportar e lancar dados em **planilhas empresariais** usando linguagem natural.

Em vez de deixar o modelo "chutar" resposta ou editar planilha solto, o fluxo usa **Tool Calling estruturado** validado com **Pydantic v2**, controle de permissao por cargo do Discord (**RBAC**) e log de auditoria de tudo que foi pedido (em `logs/audit.jsonl` e na aba somente-leitura `Auditoria`).

## Arquitetura

```mermaid
flowchart LR
    U["Discord (/perguntar ou @Bot)"] --> B["discord.py Bot"]
    CLI["CLI Local (sem token)"] --> O
    B --> RBAC["RBAC por Cargo<br/>(viewer / analyst / admin)"]
    RBAC --> O["Orchestrator<br/>(loop de tool calling)"]
    O <--> LLM["LLM Provider<br/>(Ollama / OpenAI-Compat / Demo)"]
    O --> TE["ToolExecutor (Pydantic v2)"]
    TE --> STORE["SheetStore"]
    STORE --> XLSX["Excel Local (.xlsx)"]
    STORE --> GS["Google Sheets (Opcional)"]
    TE --> AUD["Auditoria (JSONL + aba Excel)"]
```

## O que o agente faz

Ferramentas expostas via schema JSON para o LLM:
- `list_sheets` — mostra abas, colunas e total de linhas.
- `query_sheet` — filtra registros (`eq`, `neq`, `contains`, `gt`, `gte`, `lt`, `lte`).
- `aggregate_metrics` — calcula `sum`, `avg`, `min`, `max` e `count` (com `group_by` opcional).
- `export_report` — gera `.csv` em UTF-8 e anexa o arquivo direto na resposta do Discord.
- `append_row` — adiciona nova linha validando o cabecalho, auto-incrementando `ID` e calculando `Valor_Total`.

### Permissoes (RBAC)

| Nivel | Cargos padrao no `.env` | O que pode rodar |
| :--- | :--- | :--- |
| `viewer` | Demais membros | `list_sheets`, `query_sheet`, `aggregate_metrics` |
| `analyst` | `Analista`, `Comercial`, `Operacoes` | Tudo acima + `export_report` |
| `admin` | `Admin`, `Diretoria`, `Financeiro-Admin` | Tudo acima + `append_row` e `/auditoria` |

### Provedores de LLM suportados
- `demo` — modo offline deterministico sem precisar de chave de API (otimo para testar rapido).
- `ollama` — modelos locais (`llama3.1:8b`, `qwen2.5:7b`) sem enviar dados da planilha para fora.
- `openai_compatible` — funciona com OpenAI, Gemini (endpoint compativel), Groq ou OpenRouter.

## Testando localmente (sem token do Discord)

Ao rodar pela primeira vez, o projeto gera automaticamente `data/empresa_demo.xlsx` com dados ficticios (`Vendas`, `Despesas`, `Estoque` e `Auditoria`).

```bash
git clone https://github.com/IkarusRK/discord-ai-sheets-agent.git
cd discord-ai-sheets-agent
python -m venv .venv

# Windows (PowerShell)
.\.venv\Scripts\Activate.ps1
# Linux / macOS
# source .venv/bin/activate

pip install -e ".[dev]"

# consulta agregada
python -m discord_ai_sheets.cli_demo --prompt "total de vendas por regiao" --role analyst

# tentativa de escrita como viewer (bloqueada pelo RBAC e gravada na auditoria)
python -m discord_ai_sheets.cli_demo --prompt "adicionar venda Cliente=Acme, Quantidade=2, Valor_Unitario=800" --role viewer

# modo interativo
python -m discord_ai_sheets.cli_demo --role admin
```

## Subindo no Discord

1. Copie `.env.example` para `.env`.
2. Coloque o `DISCORD_BOT_TOKEN` (com **Message Content Intent** ativado no Discord Developer Portal).
3. Defina `LLM_PROVIDER` (`demo`, `ollama` ou `openai_compatible`).
4. Execute:
   ```bash
   python -m discord_ai_sheets.bot.discord_bot
   ```

Comandos disponiveis: `/perguntar`, `/planilhas`, `/relatorio`, `/auditoria` e `@Bot <pergunta>`.

## Docker Compose

```bash
# bot usando a configuracao do .env
docker compose up --build

# bot + Ollama rodando local no mesmo compose
docker compose --profile ollama up --build
```

## Testes

```bash
ruff check src tests
pytest --cov=discord_ai_sheets --cov-report=term-missing
```

## Estrutura

```text
discord-ai-sheets-agent/
├── .github/workflows/ci.yml
├── src/discord_ai_sheets/
│   ├── agent/
│   │   ├── orchestrator.py
│   │   ├── providers.py
│   │   └── tools.py
│   ├── bot/
│   │   ├── discord_bot.py
│   │   └── permissions.py
│   ├── storage/
│   │   ├── base.py
│   │   ├── excel_store.py
│   │   ├── google_sheets_store.py
│   │   └── seed_demo.py
│   ├── audit.py
│   ├── cli_demo.py
│   ├── config.py
│   └── models.py
├── tests/
├── Dockerfile
├── docker-compose.yml
└── pyproject.toml
```

## Autor

**Daniel Mata Reis** — [GitHub](https://github.com/IkarusRK) | [LinkedIn](https://www.linkedin.com/in/daniel-reis-6ba189317/)
