# Multi-Agent Support Automation

Customer support tickets resolved by a team of Gemini agents that use internal
APIs through MCP tools.

Work in progress.

## Run

```bash
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
cp .env.example .env   # add GEMINI_API_KEY
.venv/bin/uvicorn app.main:app --reload
```
