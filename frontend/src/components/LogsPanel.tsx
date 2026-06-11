import { useCallback, useEffect, useState } from 'react';
import * as api from '../api/client';
import { ApiError } from '../api/client';
import type { LogPage } from '../api/types';

const PAGE_SIZE = 50;

function formatTs(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString();
}

function statusClass(status: number): string {
  if (status >= 500) return 'status-5xx';
  if (status >= 400) return 'status-4xx';
  if (status >= 200 && status < 300) return 'status-2xx';
  return '';
}

export default function LogsPanel({ apiId }: { apiId: number }) {
  const [page, setPage] = useState<LogPage | null>(null);
  const [offset, setOffset] = useState(0);
  const [statusFilter, setStatusFilter] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const status = statusFilter.trim() === '' ? undefined : Number(statusFilter);
      const result = await api.getLogs(apiId, {
        limit: PAGE_SIZE,
        offset,
        status: Number.isFinite(status) ? status : undefined,
      });
      setPage(result);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to load logs.');
    } finally {
      setLoading(false);
    }
  }, [apiId, offset, statusFilter]);

  useEffect(() => {
    void load();
  }, [load]);

  const total = page?.total ?? 0;
  const start = total === 0 ? 0 : offset + 1;
  const end = Math.min(offset + PAGE_SIZE, total);
  const canPrev = offset > 0;
  const canNext = offset + PAGE_SIZE < total;

  return (
    <div className="panel">
      <div className="panel-head">
        <h2 className="panel-title">Request logs</h2>
        <div className="logs-filter">
          <label className="field field-inline">
            <span className="field-label">Status</span>
            <select
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setOffset(0);
              }}
            >
              <option value="">All</option>
              <option value="200">200</option>
              <option value="401">401</option>
              <option value="403">403</option>
              <option value="429">429</option>
              <option value="500">500</option>
            </select>
          </label>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => load()}>
            Refresh
          </button>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      {loading ? (
        <div className="empty">
          <div className="spinner" aria-label="Loading" />
        </div>
      ) : !page || page.items.length === 0 ? (
        <div className="card empty-card">
          <p className="muted">No request logs in this view yet.</p>
        </div>
      ) : (
        <>
          <div className="table-wrap">
            <table className="table table-compact">
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Key</th>
                  <th>Method</th>
                  <th>Endpoint</th>
                  <th className="num">Status</th>
                  <th className="num">Latency</th>
                  <th>Limited</th>
                </tr>
              </thead>
              <tbody>
                {page.items.map((item) => (
                  <tr key={item.id}>
                    <td className="muted nowrap">{formatTs(item.ts)}</td>
                    <td>
                      <code className="masked">{item.key_prefix}</code>
                    </td>
                    <td>
                      <span className="method">{item.method}</span>
                    </td>
                    <td className="endpoint">
                      <code>{item.endpoint}</code>
                    </td>
                    <td className="num">
                      <span className={`status ${statusClass(item.status)}`}>
                        {item.status}
                      </span>
                    </td>
                    <td className="num">{item.latency_ms} ms</td>
                    <td>
                      {item.rate_limited ? (
                        <span className="chip chip-danger">429</span>
                      ) : (
                        <span className="muted">—</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="pager">
            <span className="muted">
              {start}–{end} of {total.toLocaleString()}
            </span>
            <div className="pager-buttons">
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                disabled={!canPrev}
                onClick={() => setOffset((o) => Math.max(0, o - PAGE_SIZE))}
              >
                ← Prev
              </button>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                disabled={!canNext}
                onClick={() => setOffset((o) => o + PAGE_SIZE)}
              >
                Next →
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
