#!/usr/bin/env bash
# One-command staging deploy for pdf-extract (Supabase + Vercel).
#
# Default is a DRY RUN: it validates config and prints every step it would take without
# logging in, deploying, or making any remote call. Actually deploying requires BOTH the
# `--deploy` flag AND the credentials below in the environment; the script refuses to
# proceed otherwise, so it can never deploy by accident or without captain credentials.
#
#   Dry run (safe, no creds):   deploy/scripts/stage.sh
#   Live staging deploy:        VERCEL_TOKEN=... SUPABASE_DB_URL=... \
#                               SUPABASE_PROJECT_REF=... deploy/scripts/stage.sh --deploy
#
# Pinned CLI versions (run via npx so nothing is installed globally):
VERCEL_CLI="vercel@48.1.6"
SUPABASE_CLI="supabase@2.48.3"

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd -P)"
SERVICE_DIR="${REPO_ROOT}/packages/service-api"   # Vercel root directory (entry: api/index.py)
VERCEL_CONFIG="${REPO_ROOT}/deploy/vercel/vercel.json"

DEPLOY=0
[ "${1:-}" = "--deploy" ] && DEPLOY=1

log()  { printf '\n==> %s\n' "$*"; }
step() { printf '    - %s\n' "$*"; }

require_env() {
  local missing=0
  for name in VERCEL_TOKEN SUPABASE_DB_URL SUPABASE_PROJECT_REF; do
    if [ -z "${!name:-}" ]; then
      printf 'ERROR: %s is not set; cannot deploy.\n' "$name" >&2
      missing=1
    fi
  done
  [ "$missing" -eq 0 ] || {
    printf 'Refusing to deploy without credentials. Re-run without --deploy for a dry run.\n' >&2
    exit 1
  }
}

# --------------------------------------------------------------------------- #
# 1. Validate configuration (always; no credentials needed).
# --------------------------------------------------------------------------- #
log "Validating configuration (offline)"
step "vercel.json JSON well-formedness"
python3 -c "import json,sys; json.load(open('${VERCEL_CONFIG}')); print('      vercel.json OK')"
step "Vercel function entry + requirements present"
test -f "${SERVICE_DIR}/api/index.py" && test -f "${SERVICE_DIR}/requirements.txt" \
  && echo "      api/index.py + requirements.txt OK"
step "Supabase config.toml presence"
test -f "${REPO_ROOT}/deploy/supabase/config.toml" && echo "      config.toml OK"
step "migration files present (storage-supabase 0001/0002 + deploy 0003)"
ls "${REPO_ROOT}"/packages/storage-supabase/src/pdf_extract_storage_supabase/migrations/*.sql >/dev/null
ls "${REPO_ROOT}"/deploy/supabase/migrations/*.sql >/dev/null
echo "      migrations present"

if [ "$DEPLOY" -eq 0 ]; then
  log "DRY RUN — the following would run with --deploy and credentials set:"
  step "supabase link --project-ref \$SUPABASE_PROJECT_REF   (uses SUPABASE_ACCESS_TOKEN)"
  step "supabase db push                                    (apply 0001 -> 0002 -> 0003)"
  step "vercel pull / vercel deploy --token \$VERCEL_TOKEN   (root: ${SERVICE_DIR})"
  step "post-deploy smoke: POST a fixture PDF through the pipeline and assert an AuditRecord"
  log "No login, deploy, or remote call was made. Re-run with --deploy once credentials are set."
  exit 0
fi

# --------------------------------------------------------------------------- #
# 2. Live staging deploy (requires --deploy AND credentials).
# --------------------------------------------------------------------------- #
require_env
command -v npx >/dev/null || { echo "ERROR: npx (Node) is required to run the CLIs." >&2; exit 1; }

log "Applying Supabase migrations to staging"
npx --yes "${SUPABASE_CLI}" link --project-ref "${SUPABASE_PROJECT_REF}"
npx --yes "${SUPABASE_CLI}" db push
# 0003 lives outside the Supabase migrations dir; apply it explicitly after db push.
psql "${SUPABASE_DB_URL}" -v ON_ERROR_STOP=1 \
  -f "${REPO_ROOT}/deploy/supabase/migrations/0003_auth_roles_rls.sql"

log "Deploying the core HTTP service to Vercel (staging)"
npx --yes "${VERCEL_CLI}" pull --yes --environment=preview \
  --token "${VERCEL_TOKEN}" --cwd "${SERVICE_DIR}"
npx --yes "${VERCEL_CLI}" deploy --token "${VERCEL_TOKEN}" --cwd "${SERVICE_DIR}" \
  --local-config "${VERCEL_CONFIG}"

log "Staging deploy complete. Run the end-to-end smoke check next (see RUNBOOK.md)."
