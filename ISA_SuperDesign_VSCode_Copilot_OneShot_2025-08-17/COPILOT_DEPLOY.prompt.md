You are GitHub Copilot in VS Code on macOS. Execute the following end-to-end deployment plan EXACTLY, using the integrated terminal. Ask for confirmation ONLY if a step fails. After each step, print a short ✅ status line.

# Objectives
- Fully configure the workspace (Python + Node)
- Run tests and smoke checks
- Build macOS **universal** DMG
- Initialize + push to **GitHub** with CI
- Ensure VS Code extensions and settings are installed
- Output verification evidence (URLs, artifacts, versions)

# Environment
- Project root is the current workspace folder
- macOS 14+ Apple Silicon
- VS Code with Copilot + Copilot Chat

# Steps
1) Open an integrated terminal in the workspace root and run:
   ```bash
   bash scripts/all_in_one_setup.sh
   ```

   - If 'code' CLI is missing, print instruction: Cmd+Shift+P → “Shell Command: Install 'code' in PATH”.
   - If Homebrew is missing, skip brew steps (the script handles it).

2) Create GitHub repository and push (private by default). If user wants org/slug, set env vars first:
   ```bash
   export REPO_OWNER="<your_org_or_username>"
   export REPO_NAME="isa-superdesign"
   export REPO_VISIBILITY="private"
   export PUBLISH_GH=1
   bash scripts/all_in_one_setup.sh
   ```

3) Build DMG artifacts (already executed by step 1 with BUILD_DMG=1). Provide the local path:
   - `desktop/electron/dist/*.dmg`

4) Trigger CI and show artifacts:
   - After push, open the latest Actions run and confirm three artifacts exist:
     - `isa-<version>-macOS_arm64`
     - `isa-<version>-macOS_x64`
     - `isa-<version>-macOS_universal`

5) Show final verification:
   - Print `python3 --version`, `node -v`, `npm -v`
   - Curl health/version endpoints while API is running:
     ```bash
     curl -s http://127.0.0.1:8787/health
     curl -s http://127.0.0.1:8787/version
     ```

6) If any step fails, perform root-cause analysis and retry with a corrected command. Do NOT skip tests.

# Notes
- Do NOT place secrets in the repo. Use `.env` based on `.env.example` locally.
- If Gatekeeper warns about the app, user can right-click → Open. Code signing is out of scope unless configured.
