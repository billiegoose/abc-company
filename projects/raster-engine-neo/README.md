# Raster Engine Neo

A framework-free TypeScript single-page application using Bun and Tailwind CSS.

```sh
bun install
bun run dev
```

Open the local URL printed by Bun (normally `http://localhost:3000`). Development uses Bun's native HTML imports and hot reload.

- `bun run typecheck` — check TypeScript types.
- `bun run build` — bundle the SPA into `dist/` for static hosting. Configure the host to fall back to `index.html` for client-side routes.
- `bun run start` — serve the application with Bun in production mode.

No Node.js, Vite, UI framework, or separate CSS compiler is required.
