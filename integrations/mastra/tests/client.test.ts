/**
 * HttpServiceClient tests against a tiny in-process HTTP server (no real service needed):
 * requests are shaped correctly, responses parse into typed models, and non-2xx responses
 * raise ServiceError.
 */

import { createServer, type IncomingMessage, type Server, type ServerResponse } from 'node:http';
import type { AddressInfo } from 'node:net';

import { afterAll, beforeAll, describe, expect, it } from 'vitest';

import { HttpServiceClient, ServiceError } from '../src/client.js';

interface Recorded {
  method: string;
  url: string;
  body: string;
}

const recorded: Recorded[] = [];
let server: Server;
let baseUrl = '';

function readBody(req: IncomingMessage): Promise<string> {
  return new Promise((resolve) => {
    let data = '';
    req.on('data', (chunk) => (data += chunk));
    req.on('end', () => resolve(data));
  });
}

function respond(res: ServerResponse, status: number, payload: unknown): void {
  res.writeHead(status, { 'content-type': 'application/json' });
  res.end(JSON.stringify(payload));
}

const completedRun = {
  run_id: 'r1',
  status: 'completed',
  pending_reviews: [],
  audit: { document_id: 'sha256:abc', client_id: 'c', field_decisions: [] },
  error: null,
};

beforeAll(async () => {
  server = createServer(async (req, res) => {
    const body = await readBody(req);
    recorded.push({ method: req.method ?? '', url: req.url ?? '', body });
    const url = req.url ?? '';
    if (url === '/healthz') return respond(res, 200, { status: 'ok' });
    if (url === '/v1/runs') return respond(res, 200, { ...completedRun, run_id: 'started' });
    if (url.endsWith('/reviews')) return respond(res, 200, completedRun);
    if (url === '/v1/runs/missing') return respond(res, 404, 'unknown run');
    if (url === '/v1/validate') return respond(res, 200, { ok: false, issues: ['bad'] });
    return respond(res, 404, 'not found');
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address() as AddressInfo;
  baseUrl = `http://127.0.0.1:${port}`;
});

afterAll(async () => {
  await new Promise<void>((resolve, reject) =>
    server.close((err) => (err ? reject(err) : resolve())),
  );
});

describe('HttpServiceClient', () => {
  it('reports health', async () => {
    const client = new HttpServiceClient({ baseUrl });
    expect(await client.health()).toBe(true);
  });

  it('starts a run with a JSON body and parses the state', async () => {
    const client = new HttpServiceClient({ baseUrl });
    const state = await client.startRun({ document: { pages: [] }, schema: {} });
    expect(state.run_id).toBe('started');
    expect(state.status).toBe('completed');
    const call = recorded.find((r) => r.url === '/v1/runs');
    expect(call?.method).toBe('POST');
    expect(JSON.parse(call?.body ?? '{}')).toMatchObject({ document: { pages: [] } });
  });

  it('submits a review decision', async () => {
    const client = new HttpServiceClient({ baseUrl });
    const state = await client.submitReview('r1', {
      item_id: 'i1',
      chosen_value: 'INV-42',
      reviewer_id: 'alex',
      note: '',
    });
    expect(state.status).toBe('completed');
    const call = recorded.find((r) => r.url === '/v1/runs/r1/reviews');
    expect(JSON.parse(call?.body ?? '{}')).toMatchObject({ item_id: 'i1', reviewer_id: 'alex' });
  });

  it('runs validation', async () => {
    const client = new HttpServiceClient({ baseUrl });
    const result = await client.validate({ schema: {}, values: { a: null } });
    expect(result.ok).toBe(false);
    expect(result.issues).toEqual(['bad']);
  });

  it('raises ServiceError on a non-2xx response', async () => {
    const client = new HttpServiceClient({ baseUrl });
    await expect(client.getRun('missing')).rejects.toBeInstanceOf(ServiceError);
    await expect(client.getRun('missing')).rejects.toMatchObject({ status: 404 });
  });

  it('health is false when the endpoint is unreachable', async () => {
    const client = new HttpServiceClient({ baseUrl: 'http://127.0.0.1:1', timeoutMs: 200 });
    expect(await client.health()).toBe(false);
  });
});
