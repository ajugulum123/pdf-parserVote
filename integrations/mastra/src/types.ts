/**
 * Wire types shared between the Mastra workflow and the pdf-extract service API.
 *
 * These mirror the service's request/response models (`packages/service-api`). The
 * document, schema, providers and ruleset payloads are forwarded verbatim to the service,
 * so they are typed loosely here (`jsonValue`) — the Python service is the single source of
 * truth for their shape. The parts the workflow actually inspects (run state, review items,
 * audit field decisions) are typed precisely.
 */

import { z } from 'zod';

/** A JSON value — used for payloads the workflow forwards to the service unchanged. */
export type JsonValue =
  | string
  | number
  | boolean
  | null
  | JsonValue[]
  | { [key: string]: JsonValue };

export const jsonValueSchema: z.ZodType<JsonValue> = z.lazy(() =>
  z.union([
    z.string(),
    z.number(),
    z.boolean(),
    z.null(),
    z.array(jsonValueSchema),
    z.record(jsonValueSchema),
  ]),
);

export const runStatusSchema = z.enum(['running', 'awaiting_review', 'completed', 'failed']);
export type RunStatus = z.infer<typeof runStatusSchema>;

export const reviewItemSchema = z.object({
  item_id: z.string(),
  document_id: z.string(),
  field_name: z.string(),
  candidates: z.array(z.string()).default([]),
  crop_key: z.string().nullable().default(null),
  page_number: z.number().nullable().default(null),
});
export type ReviewItem = z.infer<typeof reviewItemSchema>;

/** The slice of an audit record the workflow reads; the rest is carried opaquely. */
export const fieldDecisionSchema = z
  .object({
    field_name: z.string(),
    final_value: z.string().nullable(),
    path: z.string(),
  })
  .passthrough();

export const auditSchema = z
  .object({
    document_id: z.string(),
    client_id: z.string(),
    field_decisions: z.array(fieldDecisionSchema),
  })
  .passthrough();
export type Audit = z.infer<typeof auditSchema>;

export const runStateSchema = z.object({
  run_id: z.string(),
  status: runStatusSchema,
  pending_reviews: z.array(reviewItemSchema).default([]),
  audit: auditSchema.nullable().default(null),
  error: z.string().nullable().default(null),
});
export type RunState = z.infer<typeof runStateSchema>;

/** A reviewer's decision — the data a suspended review step resumes with. */
export const reviewSubmissionSchema = z.object({
  item_id: z.string(),
  chosen_value: z.string().nullable(),
  reviewer_id: z.string().min(1),
  note: z.string().default(''),
});
export type ReviewSubmission = z.infer<typeof reviewSubmissionSchema>;

export const validationResponseSchema = z.object({
  ok: z.boolean(),
  issues: z.array(z.string()).default([]),
});
export type ValidationResponse = z.infer<typeof validationResponseSchema>;

/**
 * Email authentication results carried in from ingestion (already computed upstream, e.g.
 * from the `Authentication-Results` header). The domain/auth gate reads these; it does not
 * recompute SPF/DKIM/DMARC and does not depend on the Gmail package.
 */
export const authResultSchema = z.enum(['pass', 'fail', 'neutral', 'none', 'unknown']);
export type AuthResult = z.infer<typeof authResultSchema>;

export const emailMetadataSchema = z.object({
  message_id: z.string(),
  sender: z.string(),
  sender_domain: z.string(),
  spf: authResultSchema,
  dkim: authResultSchema,
  dmarc: authResultSchema,
  subject: z.string().default(''),
});
export type EmailMetadata = z.infer<typeof emailMetadataSchema>;

/** The workflow's input: an already-fetched PDF (as a prepared document) plus context. */
export const workflowInputSchema = z.object({
  document: jsonValueSchema,
  schema: jsonValueSchema,
  providers: jsonValueSchema.optional(),
  ruleset: jsonValueSchema.optional(),
  blobs: z.record(z.string()).default({}),
  emailMetadata: emailMetadataSchema,
  allowedDomains: z.array(z.string()).min(1),
});
export type WorkflowInput = z.infer<typeof workflowInputSchema>;

/** The workflow's final result. */
export const workflowOutputSchema = z.object({
  documentId: z.string(),
  status: runStatusSchema,
  fields: z.record(z.string().nullable()),
  decisionPaths: z.record(z.string()),
  violations: z.array(z.string()),
});
export type WorkflowOutput = z.infer<typeof workflowOutputSchema>;
