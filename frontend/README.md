# EchoLoop modern frontend

On Windows, double-click `EchoLoop-modern.bat` in the project root. It builds the
React frontend, starts the Python backend and Vite, and opens
`http://127.0.0.1:8765/modern/`. The preview uses the same address as the legacy
app so browser preferences are shared. The Vite URL printed in the launcher
supports hot reload but has its own browser storage because its port differs.
Press Enter or Ctrl+C to stop the processes started by the launcher; compatible
existing backend and Vite processes are reused and left running. Set `ECHOLOOP_PORT` or `ECHOLOOP_DEV_PORT`
to change the backend or Vite port. Node.js, npm, and uv are required.

Experimental migration entry; legacy pages stay authoritative until each module passes its regressions.

- `npm ci` installs the locked frontend dependencies.
- `npm run dev` serves the development UI at `/static/modern/`; start the existing Python backend separately. Set `VITE_ECHOLOOP_BACKEND` in `.env.local` if its port is not 8765.
- `npm run build` emits static files into `src/echoloop/static/modern/`. Open `http://127.0.0.1:8765/modern/` after restarting the Python backend.
- `npm run typecheck` checks TypeScript.
- Settings now include learning and speech preferences, translation providers, ASR/TTS, metadata health, storage, backup, and phone access. Automated browser tests use isolated mock data; real downloads and restore operations still need acceptance testing.
- The preview remains Chinese-only and its theme is separate from the legacy theme. The learning, library, reader, and player pages still use the existing UI; see `../docs/frontend_migration.md`.

Looseleaf upstream source is vendored selectively using its registry dependency graph; see `THIRD_PARTY.md` and `LICENSE.looseleaf`. Existing MDX data and sandboxing are unchanged.
