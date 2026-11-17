/**
 * HTTP client for the pdf-extract service API.
 *
 * The workflow depends on the {@link ServiceClient} interface, not on `fetch`, so tests
 * inject a fake and the real workflow talks to a running service. All methods are async and
 * throw {@link ServiceError} on a non-2xx response.
 */

import {
  type JsonValue,
  type RunState,
  runStateSchema,
  type ReviewSubmission,
  type ValidationResponse,
  validationResponseSchema,
} from './types.js';

export interface StartRunRequest {
  document: JsonValue;
  schema: JsonValue;
  providers?: JsonValue;
  ruleset?: JsonValue;
  blobs?: Record<string, string>;
}

export interface ValidateRequest {
  schema: JsonValue;
  values: Record<string, string | null>;
  ruleset?: JsonValue;
}

export interface ServiceClient {
  health(): Promise<boolean>;
  startRun(request: StartRunRequest): Promise<RunState>;
  getRun(runId: string): Promise<RunState>;
  submitReview(runId: string, submission: ReviewSubmission): Promise<RunState>;
  validate(request: ValidateRequest): Promise<ValidationResponse>;
}

export class ServiceError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(`service responded ${status}: ${message}`);
    this.name = 'ServiceError';
    this.status = status;
  }
}

export interface HttpServiceClientOptions {
  baseUrl: string;
  /** Per-request timeout in milliseconds. */
  timeoutMs?: number;
  fetch?: typeof fetch;
}

export class HttpServiceClient implements ServiceClient {
  private readonly baseUrl: string;
  private readonly timeoutMs: number;
  private readonly fetchImpl: typeof fetch;

  constructor(options: HttpServiceClientOptions) {
    this.baseUrl = options.baseUrl.replace(/\/+$/, '');
    this.timeoutMs = options.timeoutMs ?? 15_000;
    this.fetchImpl = options.fetch ?? fetch;
  }

  async health(): Promise<boolean> {
    try {
      const response = await this.request('GET', '/healthz');
      return (response as { status?: string }).status === 'ok';
    } catch {
      return false;
    }
  }

  async startRun(request: StartRunRequest): Promise<RunState> {
    return runStateSchema.parse(await this.request('POST', '/v1/runs', request));
  }

  async getRun(runId: string): Promise<RunState> {
    return runStateSchema.parse(await this.request('GET', `/v1/runs/${encodeURIComponent(runId)}`));
  }

  async submitReview(runId: string, submission: ReviewSubmission): Promise<RunState> {
    const path = `/v1/runs/${encodeURIComponent(runId)}/reviews`;
    return runStateSchema.parse(await this.request('POST', path, submission));
  }

  async validate(request: ValidateRequest): Promise<ValidationResponse> {
    return validationResponseSchema.parse(await this.request('POST', '/v1/validate', request));
  }

  private async request(method: string, path: string, body?: unknown): Promise<unknown> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.timeoutMs);
    try {
      const response = await this.fetchImpl(`${this.baseUrl}${path}`, {
        method,
        headers: body === undefined ? undefined : { 'content-type': 'application/json' },
        body: body === undefined ? undefined : JSON.stringify(body),
        signal: controller.signal,
      });
      const text = await response.text();
      if (!response.ok) {
        throw new ServiceError(response.status, text || response.statusText);
      }
      return text ? JSON.parse(text) : {};
    } finally {
      clearTimeout(timer);
    }
  }
}
