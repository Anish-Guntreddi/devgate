import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import Nav from '../components/Nav';
import KeysPanel from '../components/KeysPanel';
import AnalyticsPanel from '../components/AnalyticsPanel';
import LogsPanel from '../components/LogsPanel';
import * as api from '../api/client';
import { API_BASE_URL, ApiError } from '../api/client';
import type { Api } from '../api/types';

type Tab = 'keys' | 'analytics' | 'logs';

export default function ApiDetailPage() {
  const { id } = useParams<{ id: string }>();
  const apiId = Number(id);
  const navigate = useNavigate();

  const [apiObj, setApiObj] = useState<Api | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>('keys');

  // edit form
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [upstreamUrl, setUpstreamUrl] = useState('');
  const [rateLimit, setRateLimit] = useState('');
  const [windowSeconds, setWindowSeconds] = useState('');
  const [saving, setSaving] = useState(false);
  const [editError, setEditError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!Number.isFinite(apiId)) {
      setError('Invalid API id.');
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const data = await api.getApi(apiId);
      setApiObj(data);
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        setError('This API does not exist or you do not have access to it.');
      } else {
        setError(err instanceof ApiError ? err.detail : 'Failed to load API.');
      }
    } finally {
      setLoading(false);
    }
  }, [apiId]);

  useEffect(() => {
    void load();
  }, [load]);

  function openEdit() {
    if (!apiObj) return;
    setName(apiObj.name);
    setDescription(apiObj.description ?? '');
    setUpstreamUrl(apiObj.upstream_url ?? '');
    setRateLimit(String(apiObj.default_rate_limit));
    setWindowSeconds(String(apiObj.default_window_seconds));
    setEditError(null);
    setEditing(true);
  }

  async function handleSave(e: FormEvent) {
    e.preventDefault();
    setEditError(null);

    const rl = Number(rateLimit);
    const win = Number(windowSeconds);
    if (!name.trim()) {
      setEditError('Name is required.');
      return;
    }
    if (!Number.isFinite(rl) || rl < 1 || !Number.isFinite(win) || win < 1) {
      setEditError('Rate limit and window must be positive numbers.');
      return;
    }

    setSaving(true);
    try {
      const updated = await api.updateApi(apiId, {
        name: name.trim(),
        description: description.trim() === '' ? null : description.trim(),
        upstream_url: upstreamUrl.trim() === '' ? null : upstreamUrl.trim(),
        default_rate_limit: rl,
        default_window_seconds: win,
      });
      setApiObj(updated);
      setEditing(false);
    } catch (err) {
      setEditError(err instanceof ApiError ? err.detail : 'Failed to save changes.');
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete() {
    if (!apiObj) return;
    const ok = window.confirm(
      `Delete "${apiObj.name}"?\n\nThis cascade-deactivates all of its keys and cannot be undone.`,
    );
    if (!ok) return;
    try {
      await api.deleteApi(apiId);
      navigate('/apis', { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Failed to delete API.');
    }
  }

  return (
    <div className="page">
      <Nav />
      <main className="container">
        <nav className="breadcrumb">
          <Link to="/apis">APIs</Link>
          <span className="sep">/</span>
          <span>{apiObj?.name ?? '…'}</span>
        </nav>

        {loading ? (
          <div className="empty">
            <div className="spinner" aria-label="Loading" />
          </div>
        ) : error ? (
          <div className="card empty-card">
            <div className="alert alert-error">{error}</div>
            <Link to="/apis" className="btn btn-secondary">
              ← Back to APIs
            </Link>
          </div>
        ) : apiObj ? (
          <>
            <div className="page-head">
              <div>
                <h1 className="page-title">{apiObj.name}</h1>
                <div className="detail-meta">
                  <code className="slug">/gw/{apiObj.slug}/…</code>
                  <span className="chip">
                    {apiObj.default_rate_limit}/{apiObj.default_window_seconds}s default
                  </span>
                  <span className="chip">
                    {apiObj.key_count} {apiObj.key_count === 1 ? 'key' : 'keys'}
                  </span>
                </div>
                {apiObj.description && (
                  <p className="page-sub">{apiObj.description}</p>
                )}
              </div>
              <div className="head-actions">
                <button type="button" className="btn btn-secondary" onClick={openEdit}>
                  Edit
                </button>
                <button type="button" className="btn btn-danger" onClick={handleDelete}>
                  Delete
                </button>
              </div>
            </div>

            <div className="gateway-hint card">
              <span className="muted">Gateway endpoint</span>
              <code className="gw-url">
                {API_BASE_URL}/gw/{apiObj.slug}/&lt;path&gt;
              </code>
              <span className="muted">
                Authenticate with <code>Authorization: Bearer dg_live_…</code> or{' '}
                <code>X-API-Key</code>.
              </span>
            </div>

            {editing && (
              <form onSubmit={handleSave} className="card create-form">
                <h2 className="card-title">Edit API</h2>
                {editError && <div className="alert alert-error">{editError}</div>}
                <div className="form-grid">
                  <label className="field">
                    <span className="field-label">Name</span>
                    <input
                      type="text"
                      required
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                    />
                  </label>
                  <label className="field">
                    <span className="field-label">Upstream URL</span>
                    <input
                      type="url"
                      value={upstreamUrl}
                      onChange={(e) => setUpstreamUrl(e.target.value)}
                      placeholder="https://…"
                    />
                  </label>
                  <label className="field field-full">
                    <span className="field-label">Description</span>
                    <input
                      type="text"
                      value={description}
                      onChange={(e) => setDescription(e.target.value)}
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
                  <button
                    type="button"
                    className="btn btn-ghost"
                    onClick={() => setEditing(false)}
                  >
                    Cancel
                  </button>
                  <button type="submit" className="btn btn-primary" disabled={saving}>
                    {saving ? 'Saving…' : 'Save changes'}
                  </button>
                </div>
              </form>
            )}

            <div className="tabs">
              <button
                type="button"
                className={`tab ${tab === 'keys' ? 'active' : ''}`}
                onClick={() => setTab('keys')}
              >
                Keys
              </button>
              <button
                type="button"
                className={`tab ${tab === 'analytics' ? 'active' : ''}`}
                onClick={() => setTab('analytics')}
              >
                Analytics
              </button>
              <button
                type="button"
                className={`tab ${tab === 'logs' ? 'active' : ''}`}
                onClick={() => setTab('logs')}
              >
                Logs
              </button>
            </div>

            <div className="tab-body">
              {tab === 'keys' && <KeysPanel api={apiObj} />}
              {tab === 'analytics' && <AnalyticsPanel apiId={apiObj.id} />}
              {tab === 'logs' && <LogsPanel apiId={apiObj.id} />}
            </div>
          </>
        ) : null}
      </main>
    </div>
  );
}
