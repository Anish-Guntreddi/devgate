import { useCallback, useEffect, useState } from 'react';
import * as api from '../api/client';
import { ApiError } from '../api/client';
import type { Analytics } from '../api/types';

type RangePreset = '1h' | '24h' | '7d' | '30d';

const PRESETS: { id: RangePreset; label: string; ms: number }[] = [
  { id: '1h', label: 'Last hour', ms: 60 * 60 * 1000 },
  { id: '24h', label: 'Last 24h', ms: 24 * 60 * 60 * 1000 },
  { id: '7d', label: 'Last 7 days', ms: 7 * 24 * 60 * 60 * 1000 },
  { id: '30d', label: 'Last 30 days', ms: 30 * 24 * 60 * 60 * 1000 },
];

function pct(value: number): string {
  return `${(value * 100).toFixed(1)}%`;
}

function ms(value: number): string {
  return `${value.toFixed(0)} ms`;
}

export default function AnalyticsPanel({ apiId }: { apiId: number }) {
  const [range, setRange] = useState<RangePreset>('24h');
  const [data, setData] = useState<Analytics | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    const preset = PRESETS.find((p) => p.id === range)!;
    const since = new Date(Date.now() - preset.ms).toISOString();
    try {
      const result = await api.getAnalytics(apiId, {
        since,
        group_by: 'key',
      });
      setData(result);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to load analytics.');
    } finally {
      setLoading(false);
    }
  }, [apiId, range]);

  useEffect(() => {
    void load();
  }, [load]);

  const byStatus = data?.by_status;
  const statusTotal = byStatus
    ? byStatus['2xx'] + byStatus['4xx'] + byStatus['5xx']
    : 0;

  return (
    <div className="panel">
      <div className="panel-head">
        <h2 className="panel-title">Usage analytics</h2>
        <div className="range-tabs">
          {PRESETS.map((p) => (
            <button
              key={p.id}
              type="button"
              className={`range-tab ${range === p.id ? 'active' : ''}`}
              onClick={() => setRange(p.id)}
            >
              {p.label}
            </button>
          ))}
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      {loading ? (
        <div className="empty">
          <div className="spinner" aria-label="Loading" />
        </div>
      ) : !data ? null : (
        <>
          <div className="stat-grid">
            <div className="stat-card">
              <span className="stat-label">Total requests</span>
              <span className="stat-value">{data.total_requests.toLocaleString()}</span>
            </div>
            <div className="stat-card">
              <span className="stat-label">Error rate</span>
              <span
                className={`stat-value ${data.error_rate > 0.05 ? 'stat-bad' : 'stat-good'}`}
              >
                {pct(data.error_rate)}
              </span>
              <span className="stat-sub">{data.error_count.toLocaleString()} errors</span>
            </div>
            <div className="stat-card">
              <span className="stat-label">p50 latency</span>
              <span className="stat-value">{ms(data.p50_latency_ms)}</span>
            </div>
            <div className="stat-card">
              <span className="stat-label">p95 latency</span>
              <span className="stat-value">{ms(data.p95_latency_ms)}</span>
            </div>
          </div>

          {byStatus && (
            <div className="card">
              <h3 className="card-title">Requests by status class</h3>
              <div className="bars">
                <StatusBar
                  label="2xx"
                  className="bar-2xx"
                  count={byStatus['2xx']}
                  total={statusTotal}
                />
                <StatusBar
                  label="4xx"
                  className="bar-4xx"
                  count={byStatus['4xx']}
                  total={statusTotal}
                />
                <StatusBar
                  label="5xx"
                  className="bar-5xx"
                  count={byStatus['5xx']}
                  total={statusTotal}
                />
              </div>
            </div>
          )}

          {data.by_key && data.by_key.length > 0 && (
            <div className="card">
              <h3 className="card-title">By key</h3>
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Key prefix</th>
                      <th className="num">Requests</th>
                      <th className="num">Error rate</th>
                      <th className="num">p95 latency</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.by_key.map((row) => (
                      <tr key={row.key_id}>
                        <td>
                          <code className="masked">{row.prefix}</code>
                        </td>
                        <td className="num">{row.requests.toLocaleString()}</td>
                        <td className="num">
                          <span className={row.error_rate > 0.05 ? 'stat-bad' : ''}>
                            {pct(row.error_rate)}
                          </span>
                        </td>
                        <td className="num">{ms(row.p95_latency_ms)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {data.total_requests === 0 && (
            <div className="card empty-card">
              <p className="muted">
                No requests recorded in this window yet. Make a gateway call with one of
                your keys to populate analytics.
              </p>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function StatusBar({
  label,
  className,
  count,
  total,
}: {
  label: string;
  className: string;
  count: number;
  total: number;
}) {
  const widthPct = total > 0 ? (count / total) * 100 : 0;
  return (
    <div className="bar-row">
      <span className="bar-label">{label}</span>
      <div className="bar-track">
        <div
          className={`bar-fill ${className}`}
          style={{ width: `${widthPct}%` }}
          aria-hidden
        />
      </div>
      <span className="bar-value">
        {count.toLocaleString()} ({total > 0 ? widthPct.toFixed(0) : 0}%)
      </span>
    </div>
  );
}
