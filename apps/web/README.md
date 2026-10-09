# ai.finance web terminal

Next.js App Router frontend for the FastAPI service.

## Run locally

1. Start the API on port 8000 (see the repository README).
2. Copy `.env.example` to `.env.local` if the API uses a different address.
3. Run `npm ci`, then `npm run dev`.
4. Open <http://localhost:3000>.

`API_BASE_URL` is read only by the same-origin server route proxy. The browser calls `/api/backend/*`; it does not connect directly to FastAPI. Set `API_BASE_URL=http://api:8000` in Docker Compose.

## Screens

- `/` — market dashboard, watchlist, chart, indicators, and query panel.
- `/stocks/[symbol]` — the same stock terminal scoped to a symbol.

Market values come only from API responses. When the API labels a result as simulated, the terminal displays a development-data warning. Unavailable index and research sources stay empty and are identified as unconnected.
