// TypeScript interfaces mirroring every response shape in the DevGate API contract.

/** Authenticated user account. */
export interface User {
  id: number;
  email: string;
  created_at: string; // iso8601
}

/** JWT access token returned by /api/auth/login. */
export interface Token {
  access_token: string;
  token_type: 'bearer';
  expires_in: number; // seconds
}

/** A registered API/service owned by a user. */
export interface Api {
  id: number;
  name: string;
  slug: string;
  description: string | null;
  upstream_url: string | null;
  default_rate_limit: number;
  default_window_seconds: number;
  key_count: number;
  created_at: string; // iso8601
}

/** Allowed scope values for API keys. */
export type Scope = 'read' | 'write' | string;

/** Key metadata as returned by list endpoints (NEVER the secret). */
export interface KeyMeta {
  id: number;
  name: string;
  prefix: string;
  masked: string; // e.g. "dg_live_abcd…(last4)"
  scopes: Scope[];
  active: boolean;
  rate_limit?: number | null;
  window_seconds?: number | null;
  created_at: string; // iso8601
  last_used_at: string | null; // iso8601
  revoked_at: string | null; // iso8601
}

/** Response from key creation — includes the plaintext secret EXACTLY ONCE. */
export interface KeyCreated {
  id: number;
  name: string;
  prefix: string;
  plaintext_key: string; // "dg_live_<prefix>_<secret>" — shown once
  scopes: Scope[];
  active: true;
  created_at: string; // iso8601
}

/** Result of revoking a key. */
export interface KeyRevoked {
  id: number;
  active: false;
  revoked_at: string; // iso8601
}

/** Per-key analytics breakdown row. */
export interface AnalyticsByKey {
  key_id: number;
  prefix: string;
  requests: number;
  error_rate: number;
  p95_latency_ms: number;
}

/** Status-class breakdown of requests. */
export interface AnalyticsByStatus {
  '2xx': number;
  '4xx': number;
  '5xx': number;
}

/** Aggregate analytics for an API across its keys. */
export interface Analytics {
  total_requests: number;
  error_count: number;
  error_rate: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  by_status: AnalyticsByStatus;
  by_key?: AnalyticsByKey[];
}

/** A single recorded request log (usage_event). */
export interface LogItem {
  id: number;
  key_id: number;
  key_prefix: string;
  endpoint: string;
  method: string;
  status: number;
  latency_ms: number;
  rate_limited: boolean;
  ts: string; // iso8601
}

/** Paginated page of request logs. */
export interface LogPage {
  items: LogItem[];
  total: number;
  limit: number;
  offset: number;
}

/** Health/readiness report. */
export interface Health {
  status: string;
  db: boolean;
  redis: boolean;
}

// ----- Request payload shapes -----

export interface RegisterRequest {
  email: string;
  password: string;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface CreateApiRequest {
  name: string;
  description?: string;
  upstream_url?: string;
  default_rate_limit?: number;
  default_window_seconds?: number;
}

export interface UpdateApiRequest {
  name?: string;
  description?: string | null;
  upstream_url?: string | null;
  default_rate_limit?: number;
  default_window_seconds?: number;
}

export interface CreateKeyRequest {
  name: string;
  scopes?: Scope[];
  rate_limit?: number | null;
  window_seconds?: number | null;
}

export interface AnalyticsQuery {
  since?: string; // iso8601
  until?: string; // iso8601
  group_by?: 'key' | 'status' | 'none';
}

export interface LogsQuery {
  limit?: number;
  offset?: number;
  key_id?: number;
  status?: number;
}
