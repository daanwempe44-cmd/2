# ISA SuperDesign — Turn‑Key Package

**What you get**
- Python API (FastAPI) with health/version endpoints
- Electron desktop wrapper (DMG-ready)
- One-command setup, run, test via `make`
- Seeded `artifacts/` + temp files to avoid first‑run errors

**Run**
```bash
make setup
make test
make run
```

**Build macOS DMG**
```bash
cd desktop/electron
npm install
npx electron-builder --mac dmg
```

**Configuration**
Copy `.env.example` to `.env` and fill API keys if you want LLM features.
