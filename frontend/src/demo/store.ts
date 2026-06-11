// In-memory fake backend state for demo mode (VITE_DEMO=1).
//
// Seeds a believable workspace — six registered APIs, a dozen keys, and ~30
// days of usage events — and implements every mutation the management API
// supports. A background simulator appends fresh traffic every few seconds so
// analytics and request logs visibly move while the demo is open. Everything
// lives in module-level state and resets on page refresh.

import type {
  Analytics,
  AnalyticsByKey,
  AnalyticsQuery,
  Api,
  CreateApiRequest,
  CreateKeyRequest,
  Health,
  KeyCreated,
  KeyMeta,
  KeyRevoked,
  LogItem,
  LogPage,
  LogsQuery,
  LoginRequest,
  RegisterRequest,
  Scope,
  Token,
  UpdateApiRequest,
  User,
} from '../api/types';

/** Error thrown by demo handlers; the client converts it into `ApiError`. */
export class DemoError extends Error {
  readonly status: number;
  readonly detail: string;
  readonly body: unknown;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = 'DemoError';
    this.status = status;
    this.detail = detail;
    this.body = { detail };
  }
}

// ----- deterministic-ish randomness (stable seed data per page load) -----

function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const rand = mulberry32(0xd36a7e);

function randHex(chars: number): string {
  let out = '';
  for (let i = 0; i < chars; i++) {
    out += Math.floor(rand() * 16).toString(16);
  }
  return out;
}

function pick<T>(items: readonly T[]): T {
  return items[Math.floor(rand() * items.length)];
}

// ----- time helpers -----

const DAY_MS = 24 * 60 * 60 * 1000;

function nowIso(): string {
  return new Date().toISOString();
}

function daysAgoIso(days: number): string {
  return new Date(Date.now() - days * DAY_MS).toISOString();
}

// ----- internal record shapes -----

interface TrafficSpec {
  /** Average events per day while the key is active. */
  perDay: number;
  /** Fraction of requests that fail with 4xx/5xx. */
  errorRate: number;
  /** Of those errors, the share that are 5xx. */
  serverErrorShare: number;
  /** Fraction of requests rejected with 429. */
  rateLimitedRate: number;
  latencyBaseMs: number;
  latencyJitterMs: number;
  endpoints: readonly { method: string; path: string }[];
}

interface ApiRecord {
  id: number;
  name: string;
  slug: string;
  description: string | null;
  upstream_url: string | null;
  default_rate_limit: number;
  default_window_seconds: number;
  created_at: string;
}

interface KeyRecord {
  id: number;
  api_id: number;
  name: string;
  prefix: string;
  masked: string;
  scopes: Scope[];
  active: boolean;
  rate_limit: number | null;
  window_seconds: number | null;
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
  traffic: TrafficSpec;
}

interface EventRecord {
  id: number;
  api_id: number;
  key_id: number;
  endpoint: string;
  method: string;
  status: number;
  latency_ms: number;
  rate_limited: boolean;
  ts: number; // epoch ms (converted to iso8601 at the edge)
}

// ----- state -----

const apis: ApiRecord[] = [];
const keys: KeyRecord[] = [];
const events: EventRecord[] = [];

let nextApiId = 1;
let nextKeyId = 1;
let nextEventId = 1;
let nextUserId = 2;

let currentUser: User = {
  id: 1,
  email: 'demo@devgate.dev',
  created_at: daysAgoIso(180),
};

// ----- event generation -----

const SUCCESS_STATUSES = [200, 200, 200, 200, 201, 204] as const;
const CLIENT_ERROR_STATUSES = [400, 401, 403, 404, 422] as const;
const SERVER_ERROR_STATUSES = [500, 500, 502, 503] as const;

function makeEvent(key: KeyRecord, ts: number): EventRecord {
  const spec = key.traffic;
  const endpoint = pick(spec.endpoints);

  let status: number;
  let rateLimited = false;
  let latency = spec.latencyBaseMs + spec.latencyJitterMs * rand() * rand();

  if (rand() < spec.rateLimitedRate) {
    status = 429;
    rateLimited = true;
    latency = 2 + rand() * 6; // rejected at the gateway, never proxied
  } else if (rand() < spec.errorRate) {
    if (rand() < spec.serverErrorShare) {
      status = pick(SERVER_ERROR_STATUSES);
      latency += spec.latencyJitterMs * (1 + rand()); // slow failures
    } else {
      status = pick(CLIENT_ERROR_STATUSES);
    }
  } else {
    status = pick(SUCCESS_STATUSES);
  }

  return {
    id: 0, // assigned after seeding (in timestamp order) or on append
    api_id: key.api_id,
    key_id: key.id,
    endpoint: endpoint.path,
    method: endpoint.method,
    status,
    latency_ms: Math.max(1, Math.round(latency)),
    rate_limited: rateLimited,
    ts,
  };
}

function appendLiveEvent(key: KeyRecord): void {
  const ev = makeEvent(key, Date.now());
  ev.id = nextEventId++;
  events.push(ev);
  key.last_used_at = new Date(ev.ts).toISOString();
}

// ----- seeding -----

interface SeedKeySpec {
  name: string;
  scopes: Scope[];
  createdDaysAgo: number;
  revokedDaysAgo?: number;
  rate_limit?: number;
  window_seconds?: number;
  traffic: TrafficSpec;
}

interface SeedApiSpec {
  name: string;
  description: string | null;
  upstream_url: string | null;
  default_rate_limit: number;
  default_window_seconds: number;
  createdDaysAgo: number;
  keys: SeedKeySpec[];
}

const DEFAULT_TRAFFIC: TrafficSpec = {
  perDay: 18,
  errorRate: 0.02,
  serverErrorShare: 0.25,
  rateLimitedRate: 0.005,
  latencyBaseMs: 45,
  latencyJitterMs: 70,
  endpoints: [
    { method: 'GET', path: '/v1/items' },
    { method: 'POST', path: '/v1/items' },
    { method: 'GET', path: '/v1/items/{id}' },
  ],
};

const SEED_APIS: SeedApiSpec[] = [
  {
    name: 'Payments Service',
    description: 'Card charges, refunds, and payout orchestration for the storefront.',
    upstream_url: 'https://payments.internal.acme.dev',
    default_rate_limit: 120,
    default_window_seconds: 60,
    createdDaysAgo: 142,
    keys: [
      {
        name: 'production backend',
        scopes: ['read', 'write'],
        createdDaysAgo: 140,
        traffic: {
          perDay: 90,
          errorRate: 0.012,
          serverErrorShare: 0.35,
          rateLimitedRate: 0.004,
          latencyBaseMs: 38,
          latencyJitterMs: 55,
          endpoints: [
            { method: 'POST', path: '/v1/charges' },
            { method: 'GET', path: '/v1/charges/{id}' },
            { method: 'POST', path: '/v1/refunds' },
            { method: 'GET', path: '/v1/payouts' },
          ],
        },
      },
      {
        name: 'mobile app',
        scopes: ['read'],
        createdDaysAgo: 95,
        rate_limit: 60,
        window_seconds: 60,
        traffic: {
          perDay: 45,
          errorRate: 0.03,
          serverErrorShare: 0.2,
          rateLimitedRate: 0.02,
          latencyBaseMs: 52,
          latencyJitterMs: 80,
          endpoints: [
            { method: 'GET', path: '/v1/charges' },
            { method: 'GET', path: '/v1/payment-methods' },
          ],
        },
      },
      {
        name: 'old vendor integration',
        scopes: ['read', 'write'],
        createdDaysAgo: 130,
        revokedDaysAgo: 21,
        traffic: {
          perDay: 12,
          errorRate: 0.08,
          serverErrorShare: 0.3,
          rateLimitedRate: 0.01,
          latencyBaseMs: 70,
          latencyJitterMs: 90,
          endpoints: [
            { method: 'POST', path: '/v1/charges' },
            { method: 'GET', path: '/v1/charges/{id}' },
          ],
        },
      },
    ],
  },
  {
    name: 'Search API',
    description: 'Full-text product and content search with typo tolerance.',
    upstream_url: 'https://search.svc.acme.dev',
    default_rate_limit: 300,
    default_window_seconds: 60,
    createdDaysAgo: 201,
    keys: [
      {
        name: 'storefront web',
        scopes: ['read'],
        createdDaysAgo: 198,
        traffic: {
          perDay: 110,
          errorRate: 0.015,
          serverErrorShare: 0.25,
          rateLimitedRate: 0.008,
          latencyBaseMs: 24,
          latencyJitterMs: 35,
          endpoints: [
            { method: 'GET', path: '/v1/search' },
            { method: 'GET', path: '/v1/suggest' },
          ],
        },
      },
      {
        name: 'analytics batch',
        scopes: ['read'],
        createdDaysAgo: 120,
        rate_limit: 1200,
        window_seconds: 3600,
        traffic: {
          perDay: 25,
          errorRate: 0.01,
          serverErrorShare: 0.4,
          rateLimitedRate: 0.002,
          latencyBaseMs: 60,
          latencyJitterMs: 100,
          endpoints: [
            { method: 'POST', path: '/v1/search/batch' },
            { method: 'GET', path: '/v1/index/stats' },
          ],
        },
      },
    ],
  },
  {
    name: 'Notifications',
    description: 'Transactional email, SMS, and push delivery.',
    upstream_url: null,
    default_rate_limit: 60,
    default_window_seconds: 60,
    createdDaysAgo: 88,
    keys: [
      {
        name: 'lifecycle emails',
        scopes: ['write'],
        createdDaysAgo: 85,
        traffic: {
          perDay: 32,
          errorRate: 0.025,
          serverErrorShare: 0.5,
          rateLimitedRate: 0.006,
          latencyBaseMs: 95,
          latencyJitterMs: 120,
          endpoints: [
            { method: 'POST', path: '/v1/messages/email' },
            { method: 'POST', path: '/v1/messages/push' },
            { method: 'GET', path: '/v1/messages/{id}/status' },
          ],
        },
      },
      {
        name: 'ops alerts',
        scopes: ['write'],
        createdDaysAgo: 80,
        revokedDaysAgo: 9,
        traffic: {
          perDay: 8,
          errorRate: 0.05,
          serverErrorShare: 0.6,
          rateLimitedRate: 0.0,
          latencyBaseMs: 88,
          latencyJitterMs: 100,
          endpoints: [
            { method: 'POST', path: '/v1/messages/sms' },
            { method: 'POST', path: '/v1/messages/push' },
          ],
        },
      },
    ],
  },
  {
    name: 'Geo Lookup',
    description: 'IP geolocation and address normalization for checkout.',
    upstream_url: null,
    default_rate_limit: 100,
    default_window_seconds: 60,
    createdDaysAgo: 61,
    keys: [
      {
        name: 'checkout service',
        scopes: ['read'],
        createdDaysAgo: 60,
        traffic: {
          perDay: 40,
          errorRate: 0.008,
          serverErrorShare: 0.2,
          rateLimitedRate: 0.003,
          latencyBaseMs: 18,
          latencyJitterMs: 22,
          endpoints: [
            { method: 'GET', path: '/v1/geoip/{ip}' },
            { method: 'POST', path: '/v1/addresses/normalize' },
          ],
        },
      },
    ],
  },
  {
    name: 'ML Inference',
    description: 'Recommendation and ranking model serving (GPU-backed).',
    upstream_url: 'https://ml-gateway.internal.acme.dev',
    default_rate_limit: 30,
    default_window_seconds: 60,
    createdDaysAgo: 34,
    keys: [
      {
        name: 'recsys worker',
        scopes: ['read', 'write'],
        createdDaysAgo: 33,
        traffic: {
          perDay: 22,
          errorRate: 0.04,
          serverErrorShare: 0.65,
          rateLimitedRate: 0.03,
          latencyBaseMs: 380,
          latencyJitterMs: 420,
          endpoints: [
            { method: 'POST', path: '/v1/predict/recommendations' },
            { method: 'POST', path: '/v1/predict/ranking' },
          ],
        },
      },
      {
        name: 'experiments',
        scopes: ['read'],
        createdDaysAgo: 12,
        traffic: {
          perDay: 6,
          errorRate: 0.06,
          serverErrorShare: 0.5,
          rateLimitedRate: 0.05,
          latencyBaseMs: 410,
          latencyJitterMs: 500,
          endpoints: [{ method: 'POST', path: '/v1/predict/recommendations' }],
        },
      },
    ],
  },
  {
    name: 'Legacy Billing',
    description: 'Deprecated — invoices are migrating to Payments Service.',
    upstream_url: 'https://billing-legacy.internal.acme.dev',
    default_rate_limit: 20,
    default_window_seconds: 60,
    createdDaysAgo: 412,
    keys: [
      {
        name: 'cron exporter',
        scopes: ['read'],
        createdDaysAgo: 400,
        traffic: {
          perDay: 5,
          errorRate: 0.15,
          serverErrorShare: 0.7,
          rateLimitedRate: 0.0,
          latencyBaseMs: 140,
          latencyJitterMs: 260,
          endpoints: [
            { method: 'GET', path: '/v1/invoices' },
            { method: 'GET', path: '/v1/invoices/{id}/pdf' },
          ],
        },
      },
    ],
  },
];

const SEED_HISTORY_DAYS = 30;

function maskedDisplay(prefix: string, last4: string): string {
  return `dg_live_${prefix}…${last4}`;
}

function seedKeyEvents(key: KeyRecord): void {
  const now = Date.now();
  const createdMs = Date.parse(key.created_at);
  const windowStart = Math.max(createdMs, now - SEED_HISTORY_DAYS * DAY_MS);
  const windowEnd = key.revoked_at ? Date.parse(key.revoked_at) : now;
  if (windowEnd <= windowStart) return;

  const days = (windowEnd - windowStart) / DAY_MS;
  for (let day = 0; day < days; day++) {
    const dayStart = windowStart + day * DAY_MS;
    const dayEnd = Math.min(dayStart + DAY_MS, windowEnd);
    const count = Math.round(key.traffic.perDay * (0.65 + rand() * 0.7));
    for (let i = 0; i < count; i++) {
      const ts = dayStart + rand() * (dayEnd - dayStart);
      events.push(makeEvent(key, ts));
    }
  }
}

function seed(): void {
  for (const apiSpec of SEED_APIS) {
    const api: ApiRecord = {
      id: nextApiId++,
      name: apiSpec.name,
      slug: slugify(apiSpec.name),
      description: apiSpec.description,
      upstream_url: apiSpec.upstream_url,
      default_rate_limit: apiSpec.default_rate_limit,
      default_window_seconds: apiSpec.default_window_seconds,
      created_at: daysAgoIso(apiSpec.createdDaysAgo),
    };
    apis.push(api);

    for (const keySpec of apiSpec.keys) {
      const prefix = randHex(8);
      const key: KeyRecord = {
        id: nextKeyId++,
        api_id: api.id,
        name: keySpec.name,
        prefix,
        masked: maskedDisplay(prefix, randHex(4)),
        scopes: keySpec.scopes,
        active: keySpec.revokedDaysAgo === undefined,
        rate_limit: keySpec.rate_limit ?? null,
        window_seconds: keySpec.window_seconds ?? null,
        created_at: daysAgoIso(keySpec.createdDaysAgo),
        last_used_at: null,
        revoked_at:
          keySpec.revokedDaysAgo === undefined
            ? null
            : daysAgoIso(keySpec.revokedDaysAgo),
        traffic: keySpec.traffic,
      };
      keys.push(key);
      seedKeyEvents(key);
    }
  }

  // Assign ids in timestamp order so `ORDER BY ts DESC, id DESC` stays stable.
  events.sort((a, b) => a.ts - b.ts);
  for (const ev of events) {
    ev.id = nextEventId++;
  }

  // Derive last_used_at from the seeded traffic.
  for (const key of keys) {
    let latest = 0;
    for (const ev of events) {
      if (ev.key_id === key.id && ev.ts > latest) latest = ev.ts;
    }
    key.last_used_at = latest ? new Date(latest).toISOString() : null;
  }
}

seed();

// ----- background traffic simulator -----

let simulatorStarted = false;

/** Start appending live traffic so analytics/logs move while the demo is open. */
export function ensureSimulator(): void {
  if (simulatorStarted || typeof window === 'undefined') return;
  simulatorStarted = true;
  window.setInterval(() => {
    const active = keys.filter((k) => k.active);
    if (active.length === 0) return;
    const burst = 1 + Math.floor(rand() * 3);
    for (let i = 0; i < burst; i++) {
      appendLiveEvent(pick(active));
    }
  }, 4000);
}

// ----- shared helpers -----

function slugify(name: string): string {
  const base = name
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
  return base || 'api';
}

function uniqueSlug(name: string): string {
  const base = slugify(name);
  let candidate = base;
  let n = 2;
  while (apis.some((a) => a.slug === candidate)) {
    candidate = `${base}-${n}`;
    n += 1;
  }
  return candidate;
}

function requireApi(apiId: number): ApiRecord {
  const api = apis.find((a) => a.id === apiId);
  if (!api) {
    throw new DemoError(404, 'API not found.');
  }
  return api;
}

function toApi(record: ApiRecord): Api {
  return {
    id: record.id,
    name: record.name,
    slug: record.slug,
    description: record.description,
    upstream_url: record.upstream_url,
    default_rate_limit: record.default_rate_limit,
    default_window_seconds: record.default_window_seconds,
    key_count: keys.filter((k) => k.api_id === record.id).length,
    created_at: record.created_at,
  };
}

function toKeyMeta(record: KeyRecord): KeyMeta {
  return {
    id: record.id,
    name: record.name,
    prefix: record.prefix,
    masked: record.masked,
    scopes: [...record.scopes],
    active: record.active,
    rate_limit: record.rate_limit,
    window_seconds: record.window_seconds,
    created_at: record.created_at,
    last_used_at: record.last_used_at,
    revoked_at: record.revoked_at,
  };
}

/** Nearest-rank percentile over a sorted array (mirrors backend analytics). */
function percentile(sortedValues: number[], pct: number): number {
  if (sortedValues.length === 0) return 0;
  if (sortedValues.length === 1) return sortedValues[0];
  const rank = Math.ceil((pct / 100) * sortedValues.length);
  return sortedValues[Math.min(Math.max(rank, 1), sortedValues.length) - 1];
}

// ===== Auth =====

export function register(payload: RegisterRequest): User {
  currentUser = {
    id: nextUserId++,
    email: payload.email || 'demo@devgate.dev',
    created_at: nowIso(),
  };
  return { ...currentUser };
}

export function login(payload: LoginRequest): Token {
  // Demo mode: any credentials work.
  if (payload.email) {
    currentUser = { ...currentUser, email: payload.email };
  }
  return {
    access_token: `demo-${randHex(24)}`,
    token_type: 'bearer',
    expires_in: 86400,
  };
}

export function me(): User {
  return { ...currentUser };
}

// ===== APIs / services =====

export function listApis(): Api[] {
  return [...apis]
    .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))
    .map(toApi);
}

export function createApi(payload: CreateApiRequest): Api {
  const record: ApiRecord = {
    id: nextApiId++,
    name: payload.name,
    slug: uniqueSlug(payload.name),
    description: payload.description ?? null,
    upstream_url: payload.upstream_url ?? null,
    default_rate_limit: payload.default_rate_limit ?? 60,
    default_window_seconds: payload.default_window_seconds ?? 60,
    created_at: nowIso(),
  };
  apis.push(record);
  return toApi(record);
}

export function getApi(apiId: number): Api {
  return toApi(requireApi(apiId));
}

export function updateApi(apiId: number, payload: UpdateApiRequest): Api {
  const record = requireApi(apiId);
  if (payload.name !== undefined) record.name = payload.name;
  if (payload.description !== undefined) record.description = payload.description;
  if (payload.upstream_url !== undefined) record.upstream_url = payload.upstream_url;
  if (payload.default_rate_limit !== undefined) {
    record.default_rate_limit = payload.default_rate_limit;
  }
  if (payload.default_window_seconds !== undefined) {
    record.default_window_seconds = payload.default_window_seconds;
  }
  return toApi(record);
}

export function deleteApi(apiId: number): void {
  requireApi(apiId);
  for (let i = apis.length - 1; i >= 0; i--) {
    if (apis[i].id === apiId) apis.splice(i, 1);
  }
  for (let i = keys.length - 1; i >= 0; i--) {
    if (keys[i].api_id === apiId) keys.splice(i, 1);
  }
  for (let i = events.length - 1; i >= 0; i--) {
    if (events[i].api_id === apiId) events.splice(i, 1);
  }
}

// ===== Keys =====

export function listKeys(apiId: number): KeyMeta[] {
  requireApi(apiId);
  return keys.filter((k) => k.api_id === apiId).map(toKeyMeta);
}

export function createKey(apiId: number, payload: CreateKeyRequest): KeyCreated {
  requireApi(apiId);
  const prefix = randHex(8);
  const secret = randHex(24);
  const record: KeyRecord = {
    id: nextKeyId++,
    api_id: apiId,
    name: payload.name,
    prefix,
    masked: maskedDisplay(prefix, secret.slice(-4)),
    scopes: payload.scopes && payload.scopes.length > 0 ? [...payload.scopes] : ['read'],
    active: true,
    rate_limit: payload.rate_limit ?? null,
    window_seconds: payload.window_seconds ?? null,
    created_at: nowIso(),
    last_used_at: null,
    revoked_at: null,
    traffic: DEFAULT_TRAFFIC,
  };
  keys.push(record);
  return {
    id: record.id,
    name: record.name,
    prefix: record.prefix,
    plaintext_key: `dg_live_${prefix}_${secret}`,
    scopes: [...record.scopes],
    active: true,
    created_at: record.created_at,
  };
}

export function revokeKey(keyId: number): KeyRevoked {
  const record = keys.find((k) => k.id === keyId);
  if (!record) {
    throw new DemoError(404, 'Key not found.');
  }
  if (record.active) {
    record.active = false;
    record.revoked_at = nowIso();
  }
  return {
    id: record.id,
    active: false,
    revoked_at: record.revoked_at ?? nowIso(),
  };
}

// ===== Analytics & logs =====

function round(value: number, places: number): number {
  const factor = 10 ** places;
  return Math.round(value * factor) / factor;
}

export function analytics(apiId: number, query: AnalyticsQuery): Analytics {
  requireApi(apiId);
  const sinceMs = query.since ? Date.parse(query.since) : null;
  const untilMs = query.until ? Date.parse(query.until) : null;

  const selected = events.filter(
    (ev) =>
      ev.api_id === apiId &&
      (sinceMs === null || Number.isNaN(sinceMs) || ev.ts >= sinceMs) &&
      (untilMs === null || Number.isNaN(untilMs) || ev.ts <= untilMs),
  );

  const total = selected.length;
  const latencies = selected.map((ev) => ev.latency_ms).sort((a, b) => a - b);
  const errorCount = selected.filter((ev) => ev.status >= 400).length;

  const byStatus = { '2xx': 0, '4xx': 0, '5xx': 0 };
  for (const ev of selected) {
    if (ev.status >= 200 && ev.status < 300) byStatus['2xx'] += 1;
    else if (ev.status >= 400 && ev.status < 500) byStatus['4xx'] += 1;
    else if (ev.status >= 500) byStatus['5xx'] += 1;
  }

  const result: Analytics = {
    total_requests: total,
    error_count: errorCount,
    error_rate: total ? round(errorCount / total, 6) : 0,
    p50_latency_ms: round(percentile(latencies, 50), 3),
    p95_latency_ms: round(percentile(latencies, 95), 3),
    by_status: byStatus,
  };

  if (query.group_by === 'key') {
    const perKey = new Map<number, EventRecord[]>();
    for (const ev of selected) {
      const bucket = perKey.get(ev.key_id);
      if (bucket) bucket.push(ev);
      else perKey.set(ev.key_id, [ev]);
    }
    const byKey: AnalyticsByKey[] = [...perKey.entries()]
      .sort(([a], [b]) => a - b)
      .map(([keyId, evs]) => {
        const lats = evs.map((ev) => ev.latency_ms).sort((a, b) => a - b);
        const errs = evs.filter((ev) => ev.status >= 400).length;
        return {
          key_id: keyId,
          prefix: keys.find((k) => k.id === keyId)?.prefix ?? '',
          requests: evs.length,
          error_rate: round(errs / evs.length, 6),
          p95_latency_ms: round(percentile(lats, 95), 3),
        };
      });
    result.by_key = byKey;
  }

  return result;
}

export function logs(apiId: number, query: LogsQuery): LogPage {
  requireApi(apiId);
  const limit = Math.min(Math.max(query.limit ?? 50, 1), 500);
  const offset = Math.max(query.offset ?? 0, 0);

  const filtered = events
    .filter(
      (ev) =>
        ev.api_id === apiId &&
        (query.key_id === undefined || ev.key_id === query.key_id) &&
        (query.status === undefined || ev.status === query.status),
    )
    .sort((a, b) => b.ts - a.ts || b.id - a.id);

  const items: LogItem[] = filtered.slice(offset, offset + limit).map((ev) => ({
    id: ev.id,
    key_id: ev.key_id,
    key_prefix: keys.find((k) => k.id === ev.key_id)?.prefix ?? '',
    endpoint: ev.endpoint,
    method: ev.method,
    status: ev.status,
    latency_ms: ev.latency_ms,
    rate_limited: ev.rate_limited,
    ts: new Date(ev.ts).toISOString(),
  }));

  return { items, total: filtered.length, limit, offset };
}

// ===== Health =====

export function health(): Health {
  return { status: 'ok', db: true, redis: true };
}
