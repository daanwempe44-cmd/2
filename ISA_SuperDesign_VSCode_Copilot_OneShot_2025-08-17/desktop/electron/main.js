const { app, BrowserWindow } = require('electron');
const { spawn } = require('child_process');
const path = require('path');
let apiProc = null;

function startApi() {
  const isWin = process.platform === 'win32';
  const root = app.isPackaged ? process.resourcesPath : path.resolve(__dirname, '../..');
  const script = isWin ? path.join(root, 'scripts', 'win', 'start_api.bat')
                       : path.join(root, 'scripts', 'mac', 'start_api.sh');
  const cmd = isWin ? 'cmd.exe' : 'bash';
  const args = isWin ? ['/c', script] : [script];
  apiProc = spawn(cmd, args, { cwd: root });
  apiProc.stdout && apiProc.stdout.on('data', d => console.log('[API]', d.toString()));
  apiProc.stderr && apiProc.stderr.on('data', d => console.error('[API]', d.toString()));
}

function createWindow() {
  const win = new BrowserWindow({
    width: 1200, height: 800,
    webPreferences: { nodeIntegration: false, contextIsolation: true }
  });
  win.loadURL('http://127.0.0.1:8787/ui/users');
}

app.whenReady().then(() => { startApi(); setTimeout(createWindow, 1800); });
app.on('before-quit', () => { if (apiProc) try { apiProc.kill(); } catch (e) {} });
