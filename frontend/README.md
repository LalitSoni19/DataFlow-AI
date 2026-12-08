# DataFlow AI Studio

From the repository root on Windows, start the local studio with the project environment:

```powershell
.\venv\Scripts\python.exe scripts\run_studio.py
```

Open http://127.0.0.1:8011/studio/. Import a sales file, review the mapping, publish, then open SQL Workspace or AI Analyst. The studio uses temporary DuckDB workspaces per browser. The assistant uses the project's configured AI provider for open-ended questions. Start with `--offline` to use only built-in warehouse queries. Stopping the process clears preview data. The existing Streamlit app starts separately.

## Source layout

Both entries mount the workspace through `src/studio.js`, which owns navigation, the selected currency and the current dataset. The hosted React entry handles sign-in in `src/main.tsx`. Page rendering and interactions live in `src/views/`. Shared controls, charts and HTTP requests live in `src/ui.js`, `src/charts.js` and `src/api.js`.

## Verify

```powershell
.\venv\Scripts\python.exe -m pytest
node --test frontend/src/studio.test.js
.\venv\Scripts\python.exe scripts/verify_studio.py
```

The browser check uses Playwright and Microsoft Edge. On Linux CI, set `STUDIO_BROWSER_CHANNEL` to an empty string to use Playwright Chromium.

## Hosted preview

Build the frontend from this directory with `npm ci` and `npm run build`. The build uses the WebAssembly distribution of Rollup for compatibility with Windows Application Control. Publish `dist/` as static assets. The hosted entry uses OIDC Authorization Code with PKCE. The local entry exercises the same studio UI using a session cookie.

| Location | Configuration |
| --- | --- |
| Frontend build | `VITE_API_BASE_URL`, `VITE_OIDC_ISSUER`, `VITE_OIDC_CLIENT_ID`, and the API audience or scope required by your identity provider. Use `VITE_OIDC_AUDIENCE` and `VITE_OIDC_SCOPE` for these values. |
| Identity provider | Register the frontend root URL as an exact sign-in and sign-out redirect. Configure the client to request an RS256 access token for the backend audience. |
| API host | Run the existing FastAPI service with production mode, an explicit frontend CORS origin, and the existing OIDC, JWT, MotherDuck and LLM settings in the host's secret manager. Use a separate test warehouse for a preview. |
| Optional HTTPS imports | Set `DATAFLOW_STUDIO_SOURCE_HOSTS` on the API process to a comma-separated list of trusted source hostnames. Connectors accept HTTPS on port 443 and reject redirects. |

Use one API instance for this preview. Reviewed uploads live on its temporary filesystem until publication. A restart before publication requires a new preview. Verify published imports survive a restart and restore from MotherDuck before switching public links.
