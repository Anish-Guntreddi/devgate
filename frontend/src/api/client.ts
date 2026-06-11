// Typed fetch client for the DevGate management API.
//
// Reads import.meta.env.VITE_API_URL (default http://localhost:8000), attaches a
// Bearer token when present, and exposes one typed function per endpoint in the
// architect API contract. All non-2xx responses raise a typed `ApiError`.

import { demoRequest, DemoError, IS_DEMO } from '../demo';
import type {
  Analytics,
  AnalyticsQuery,
  Api,
  CreateApiRequest,
  CreateKeyRequest,
  Health,
  KeyCreated,
  KeyMeta,
  KeyRevoked,
  LogPage,
  LogsQuery,
  LoginRequest,
  RegisterRequest,
  Token,
  UpdateApiRequest,
  User,
} from './types';

export const API_BASE_URL: string =
  import.meta.env.VITE_API_URL ?? 'http://localhost:8000';

/** Error thrown for any non-2xx API response (or network failure). */
export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;
  readonly body: unknown;

  constructor(status: number, detail: string, body: unknown) {
    super(detail);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
    this.body = body;
  }
}

// ----- token storage hook -----
// AuthContext registers a getter so the client can attach the Bearer token
// without importing React state directly (keeps the client framework-agnostic).
let tokenGetter: () => string | null = () => null;

export function setTokenGetter(getter: () => string | null): void {
  tokenGetter = getter;
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  auth?: boolean;
  query?: Record<string, string | number | boolean | undefined>;
  signal?: AbortSignal;
}

function buildUrl(
  path: string,
  query?: RequestOptions['query'],
): string {
  const url = new URL(
    path.startsWith('/') ? path.slice(1) : path,
    API_BASE_URL.endsWith('/') ? API_BASE_URL : `${API_BASE_URL}/`,
  );
  if (query) {
    for (const [key, value] of Object.entries(query)) {
      if (value !== undefined && value !== '') {
        url.searchParams.set(key, String(value));
      }
    }
  }
  return url.toString();
}

async function request<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  // Demo mode (VITE_DEMO=1): serve every request from the in-memory fake
  // backend so the app runs as a static deployment with no API server.
  if (IS_DEMO) {
    try {
      return await demoRequest<T>(path, opts);
    } catch (err) {
      if (err instanceof DemoError) {
        throw new ApiError(err.status, err.detail, err.body);
      }
      throw err;
    }
  }

  const { method = 'GET', body, auth = true, query, signal } = opts;

  const headers: Record<string, string> = {};
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  if (auth) {
    const token = tokenGetter();
    if (token) {
      headers['Authorization'] = `Bearer ${token}`;
    }
  }

  let res: Response;
  try {
    res = await fetch(buildUrl(path, query), {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw err;
    }
    throw new ApiError(
      0,
      'Network error: could not reach the DevGate API.',
      err,
    );
  }

  if (res.status === 204) {
    return undefined as T;
  }

  const text = await res.text();
  let parsed: unknown = undefined;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = text;
    }
  }

  if (!res.ok) {
    const detail = extractDetail(parsed, res.status, res.statusText);
    throw new ApiError(res.status, detail, parsed);
  }

  return parsed as T;
}

function extractDetail(body: unknown, status: number, statusText: string): string {
  if (body && typeof body === 'object' && 'detail' in body) {
    const detail = (body as { detail: unknown }).detail;
    if (typeof detail === 'string') return detail;
    // FastAPI 422 returns an array of validation errors.
    if (Array.isArray(detail)) {
      const msgs = detail
        .map((d) =>
          d && typeof d === 'object' && 'msg' in d
            ? String((d as { msg: unknown }).msg)
            : String(d),
        )
        .filter(Boolean);
      if (msgs.length) return msgs.join('; ');
    }
  }
  return statusText || `Request failed with status ${status}`;
}

// ===== Auth =====

export function register(payload: RegisterRequest): Promise<User> {
  return request<User>('/api/auth/register', {
    method: 'POST',
    body: payload,
    auth: false,
  });
}

export function login(payload: LoginRequest): Promise<Token> {
  return request<Token>('/api/auth/login', {
    method: 'POST',
    body: payload,
    auth: false,
  });
}

export function me(): Promise<User> {
  return request<User>('/api/auth/me');
}

// ===== APIs / services =====

export function listApis(): Promise<Api[]> {
  return request<Api[]>('/api/apis');
}

export function createApi(payload: CreateApiRequest): Promise<Api> {
  return request<Api>('/api/apis', { method: 'POST', body: payload });
}

export function getApi(apiId: number): Promise<Api> {
  return request<Api>(`/api/apis/${apiId}`);
}

export function updateApi(apiId: number, payload: UpdateApiRequest): Promise<Api> {
  return request<Api>(`/api/apis/${apiId}`, { method: 'PATCH', body: payload });
}

export function deleteApi(apiId: number): Promise<void> {
  return request<void>(`/api/apis/${apiId}`, { method: 'DELETE' });
}

// ===== Keys =====

export function listKeys(apiId: number): Promise<KeyMeta[]> {
  return request<KeyMeta[]>(`/api/apis/${apiId}/keys`);
}

export function createKey(
  apiId: number,
  payload: CreateKeyRequest,
): Promise<KeyCreated> {
  return request<KeyCreated>(`/api/apis/${apiId}/keys`, {
    method: 'POST',
    body: payload,
  });
}

export function revokeKey(keyId: number): Promise<KeyRevoked> {
  return request<KeyRevoked>(`/api/keys/${keyId}/revoke`, { method: 'POST' });
}

// ===== Analytics & logs =====

export function getAnalytics(
  apiId: number,
  query: AnalyticsQuery = {},
): Promise<Analytics> {
  return request<Analytics>(`/api/apis/${apiId}/analytics`, {
    query: {
      since: query.since,
      until: query.until,
      group_by: query.group_by,
    },
  });
}

export function getLogs(apiId: number, query: LogsQuery = {}): Promise<LogPage> {
  return request<LogPage>(`/api/apis/${apiId}/logs`, {
    query: {
      limit: query.limit,
      offset: query.offset,
      key_id: query.key_id,
      status: query.status,
    },
  });
}

// ===== Health =====

export function health(): Promise<Health> {
  return request<Health>('/api/health', { auth: false });
}
