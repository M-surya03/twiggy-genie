# Backend run steps

Run these commands from the project root in PowerShell. Use Python 3.11.

1. Create a local environment file only when one does not already exist, then
   edit it and replace the database password placeholder:

   ```powershell
   if (-not (Test-Path .env)) { Copy-Item .env.example .env }
   notepad .env
   ```

2. Start PostgreSQL 19 with the named Compose volume and wait for it to become
   healthy:

   ```powershell
   docker compose up -d db
   docker compose ps
   ```

3. Create and activate the Python environment, then install the project and
   test dependencies:

   ```powershell
   py -3.11 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -e ".[dev]"
   ```

4. Apply migrations and load the supplied restaurant/dish data:

   ```powershell
   python -m alembic upgrade head
   python -m twiggy.seed
   ```

5. Run the API, MCP server, simulator, and agent routes:

   ```powershell
   python -m uvicorn twiggy.main:app --reload
   ```

   The API is at `http://localhost:8000`; MCP Streamable HTTP is mounted at
   `http://localhost:8000/mcp/`.

6. In another PowerShell window, start the Vite client:

   ```powershell
   Set-Location web
   npm install
   npm run dev
   ```

7. Validate the backend and frontend:

   ```powershell
   Set-Location ..
   python -m pytest -q
   Set-Location web
   npm run build
   ```

8. Before deployment, run the direct MCP guardrail rehearsal:

   ```powershell
   Set-Location ..
   python -m pytest -q tests/hidden_rehearsal
   ```

9. To reproduce the latest 25-intent evaluation, configure `GROQ_API_KEY` in
   `.env`, then run:

   ```powershell
   python -m evals.run --intents 25
   ```

   The report is written to `evals/results/`; the runner may be affected by
   Groq quotas or service availability.

For production, use a managed PostgreSQL URL with the
`postgresql+psycopg://` scheme, set `APP_ENV=production`, configure the public
MCP endpoint and frontend CORS origin, and start Uvicorn on the platform's
`PORT`. Enable `ENABLE_EVAL_ENDPOINT=true` only on the judge deployment; the
public token endpoint is rate-limited and should be disabled after judging.
See [README.md](./README.md) for the API inventory and hosting checklist.

