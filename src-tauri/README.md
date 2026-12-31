# ULTRON desktop shell (Tauri 2) — scaffold only

This folder wraps the React frontend (`../frontend`) as a Windows desktop app.
**It has NOT been built or tested yet** — the machine that created it had no
Rust toolchain. The web version (`frontend` + `backend`) is the tested path.

## What you need on Windows to build the .exe

1. **Rust** — install from https://rustup.rs (stable, MSVC toolchain).
2. **Microsoft C++ Build Tools** — "Desktop development with C++" workload
   (Visual Studio Installer). Tauri needs the MSVC linker + Windows SDK.
3. **WebView2** — already on Windows 10/11 in almost all cases.
4. Node.js (for the frontend build) — you already need it for the web version.
5. Tauri CLI: `cargo install tauri-cli --version "^2"` (or `npm i -D @tauri-apps/cli`).

Check prerequisites: https://v2.tauri.app/start/prerequisites/

## Icons (required before bundling)

`tauri.conf.json` expects icon files in `icons/` that do not exist yet.
Generate them from the ULTRON logo:

```powershell
# from the ULTRON root, with a 1024x1024 PNG logo:
cargo tauri icon path\to\ultron-logo.png
```

That creates `icons/32x32.png`, `128x128.png`, `128x128@2x.png`,
`icon.icns` and `icon.ico`. A starter SVG logo is at `frontend/public/ultron.svg`
— export it to a 1024×1024 PNG first (any image editor / online converter).

## Build / run

```powershell
# dev window (starts the Vite dev server on http://localhost:5173):
cargo tauri dev

# release installer (.msi / NSIS .exe under src-tauri\target\release\bundle\):
cargo tauri build
```

## Important

- The desktop app still needs the **Python backend running separately**
  (`backend` on http://127.0.0.1:8000). Auto-starting the backend from the
  desktop shell is not built yet.
- `beforeDevCommand` / `beforeBuildCommand` run the frontend via
  `npm --prefix ../frontend ...`, so run `npm install` in `frontend` first.
