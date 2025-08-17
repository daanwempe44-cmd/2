const { app } = require('electron');
const { spawn } = require('child_process');
const path = require('path');
const isWin = process.platform === 'win32';
const root = (app && app.isPackaged) ? process.resourcesPath : path.resolve(__dirname, '../..');
const script = isWin ? path.join(root, 'scripts', 'win', 'start_api.bat') : path.join(root, 'scripts', 'mac', 'start_api.sh');
const cmd = isWin ? 'cmd.exe' : 'bash';
const args = isWin ? ['/c', script] : [script];
const proc = spawn(cmd, args, { stdio: 'inherit', cwd: root });
