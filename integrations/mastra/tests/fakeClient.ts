/**
 * A deterministic in-memory {@link ServiceClient} that mirrors the real service's run
 * lifecycle (start → awaiting_review → resolve → completed), so the workflow's
 * suspend/resume behavior can be tested without a running service or network.
 */

import type {
  ServiceClient,
  StartRunRequest,
  ValidateRequest,
} from '../src/client.js';
import type { ReviewSubmission, RunState, ValidationResponse } from '../src/types.js';

export interface FakeScenario {
  documentId: string;
  /** Fields accepted outright (final value by field name). */
  accepted: Record<string, string>;
  /** Fields that must be reviewed by a human, surfaced one at a time in this order. */
  reviewFields: string[];
  /** Validation result returned by `validate` (defaults to ok). */
  validation?: ValidationResponse;
}

interface FakeRun {
  pending: string[];
  decided: Record<string, string | null>;
}

export class FakeServiceClient implements ServiceClient {
  readonly startCalls: StartRunRequest[] = [];
  readonly reviewCalls: Array<{ runId: string; submission: ReviewSubmission }> = [];
  readonly validateCalls: ValidateRequest[] = [];

  private readonly runs = new Map<string, FakeRun>();
  private counter = 0;

  constructor(private readonly scenario: FakeScenario) {}

  async health(): Promise<boolean> {
    return true;
  }

  async startRun(request: StartRunRequest): Promise<RunState> {
    this.startCalls.push(request);
    const runId = `fake-run-${++this.counter}`;
    this.runs.set(runId, { pending: [...this.scenario.reviewFields], decided: {} });
    return this.state(runId);
  }

  async getRun(runId: string): Promise<RunState> {
    return this.state(runId);
  }

  async submitReview(runId: string, submission: ReviewSubmission): Promise<RunState> {
    this.reviewCalls.push({ runId, submission });
    const run = this.runs.get(runId);
    if (!run) {
      throw new Error(`unknown run ${runId}`);
    }
    const field = run.pending.shift();
    if (field === undefined) {
      throw new Error('no pending review to resolve');
    }
    run.decided[field] = submission.chosen_value;
    return this.state(runId);
  }

  async validate(request: ValidateRequest): Promise<ValidationResponse> {
    this.validateCalls.push(request);
    return this.scenario.validation ?? { ok: true, issues: [] };
  }

  private state(runId: string): RunState {
    const run = this.runs.get(runId);
    if (!run) {
      throw new Error(`unknown run ${runId}`);
    }
    const nextField = run.pending[0];
    if (nextField !== undefined) {
      return {
        run_id: runId,
        status: 'awaiting_review',
        pending_reviews: [
          {
            item_id: `${this.scenario.documentId}:review:${nextField}`,
            document_id: this.scenario.documentId,
            field_name: nextField,
            candidates: [],
            crop_key: null,
            page_number: 1,
          },
        ],
        audit: null,
        error: null,
      };
    }
    return {
      run_id: runId,
      status: 'completed',
      pending_reviews: [],
      audit: {
        document_id: this.scenario.documentId,
        client_id: 'client-acme',
        field_decisions: [
          ...Object.entries(this.scenario.accepted).map(([field_name, final_value]) => ({
            field_name,
            final_value,
            path: 'accepted',
          })),
          ...this.scenario.reviewFields.map((field_name) => ({
            field_name,
            final_value: run.decided[field_name] ?? null,
            path: 'human',
          })),
        ],
      },
      error: null,
    };
  }
}
