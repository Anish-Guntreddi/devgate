import { useState } from 'react';

/** Slim dismissible banner shown only in demo mode. */
export default function DemoBanner() {
  const [dismissed, setDismissed] = useState(false);

  if (dismissed) return null;

  return (
    <div className="demo-banner" role="status">
      <span>Demo mode — in-browser data, resets on refresh.</span>
      <button
        type="button"
        className="demo-banner-close"
        aria-label="Dismiss demo banner"
        onClick={() => setDismissed(true)}
      >
        ×
      </button>
    </div>
  );
}
