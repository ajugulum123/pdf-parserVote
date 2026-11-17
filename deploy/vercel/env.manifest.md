# Vercel environment variables — names only (values live in the Vercel secret store)

Set these on the Vercel project (Settings → Environment Variables, per environment). This
file lists **names only**; no values are committed. Names match the repo-root
`.env.example`. Mark every secret as a Vercel "Sensitive" / encrypted variable; they are
never placed in `vercel.json`.

| Variable | Secret? | Used by |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` | yes | Claude voter / judge adapter (default & hybrid modes) |
| `GEMINI_API_KEY` | yes | Gemini voter + embeddings |
| `PDF_EXTRACT_LLM_A_PROVIDER` / `_MODEL` | no | voter A role config |
| `PDF_EXTRACT_LLM_B_PROVIDER` / `_MODEL` | no | voter B role config |
| `PDF_EXTRACT_JUDGE_PROVIDER` / `_MODEL` | no | judge role config |
| `PDF_EXTRACT_OPENAI_COMPAT_BASE_URL` | no | self-hosted / hybrid endpoint (vLLM/Ollama) |
| `PDF_EXTRACT_OPENAI_COMPAT_API_KEY` | yes (optional) | self-hosted endpoint auth, when the server needs one |
| `SUPABASE_URL` | no | Supabase Storage REST base |
| `SUPABASE_SERVICE_ROLE_KEY` | yes | Supabase Storage auth header |
| `SUPABASE_DB_URL` | yes | Postgres (asyncpg) connection; **use the pooled, RLS-bound, non-superuser connection string** |
| `PDF_EXTRACT_STORAGE_BUCKET` | no | Storage bucket name |
| `PDF_EXTRACT_EMBEDDING_PROVIDER` / `_MODEL` / `_DIM` | no | embeddings (gemini, dim 768) |
| `TESSERACT_CMD` | no | OCR binary path (local OCR in default mode) |

Notes
- `SUPABASE_DB_URL` must be the **non-superuser** app connection (Supabase `authenticated`
  / `pdf_extract_app`), so row-level security is enforced — a superuser bypasses RLS.
- The deploy token `VERCEL_TOKEN` is used by CI / the deploy script, not by the running
  function; it is never added to the function's environment.
- In bring-your-own-account deployments these are set in the client's own Vercel project.
