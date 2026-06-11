// Demo-mode request router.
//
// When the app is built with VITE_DEMO=1 the API client sends every request
// here instead of `fetch`. Each management endpoint is matched by method +
// path and served from the in-memory store with a little simulated latency,
// so the whole app runs statically (e.g. on GitHub Pages) with no backend.

import type {
  AnalyticsQuery,
  CreateApiRequest,
  CreateKeyRequest,
  LoginRequest,
  LogsQuery,
  RegisterRequest,
  UpdateApiRequest,
} from '../api/types';
import * as store from './store';

export { DemoError } from './store';

/** True when the bundle was built for static demo deployment. */
export const IS_DEMO: boolean = import.meta.env.VITE_DEMO === '1';

/** Mirrors the client's private RequestOptions (structurally compatible). */
export interface DemoRequestOptions {
  method?: string;
  body?: unknown;
  auth?: boolean;
  query?: Record<string, string | number | boolean | undefined>;
  signal?: AbortSignal;
}

const MIN_LATENCY_MS = 150;
const MAX_LATENCY_MS = 300;

function simulateLatency(): Promise<void> {
  const ms = MIN_LATENCY_MS + Math.random() * (MAX_LATENCY_MS - MIN_LATENCY_MS);
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function asNumber(value: string | number | boolean | undefined): number | undefined {
  if (value === undefined || value === '') return undefined;
  const n = Number(value);
  return Number.isFinite(n) ? n : undefined;
}

function asString(value: string | number | boolean | undefined): string | undefined {
  return value === undefined ? undefined : String(value);
}

/** Demo stand-in for the fetch path of `request<T>` in the API client. */
export async function demoRequest<T>(
  path: string,
  opts: DemoRequestOptions = {},
): Promise<T> {
  store.ensureSimulator();
  await simulateLatency();
  return route(path, opts) as T;
}

function route(path: string, opts: DemoRequestOptions): unknown {
  const method = (opts.method ?? 'GET').toUpperCase();
  const clean = path.startsWith('/') ? path : `/${path}`;
  const query = opts.query ?? {};

  // ----- auth -----
  if (clean === '/api/auth/register' && method === 'POST') {
    return store.register(opts.body as RegisterRequest);
  }
  if (clean === '/api/auth/login' && method === 'POST') {
    return store.login(opts.body as LoginRequest);
  }
  if (clean === '/api/auth/me' && method === 'GET') {
    return store.me();
  }

  // ----- health -----
  if (clean === '/api/health' && method === 'GET') {
    return store.health();
  }

  // ----- apis collection -----
  if (clean === '/api/apis') {
    if (method === 'GET') return store.listApis();
    if (method === 'POST') return store.createApi(opts.body as CreateApiRequest);
  }

  // ----- single api + sub-resources -----
  const apiMatch = /^\/api\/apis\/(\d+)(?:\/(keys|analytics|logs))?$/.exec(clean);
  if (apiMatch) {
    const apiId = Number(apiMatch[1]);
    const sub = apiMatch[2];

    if (sub === undefined) {
      if (method === 'GET') return store.getApi(apiId);
      if (method === 'PATCH') {
        return store.updateApi(apiId, opts.body as UpdateApiRequest);
      }
      if (method === 'DELETE') {
        store.deleteApi(apiId);
        return undefined;
      }
    }
    if (sub === 'keys') {
      if (method === 'GET') return store.listKeys(apiId);
      if (method === 'POST') {
        return store.createKey(apiId, opts.body as CreateKeyRequest);
      }
    }
    if (sub === 'analytics' && method === 'GET') {
      const analyticsQuery: AnalyticsQuery = {
        since: asString(query.since),
        until: asString(query.until),
        group_by: asString(query.group_by) as AnalyticsQuery['group_by'],
      };
      return store.analytics(apiId, analyticsQuery);
    }
    if (sub === 'logs' && method === 'GET') {
      const logsQuery: LogsQuery = {
        limit: asNumber(query.limit),
        offset: asNumber(query.offset),
        key_id: asNumber(query.key_id),
        status: asNumber(query.status),
      };
      return store.logs(apiId, logsQuery);
    }
  }

  // ----- key revocation -----
  const keyMatch = /^\/api\/keys\/(\d+)\/revoke$/.exec(clean);
  if (keyMatch && method === 'POST') {
    return store.revokeKey(Number(keyMatch[1]));
  }

  throw new store.DemoError(404, `No demo handler for ${method} ${clean}`);
}
