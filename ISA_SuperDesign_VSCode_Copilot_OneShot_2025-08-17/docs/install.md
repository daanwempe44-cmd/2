# Installation (macOS)

## Prereqs
- macOS 14+ (Apple Silicon)
- Xcode CLT: `xcode-select --install`
- Homebrew (optional)
- Python 3.11+
- Node 20+ and npm

## Steps
```bash
make setup      # creates .venv + installs Python deps
make test       # runs unit + smoke tests
make run        # starts API at http://127.0.0.1:8787
```

## Desktop App (DMG)
```bash
cd desktop/electron
npm install
npx electron-builder --mac dmg
open dist/*.dmg
```


## Universal (arm64+x64) build
```bash
cd desktop/electron
npm install
npx electron-builder --mac universal
open dist/*.dmg
```
