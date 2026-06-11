import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import Nav from '../components/Nav';
import * as api from '../api/client';
import { ApiError } from '../api/client';
import type { Api } from '../api/types';

export default function ApisPage() {
  const [apis, setApis] = useState<Api[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  // create form state
  const [showForm, setShowForm] = useState(false);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [upstreamUrl, setUpstreamUrl] = useState('');
  const [rateLimit, setRateLimit] = useState('60');
  const [windowSeconds, setWindowSeconds] = useState('60');
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const data = await api.listApis();
      setApis(data);
    } catch (err) {
      setLoadError(err instanceof ApiError ? err.detail : 'Failed to load APIs.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  function resetForm() {
    setName('');
    setDescription('');
    setUpstreamUrl('');
    setRateLimit('60');
    setWindowSeconds('60');
    setFormError(null);
  }

  async function handleCreate(e: FormEvent) {
    e.preventDefault();
    setFormError(null);

    const rl = Number(rateLimit);
    const win = Number(windowSeconds);
    if (!name.trim()) {
      setFormError('Name is required.');
      return;
    }
    if (!Number.isFinite(rl) || rl < 1) {
      setFormError('Rate limit must be a positive number.');
      return;
    }
    if (!Number.isFinite(win) || win < 1) {
      setFormError('Window must be a positive number of seconds.');
      return;
    }

    setSubmitting(true);
    try {
      const created = await api.createApi({
        name: name.trim(),
        description: description.trim() || undefined,
        upstream_url: upstreamUrl.trim() || undefined,
        default_rate_limit: rl,
        default_window_seconds: win,
      });
      setApis((prev) => [created, ...prev]);
      resetForm();
      setShowForm(false);
    } catch (err) {
      if (err instanceof ApiError) {
        setFormError(
          err.status === 409
            ? 'You already have an API with a conflicting slug.'
            : err.detail,
        );
      } else {
        setFormError('Failed to create API.');
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="page">
      <Nav />
      <main className="container">
        <div className="page-head">
          <div>
            <h1 className="page-title">Your APIs</h1>
            <p className="page-sub">
              Register services, issue keys, and watch traffic flow through the gateway.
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
            {showForm ? 'Cancel' : '+ Register API'}
          </button>
        </div>

        {showForm && (
          <form onSubmit={handleCreate} className="card create-form">
            <h2 className="card-title">Register a new API</h2>
            {formError && <div className="alert alert-error">{formError}</div>}

            <div className="form-grid">
              <label className="field">
                <span className="field-label">Name</span>
                <input
                  type="text"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Payments Service"
                />
                <span className="field-hint">A URL-safe slug is generated automatically.</span>
              </label>

              <label className="field">
                <span className="field-label">Upstream URL (optional)</span>
                <input
                  type="url"
                  value={upstreamUrl}
                  onChange={(e) => setUpstreamUrl(e.target.value)}
                  placeholder="https://api.internal.example.com"
                />
                <span className="field-hint">Leave blank to echo requests.</span>
              </label>

              <label className="field field-full">
                <span className="field-label">Description (optional)</span>
                <input
                  type="text"
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="What does this service do?"
                />
              </label>

              <label className="field">
                <span className="field-label">Default rate limit</span>
                <input
                  type="number"
                  min={1}
                  value={rateLimit}
                  onChange={(e) => setRateLimit(e.target.value)}
                />
                <span className="field-hint">Requests per window.</span>
              </label>

              <label className="field">
                <span className="field-label">Window (seconds)</span>
                <input
                  type="number"
                  min={1}
                  value={windowSeconds}
                  onChange={(e) => setWindowSeconds(e.target.value)}
                />
              </label>
            </div>

            <div className="form-actions">
              <button type="submit" className="btn btn-primary" disabled={submitting}>
                {submitting ? 'Creating…' : 'Register API'}
              </button>
            </div>
          </form>
        )}

        {loadError && <div className="alert alert-error">{loadError}</div>}

        {loading ? (
          <div className="empty">
            <div className="spinner" aria-label="Loading" />
          </div>
        ) : apis.length === 0 ? (
          <div className="card empty-card">
            <h2 className="card-title">No APIs yet</h2>
            <p className="muted">
              Register your first API to start issuing keys and tracking usage.
            </p>
          </div>
        ) : (
          <div className="api-grid">
            {apis.map((a) => (
              <Link to={`/apis/${a.id}`} key={a.id} className="api-card">
                <div className="api-card-head">
                  <h3 className="api-card-name">{a.name}</h3>
                  <code className="slug">/{a.slug}</code>
                </div>
                {a.description ? (
                  <p className="api-card-desc">{a.description}</p>
                ) : (
                  <p className="api-card-desc muted">No description</p>
                )}
                <div className="api-card-meta">
                  <span className="chip">
                    {a.key_count} {a.key_count === 1 ? 'key' : 'keys'}
                  </span>
                  <span className="chip">
                    {a.default_rate_limit}/{a.default_window_seconds}s
                  </span>
                  {a.upstream_url && <span className="chip chip-muted">proxied</span>}
                </div>
              </Link>
            ))}
          </div>
        )}
      </main>
    </div>
  );
}
