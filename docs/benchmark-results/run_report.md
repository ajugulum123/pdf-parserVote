# Extraction eval report

_Generated 2026-11-17 01:42 UTC · 5 documents · 18 fields_

## Headline

| Metric | Value |
| --- | --- |
| Field accuracy (pipeline) | 18/18 (100.0%) |
| Field accuracy (single-model baseline) | 15/18 (83.3%) |
| Escalation rate (judge or human) | 3/18 (16.7%) |
| Human-review rate | 1/18 (5.6%) |
| Mean cost per document | $0.00492 |
| Total cost (5 priced docs) | $0.02462 |

## Accuracy by document type

| Doc type | Accuracy |
| --- | --- |
| invoice | 12/12 (100.0%) |
| receipt | 6/6 (100.0%) |

## Accuracy by field

| Field | Accuracy |
| --- | --- |
| date | 5/5 (100.0%) |
| invoice_number | 3/3 (100.0%) |
| merchant | 2/2 (100.0%) |
| notes | 3/3 (100.0%) |
| total | 5/5 (100.0%) |

## Per-document detail

| Document | Type | Fields correct | Cost |
| --- | --- | --- | --- |
| inv-001 | invoice | 4/4 | $0.00292 |
| inv-002 | invoice | 4/4 | $0.00292 |
| inv-003 | invoice | 4/4 | $0.00792 |
| rcpt-001 | receipt | 3/3 | $0.00292 |
| rcpt-002 | receipt | 3/3 | $0.00792 |
