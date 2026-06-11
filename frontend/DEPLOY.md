# DevGate Frontend — Build & Deploy

A static Vite SPA. The build output in `dist/` is plain HTML/CSS/JS and can be
served from any static host or CDN.

## Local

```bash
pnpm install
pnpm dev          # dev server on http://localhost:5173
pnpm build        # tsc -b && vite build -> dist/
pnpm preview      # serve the production build on http://localhost:4173
```

## Configuration

The only runtime config is the management API base URL, read at **build time**:

| Variable        | Default                 | Purpose                         |
| --------------- | ----------------------- | ------------------------------- |
| `VITE_API_URL`  | `http://localhost:8000` | DevGate backend / gateway host  |

Set it in a `.env` (see `.env.example`) or in your host's environment.

## Deploy to Vercel (recommended)

This is a single-page app; configure a catch-all rewrite so client-side routes
(`/apis`, `/apis/:id`, `/login`, ...) resolve to `index.html`.

1. Import the repo in Vercel and set the project root to
   `apps/DevGate/frontend`.
2. Framework preset: **Vite** (Build command `pnpm build`, output dir `dist`).
3. Add environment variable `VITE_API_URL` = your backend URL
   (e.g. `https://api.devgate.example.com`).
4. Add a rewrite so deep links work. Create `vercel.json` at the project root:

   ```json
   {
     "rewrites": [{ "source": "/(.*)", "destination": "/index.html" }]
   }
   ```

Equivalent on **Netlify** (`netlify.toml`):

```toml
[build]
  command = "pnpm build"
  publish = "dist"

[[redirects]]
  from = "/*"
  to = "/index.html"
  status = 200
```

## Deploy as a static bundle

```bash
pnpm build
# upload the contents of dist/ to S3 + CloudFront, nginx, Caddy, etc.
# Ensure unknown paths fall back to /index.html (SPA routing).
```
