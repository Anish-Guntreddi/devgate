import { useCallback, useEffect, useState, type FormEvent } from 'react';
import * as api from '../api/client';
import { ApiError } from '../api/client';
import type { Api, KeyCreated, KeyMeta, Scope } from '../api/types';
import KeyCreatedModal from './KeyCreatedModal';

const ALL_SCOPES: Scope[] = ['read', 'write'];

function formatDate(iso: string | null): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString();
}

export default function KeysPanel({ api: parentApi }: { api: Api }) {
  const apiId = parentApi.id;
  const [keys, setKeys] = useState<KeyMeta[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  // generate form
  const [showForm, setShowForm] = useState(false);
  const [name, setName] = useState('');
  const [scopes, setScopes] = useState<Scope[]>(['read']);
  const [overrideLimit, setOverrideLimit] = useState(false);
  const [rateLimit, setRateLimit] = useState('');
  const [windowSeconds, setWindowSeconds] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  // created secret modal
  const [created, setCreated] = useState<KeyCreated | null>(null);

  // revoke state
  const [revokingId, setRevokingId] = useState<number | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      setKeys(await api.listKeys(apiId));
    } catch (err) {
      setLoadError(err instanceof ApiError ? err.detail : 'Failed to load keys.');
    } finally {
      setLoading(false);
    }
  }, [apiId]);

  useEffect(() => {
    void load();
  }, [load]);

  function toggleScope(scope: Scope) {
    setScopes((prev) =>
      prev.includes(scope) ? prev.filter((s) => s !== scope) : [...prev, scope],
    );
  }

  function resetForm() {
    setName('');
    setScopes(['read']);
    setOverrideLimit(false);
    setRateLimit('');
    setWindowSeconds('');
    setFormError(null);
  }

  async function handleGenerate(e: FormEvent) {
    e.preventDefault();
    setFormError(null);

    if (!name.trim()) {
      setFormError('Key name is required.');
      return;
    }
    if (scopes.length === 0) {
      setFormError('Select at least one scope.');
      return;
    }

    let rl: number | null | undefined = undefined;
    let win: number | null | undefined = undefined;
    if (overrideLimit) {
      rl = rateLimit.trim() === '' ? null : Number(rateLimit);
      win = windowSeconds.trim() === '' ? null : Number(windowSeconds);
      if (rl !== null && (!Number.isFinite(rl) || rl < 1)) {
        setFormError('Rate limit override must be a positive number.');
        return;
      }
      if (win !== null && (!Number.isFinite(win) || win < 1)) {
        setFormError('Window override must be a positive number.');
        return;
      }
    }

    setSubmitting(true);
    try {
      const result = await api.createKey(apiId, {
        name: name.trim(),
        scopes,
        rate_limit: rl,
        window_seconds: win,
      });
      setCreated(result);
      resetForm();
      setShowForm(false);
      await load();
    } catch (err) {
      setFormError(err instanceof ApiError ? err.detail : 'Failed to generate key.');
    } finally {
      setSubmitting(false);
    }
  }

  async function handleRevoke(key: KeyMeta) {
    const ok = window.confirm(
      `Revoke key "${key.name}" (${key.masked})?\n\nThis takes effect immediately on the next gateway call and cannot be undone.`,
    );
    if (!ok) return;

    setRevokingId(key.id);
    try {
      await api.revokeKey(key.id);
      await load();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        // Already revoked — just refresh.
        await load();
      } else {
        setLoadError(err instanceof ApiError ? err.detail : 'Failed to revoke key.');
      }
    } finally {
      setRevokingId(null);
    }
  }

  return (
    <div className="panel">
      <div className="panel-head">
        <div>
          <h2 className="panel-title">API keys</h2>
          <p className="muted">
            Secrets are hashed at rest — only a masked prefix is shown after creation.
          </p>
        </div>
        <button
          type="button"
          className="btn btn-primary"
          onClick={() => {
            setShowForm((v) => !v);
            setFormError(null);
          }}
        >
          {showForm ? 'Cancel' : '+ Generate key'}
        </button>
      </div>

      {showForm && (
        <form onSubmit={handleGenerate} className="card create-form">
          {formError && <div className="alert alert-error">{formError}</div>}
          <div className="form-grid">
            <label className="field field-full">
              <span className="field-label">Key name</span>
              <input
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Production server"
              />
            </label>

            <div className="field field-full">
              <span className="field-label">Scopes</span>
              <div className="scope-row">
                {ALL_SCOPES.map((s) => (
                  <label key={s} className="scope-chip">
                    <input
                      type="checkbox"
                      checked={scopes.includes(s)}
                      onChange={() => toggleScope(s)}
                    />
                    <span>{s}</span>
                  </label>
                ))}
              </div>
            </div>

            <label className="field field-full ack">
              <input
                type="checkbox"
                checked={overrideLimit}
                onChange={(e) => setOverrideLimit(e.target.checked)}
              />
              <span>
                Override the API default rate limit (
                {parentApi.default_rate_limit}/{parentApi.default_window_seconds}s)
                for this key
              </span>
            </label>

            {overrideLimit && (
              <>
                <label className="field">
                  <span className="field-label">Rate limit</span>
                  <input
                    type="number"
                    min={1}
                    value={rateLimit}
                    onChange={(e) => setRateLimit(e.target.value)}
                    placeholder="inherit"
                  />
                </label>
                <label className="field">
                  <span className="field-label">Window (seconds)</span>
                  <input
                    type="number"
                    min={1}
                    value={windowSeconds}
                    onChange={(e) => setWindowSeconds(e.target.value)}
                    placeholder="inherit"
                  />
                </label>
              </>
            )}
          </div>
          <div className="form-actions">
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? 'Generating…' : 'Generate key'}
            </button>
          </div>
        </form>
      )}

      {loadError && <div className="alert alert-error">{loadError}</div>}

      {loading ? (
        <div className="empty">
          <div className="spinner" aria-label="Loading" />
        </div>
      ) : keys.length === 0 ? (
        <div className="card empty-card">
          <p className="muted">No keys yet. Generate one to authenticate gateway calls.</p>
        </div>
      ) : (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Key</th>
                <th>Scopes</th>
                <th>Limit</th>
                <th>Status</th>
                <th>Last used</th>
                <th>Created</th>
                <th aria-label="actions" />
              </tr>
            </thead>
            <tbody>
              {keys.map((k) => (
                <tr key={k.id} className={k.active ? '' : 'row-muted'}>
                  <td>{k.name}</td>
                  <td>
                    <code className="masked">{k.masked}</code>
                  </td>
                  <td>
                    {k.scopes.map((s) => (
                      <span key={s} className="chip chip-sm">
                        {s}
                      </span>
                    ))}
                  </td>
                  <td>
                    {k.rate_limit != null
                      ? `${k.rate_limit}/${k.window_seconds ?? parentApi.default_window_seconds}s`
                      : 'default'}
                  </td>
                  <td>
                    {k.active ? (
                      <span className="status status-ok">Active</span>
                    ) : (
                      <span className="status status-revoked">Revoked</span>
                    )}
                  </td>
                  <td className="muted nowrap">{formatDate(k.last_used_at)}</td>
                  <td className="muted nowrap">{formatDate(k.created_at)}</td>
                  <td className="td-actions">
                    {k.active && (
                      <button
                        type="button"
                        className="btn btn-danger btn-sm"
                        onClick={() => handleRevoke(k)}
                        disabled={revokingId === k.id}
                      >
                        {revokingId === k.id ? 'Revoking…' : 'Revoke'}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {created && (
        <KeyCreatedModal keyResult={created} onClose={() => setCreated(null)} />
      )}
    </div>
  );
}
