/**
 * Register the pdf-extract workflow on a Mastra instance.
 *
 * The workflow is built around an injected {@link ServiceClient}, so a caller wires the
 * HTTP client (pointing at a running service) for production, or a fake client in tests.
 */

import { Mastra } from '@mastra/core';

import type { ServiceClient } from './client.js';
import { createPipelineWorkflow } from './workflow.js';

export const PIPELINE_WORKFLOW_ID = 'pdf-extract-pipeline';

export function createPdfExtractMastra(client: ServiceClient): Mastra {
  const workflow = createPipelineWorkflow(client);
  return new Mastra({ workflows: { [PIPELINE_WORKFLOW_ID]: workflow } });
}
