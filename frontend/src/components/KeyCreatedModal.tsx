import { useEffect, useState } from 'react';
import type { KeyCreated } from '../api/types';

interface Props {
  keyResult: KeyCreated;
  onClose: () => void;
}

/**
 * One-time plaintext display of a freshly generated API key.
 * The secret is shown EXACTLY ONCE and never retrievable again.
 */
export default function KeyCreatedModal({ keyResult, onClose }: Props) {
  const [copied, setCopied] = useState(false);
  const [acknowledged, setAcknowledged] = useState(false);

  // Close on Escape.
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') onClose();
    }
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(keyResult.plaintext_key);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // Clipboard API may be unavailable (insecure context). Select-to-copy fallback:
      setCopied(false);
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="key-modal-title">
      <div className="modal">
        <div className="modal-icon">🔑</div>
        <h2 id="key-modal-title" className="modal-title">
          API key created
        </h2>

        <div className="alert alert-warning">
          <strong>Copy this key now.</strong> For your security, the full secret is
          shown <em>only once</em> and cannot be retrieved again. If you lose it,
          revoke this key and generate a new one.
        </div>

        <div className="key-display">
          <code className="key-secret" data-testid="plaintext-key">
            {keyResult.plaintext_key}
          </code>
          <button type="button" className="btn btn-secondary" onClick={handleCopy}>
            {copied ? 'Copied ✓' : 'Copy'}
          </button>
        </div>

        <dl className="key-summary">
          <div>
            <dt>Name</dt>
            <dd>{keyResult.name}</dd>
          </div>
          <div>
            <dt>Prefix</dt>
            <dd>
              <code>{keyResult.prefix}</code>
            </dd>
          </div>
          <div>
            <dt>Scopes</dt>
            <dd>{keyResult.scopes.join(', ') || 'read'}</dd>
          </div>
        </dl>

        <label className="ack">
          <input
            type="checkbox"
            checked={acknowledged}
            onChange={(e) => setAcknowledged(e.target.checked)}
          />
          <span>I have copied my key and stored it somewhere safe.</span>
        </label>

        <div className="modal-actions">
          <button
            type="button"
            className="btn btn-primary"
            onClick={onClose}
            disabled={!acknowledged}
          >
            Done
          </button>
        </div>
      </div>
    </div>
  );
}
