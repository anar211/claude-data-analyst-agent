# 📊 Claude Data Analyst Agent

> AI agent that answers business questions in plain language by exploring a database, writing SQL, running it safely and explaining the numbers.
>
> *AI-агент аналитика данных: задаёте вопрос обычным языком, агент сам изучает схему БД, пишет SQL, строит графики и объясняет результат.*

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)
![Claude API](https://img.shields.io/badge/Claude_API-tool_use-D97757)
![SQLite](https://img.shields.io/badge/SQL-SQLite-003B57?logo=sqlite)
![Streamlit](https://img.shields.io/badge/UI-Streamlit-FF4B4B?logo=streamlit&logoColor=white)
![Tests](https://img.shields.io/badge/tests-pytest-0A9EDC)
![License](https://img.shields.io/badge/license-MIT-green)

```text
? Which product category has the highest gross margin?
  > list_tables
  > run_sql   gross margin by category on completed orders
  > make_chart Gross margin by category, %
```

## What it does

- **Natural language → SQL → insight.** The agent learns the schema itself, writes queries, reads results, fixes its own SQL errors and answers with numbers it actually queried.
- **Charts on demand.** A `make_chart` tool turns any aggregate query into a clean PNG chart.
- **Safe by design.** The model can only read data (see [Safety](#safety)).
- **Two interfaces.** A command-line tool and a Streamlit chat UI that shows every tool call and the SQL used.
- **Tested offline.** The agent loop is covered by tests that use a scripted fake client, so CI needs no API key.

Example charts the `make_chart` tool produces on the bundled demo database:

| Monthly revenue | Gross margin by category |
|---|---|
| ![Monthly revenue](docs/monthly-revenue.png) | ![Margin by category](docs/margin-by-category.png) |

> The database is **synthetic** (generated with a fixed seed by `data_agent/db.py`), so the numbers are for demonstration only.

## Architecture

```mermaid
flowchart LR
    U[User question] --> A[Agent loop<br/>agent.py]
    A <-->|messages + tools| C[Claude API<br/>tool use]
    A --> T{Tools}
    T --> L[list_tables / sample_rows]
    T --> S[run_sql]
    T --> G[make_chart]
    S & G & L --> Q[SQL guard<br/>read-only, timeout, row cap]
    Q --> D[(SQLite)]
    G --> P[PNG chart]
```

| File | Role |
|---|---|
| `data_agent/agent.py` | Agent loop: calls Claude, runs requested tools, returns all tool results in one message, step limit, token accounting |
| `data_agent/tools.py` | Tool JSON schemas (`strict: true`) and their Python implementations |
| `data_agent/sql_guard.py` | Read-only query execution with five safety layers |
| `data_agent/db.py` | Deterministic generator for the demo shop database |
| `app.py` | Streamlit chat UI |
| `data_agent/cli.py` | Command-line interface |

## Safety

The model never gets a writable connection. Every query passes through `sql_guard.py`:

1. **Static check:** exactly one statement, starting with `SELECT` or `WITH`.
2. **Read-only file handle:** SQLite opened with `mode=ro`.
3. **Authorizer callback:** any action other than read/select/function is denied, so `WITH ... INSERT` tricks fail too.
4. **Time budget:** a progress handler interrupts queries that run too long (e.g. runaway recursive CTEs).
5. **Row cap:** results are capped (200 rows) to keep the context small; the prompt tells the model to aggregate in SQL.

Rejected queries come back to the model as `is_error` tool results, so it can correct itself.

## Quick start

```bash
git clone https://github.com/anar211/claude-data-analyst-agent.git
cd claude-data-analyst-agent
python -m venv .venv && source .venv/bin/activate
pip install -e ".[ui,dev]"

# Credentials
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart

python -m data_agent.db                 # build the demo database
data-agent "Top 5 cities by revenue from B2B customers"
streamlit run app.py                    # chat UI on http://localhost:8501
```

Docker:

```bash
docker build -t data-agent .
docker run -p 8501:8501 -e ANTHROPIC_API_KEY data-agent
```

### Configuration

| Variable | Default | Meaning |
|---|---|---|
| `CLAUDE_MODEL` | `claude-opus-5-6` | Model ID |
| `AGENT_EFFORT` | `medium` | `low` / `medium` / `high` / `xhigh` / `max` |
| `AGENT_DB_PATH` | `data/shop.db` | SQLite database to analyse |
| `AGENT_MAX_STEPS` | `12` | Max model turns per question |

The default model requires an organization with 30-day data retention; under zero data retention set `CLAUDE_MODEL=claude-opus-5-5`. Requests opt into server-side refusal fallbacks (`fallbacks="default"`), so a declined request is retried on a suitable fallback model inside the same call.

To point the agent at your own data, set `AGENT_DB_PATH` to any SQLite file.

## Tests

```bash
pytest -q      # 17 tests, no API key needed
ruff check .
```

Covered: SQL guard (destructive statements, multi-statement injection, `WITH ... INSERT`, runaway recursion, row cap), the full tool loop with a scripted client, tool errors returned to the model, refusals and the step limit.

## Ideas for next steps

- PostgreSQL / ClickHouse adapters behind the same guard interface
- Saving question → SQL pairs as few-shot examples for a specific database
- An evaluation set of questions with known answers to measure accuracy

## License

MIT
