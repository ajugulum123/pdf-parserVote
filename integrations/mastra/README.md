# integrations/mastra

TypeScript Mastra workflow that orchestrates the pipeline: intake → domain + auth checks →
store PDF → page triage → (OCR when needed) → voting gate → judge → validation → store. It
calls the Python core through a small HTTP/job interface rather than reimplementing logic,
and uses Mastra's suspend/resume for human review steps.

**Phase 0:** placeholder only. The TypeScript toolchain (package.json, tsconfig) and the
workflow are added in Phase 8, so no Node toolchain is wired into Phase 0 checks.
