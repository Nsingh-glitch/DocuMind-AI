# DocuMind frontend

Run the API and its PostgreSQL, Redis, and MinIO dependencies, then run `npm install` and `npm run dev` from this directory. Vite serves the app at `http://localhost:5173`; the backend CORS defaults already allow that origin. Set `VITE_API_BASE_URL` when the API is hosted somewhere other than `http://localhost:8000`.

Run `npm run typecheck` for TypeScript validation and `npm run build` for a production bundle.
