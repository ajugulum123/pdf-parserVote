/**
 * Public surface of the pdf-extract Mastra integration.
 */

export {
  HttpServiceClient,
  type HttpServiceClientOptions,
  ServiceError,
  type ServiceClient,
  type StartRunRequest,
  type ValidateRequest,
} from './client.js';
export { createPdfExtractMastra, PIPELINE_WORKFLOW_ID } from './mastra.js';
export { createPipelineWorkflow, DomainAuthError } from './workflow.js';
export type {
  Audit,
  EmailMetadata,
  ReviewItem,
  ReviewSubmission,
  RunState,
  RunStatus,
  ValidationResponse,
  WorkflowInput,
  WorkflowOutput,
} from './types.js';
