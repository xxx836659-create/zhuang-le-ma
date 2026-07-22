const { app, BrowserWindow, dialog, ipcMain, shell } = require('electron');
const { spawn } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const crypto = require('node:crypto');
const { decorateScriptForInstallDirectory, normalizeInstallDirectory, normalizeInstallDirectoryStrategy } = require('./install-directory.cjs');

const jobs = new Map();

function createWindow() {
  const smokeMode = process.env.ELECTRON_SMOKE_TEST;
  const window = new BrowserWindow({
    width: 1240,
    height: 820,
    minWidth: 960,
    minHeight: 680,
    backgroundColor: '#f5f3ec',
    show: !smokeMode,
    titleBarStyle: process.platform === 'darwin' ? 'hiddenInset' : 'default',
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  window.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https:\/\//i.test(url)) void shell.openExternal(url);
    return { action: 'deny' };
  });
  const devUrl = process.env.VITE_DEV_SERVER_URL;
  if (devUrl) void window.loadURL(devUrl);
  else void window.loadFile(path.join(__dirname, '..', 'dist', 'index.html'));
  if (smokeMode) runRendererSmoke(window, smokeMode);
  return window;
}

function runRendererSmoke(window, mode) {
  let settled = false;
  const timeout = setTimeout(() => {
    if (settled) return;
    settled = true;
    console.error(JSON.stringify({ smoke: mode, ok: false, error: 'renderer smoke timeout' }));
    app.exit(1);
  }, 75_000);
  window.webContents.once('did-fail-load', (_event, code, description) => {
    if (settled) return;
    settled = true;
    clearTimeout(timeout);
    console.error(JSON.stringify({ smoke: mode, ok: false, error: `${code}: ${description}` }));
    app.exit(1);
  });
  window.webContents.once('did-finish-load', async () => {
    if (settled) return;
    try {
      const result = await window.webContents.executeJavaScript(`(async () => {
        const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
        const waitFor = async (selector, wait = 12000) => {
          const started = Date.now();
          while (Date.now() - started < wait) {
            const element = document.querySelector(selector);
            if (element) return element;
            await sleep(100);
          }
          throw new Error('等待元素超时：' + selector + '，页面文本：' + document.body.innerText.slice(0, 500));
        };
        if (${JSON.stringify(mode)} === 'admin') {
          await waitFor('.hero-card');
          const stats = [...document.querySelectorAll('.stat-card strong')].map((item) => item.textContent.trim());
          const nav = [...document.querySelectorAll('.nav-item')].find((item) => item.textContent.includes('安装方案'));
          if (!nav) throw new Error('找不到安装方案导航');
          nav.click();
          await waitFor('.data-table');
          const rows = document.querySelectorAll('.table-row:not(.table-head)').length;
          return { smoke: 'admin', ok: rows > 0 && stats.length === 4, planRows: rows, overviewStats: stats, title: document.title };
        }

        const input = await waitFor('input[aria-label="输入要安装的软件"]');
        const inputSetter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
        inputSetter.call(input, ${JSON.stringify(process.env.ELECTRON_SMOKE_QUERY || '我想装 MySQL')});
        input.dispatchEvent(new Event('input', { bubbles: true }));
        input.closest('form').querySelector('button').click();
        await waitFor('.configure-card');
        const select = await waitFor('#version');
        const versionStarted = Date.now();
        while (Date.now() - versionStarted < 15000) {
          const generateButton = document.querySelector('.primary-cta');
          if (select.options.length > 0 && select.value && generateButton && !generateButton.disabled) break;
          await sleep(100);
        }
        if (select.options.length === 0 || !select.value) throw new Error('版本列表没有准备完成');
        const options = select.options.length;
        if (options > 1) {
          const selectSetter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set;
          selectSetter.call(select, select.options[1].value);
          select.dispatchEvent(new Event('change', { bubbles: true }));
        }
        const chosenVersion = select.value;
        const generateButton = document.querySelector('.primary-cta');
        if (!generateButton || generateButton.disabled) throw new Error('生成安装方案按钮没有准备完成');
        generateButton.click();
        const markdown = await waitFor('.markdown-card', 60000);
        const expected = ['安装前确认','一键安装','运行说明','安装验证','执行后建议','常见问题'];
        const pageText = markdown.innerText;
        const headings = expected.filter((heading) => pageText.includes(heading));
        const codeBlocks = markdown.querySelectorAll('.code-block').length;
        const installButton = document.querySelector('.install-button');
        installButton?.click();
        const installLocation = await waitFor('.install-location');
        const locationButton = [...installLocation.querySelectorAll('button')].find((button) => button.textContent.includes('选择目录'));
        const confirmButton = document.querySelector('.danger-cta');
        if (!confirmButton) throw new Error('找不到安装确认按钮');
        confirmButton.click();
        await waitFor('.log-drawer');
        const runnerStarted = Date.now();
        let runner = null;
        while (Date.now() - runnerStarted < 10000) {
          const drawer = document.querySelector('.log-drawer');
          const drawerText = drawer?.innerText || '';
          if (drawerText.includes('安装完成') && drawerText.includes('MXIM_SMOKE_LOG_OK')) {
            runner = { ok: true, logReceived: true, drawerOpened: true };
            break;
          }
          if (document.body.innerText.includes('页面出了点状况')) throw new Error('日志抽屉触发了渲染错误兜底');
          await sleep(100);
        }
        if (!runner) throw new Error('日志抽屉执行器冒烟测试超时');
        return {
          smoke: 'desktop', ok: headings.length === expected.length && codeBlocks === 1 && Boolean(locationButton) && runner.ok,
          query: input.value, chosenVersion, versionOptions: options,
          headings, codeBlocks, installButton: installButton?.textContent.trim() || '', installLocation: Boolean(locationButton), runner, title: document.title,
        };
      })()`);
      clearTimeout(timeout);
      settled = true;
      console.log(JSON.stringify(result));
      app.exit(result.ok ? 0 : 1);
    } catch (error) {
      clearTimeout(timeout);
      settled = true;
      console.error(JSON.stringify({ smoke: mode, ok: false, error: error.message }));
      app.exit(1);
    }
  });
}

function platformName() {
  if (process.platform === 'win32') return 'windows';
  if (process.platform === 'darwin') return 'macos';
  return 'linux';
}

function assertSafeRequest(request) {
  if (!request || typeof request.script !== 'string' || !request.script.trim()) throw new Error('方案中没有可执行脚本');
  if (request.script.length > 100_000) throw new Error('脚本过长，已拒绝执行');
  const platform = platformName();
  if (platform === 'linux') throw new Error('Linux 暂只支持生成和复制方案，不支持桌面端一键执行');
  const expectedShell = platform === 'windows' ? 'powershell' : ['bash', 'sh'];
  if (Array.isArray(expectedShell) ? !expectedShell.includes(request.shell) : request.shell !== expectedShell) {
    throw new Error(`脚本类型 ${request.shell || '未知'} 与当前系统不匹配`);
  }
  const dangerous = [
    /rm\s+-rf\s+\/(?:\s|$)/i,
    /diskpart/i,
    /format(?:\.com)?\s+[a-z]:/i,
    /remove-item\s+['"]?[a-z]:\\.*-recurse/i,
    /(?:stop-computer|shutdown\s+\/[spr])/i,
    /reg\s+delete\s+HK(?:LM|CU)\\/i,
  ];
  if (dangerous.some((pattern) => pattern.test(request.script))) throw new Error('脚本包含高风险系统操作，已拒绝执行');
  const installDirectory = normalizeInstallDirectory(request.installDirectory, { forbiddenRoots: [process.env.SystemRoot] });
  const installDirectoryStrategy = normalizeInstallDirectoryStrategy(request.installDirectoryStrategy, installDirectory, platform);
  return { installDirectory, installDirectoryStrategy };
}

function emitLog(sender, jobId, stream, text) {
  if (!text) return;
  sender.send('installer:log', { jobId, stream, text: String(text), timestamp: Date.now() });
}

function writePowerShellFile(filePath, content) {
  fs.writeFileSync(filePath, `\uFEFF${String(content).replace(/^\uFEFF/, '')}`, 'utf8');
}

function createJobFiles(jobId, request, installDirectory, installDirectoryStrategy) {
  const directory = path.join(app.getPath('userData'), 'installer-jobs');
  fs.mkdirSync(directory, { recursive: true });
  const extension = platformName() === 'windows' ? 'ps1' : 'sh';
  const scriptPath = path.join(directory, `${jobId}.${extension}`);
  const logPath = path.join(directory, `${jobId}.log`);
  let script = request.script.replace(/^\uFEFF/, '');
  script = decorateScriptForInstallDirectory(script, platformName(), installDirectory, installDirectoryStrategy);
  if (platformName() === 'windows') {
    script = `[Console]::OutputEncoding = [Text.UTF8Encoding]::new()\n$OutputEncoding = [Text.UTF8Encoding]::new()\n${script}`;
  }
  if (platformName() === 'windows') writePowerShellFile(scriptPath, script);
  else fs.writeFileSync(scriptPath, script, { encoding: 'utf8', mode: 0o700 });
  return { scriptPath, logPath };
}

function tailFile(job, sender) {
  job.poller = setInterval(() => {
    try {
      if (!fs.existsSync(job.logPath)) return;
      const content = fs.readFileSync(job.logPath, 'utf8');
      if (content.length > job.logOffset) {
        emitLog(sender, job.id, 'stdout', content.slice(job.logOffset));
        job.logOffset = content.length;
      }
    } catch (error) {
      emitLog(sender, job.id, 'stderr', `读取提权日志失败：${error.message}\n`);
    }
  }, 350);
}

function finishJob(job, sender, code, signal = null) {
  if (job.poller) clearInterval(job.poller);
  if (job.logPath && fs.existsSync(job.logPath)) {
    const content = fs.readFileSync(job.logPath, 'utf8');
    if (content.length > job.logOffset) emitLog(sender, job.id, 'stdout', content.slice(job.logOffset));
  }
  jobs.delete(job.id);
  sender.send('installer:done', { jobId: job.id, code, signal, cancelled: Boolean(job.cancelled), elevated: job.elevated });
}

function runNormal(job, sender) {
  const command = platformName() === 'windows' ? 'powershell.exe' : '/bin/bash';
  const args = platformName() === 'windows'
    ? ['-NoLogo', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', job.scriptPath]
    : [job.scriptPath];
  const child = spawn(command, args, { cwd: os.homedir(), windowsHide: true, env: { ...process.env, FORCE_COLOR: '0' } });
  job.child = child;
  child.stdout.on('data', (chunk) => emitLog(sender, job.id, 'stdout', chunk));
  child.stderr.on('data', (chunk) => emitLog(sender, job.id, 'stderr', chunk));
  child.on('error', (error) => emitLog(sender, job.id, 'stderr', `${error.message}\n`));
  child.on('close', (code, signal) => finishJob(job, sender, code ?? 1, signal));
}

function runElevatedWindows(job, sender) {
  const directory = path.dirname(job.scriptPath);
  const elevatedScript = path.join(directory, `${job.id}.elevated.ps1`);
  const wrapper = path.join(directory, `${job.id}.wrapper.ps1`);
  const original = fs.readFileSync(job.scriptPath, 'utf8').replace(/^\uFEFF/, '');
  const escapedLog = job.logPath.replaceAll("'", "''");
  writePowerShellFile(elevatedScript, `Start-Transcript -Path '${escapedLog}' -Append\ntry {\n${original}\n} finally { Stop-Transcript }`);
  const escapedScript = elevatedScript.replaceAll("'", "''");
  writePowerShellFile(wrapper, `$process = Start-Process -FilePath 'powershell.exe' -ArgumentList @('-NoLogo','-NoProfile','-ExecutionPolicy','Bypass','-File','${escapedScript}') -Verb RunAs -Wait -PassThru\nexit $process.ExitCode`);
  emitLog(sender, job.id, 'system', '正在请求管理员权限，请在系统弹窗中确认…\n');
  tailFile(job, sender);
  const child = spawn('powershell.exe', ['-NoLogo', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', wrapper], { windowsHide: true });
  job.child = child;
  child.stderr.on('data', (chunk) => emitLog(sender, job.id, 'stderr', chunk));
  child.on('error', (error) => emitLog(sender, job.id, 'stderr', `${error.message}\n`));
  child.on('close', (code, signal) => finishJob(job, sender, code ?? 1, signal));
}

function shellQuote(value) {
  return `'${String(value).replaceAll("'", `'"'"'`)}'`;
}

function runElevatedMac(job, sender) {
  const original = fs.readFileSync(job.scriptPath, 'utf8');
  fs.writeFileSync(job.scriptPath, `exec > >(tee -a ${shellQuote(job.logPath)}) 2>&1\n${original}`, { encoding: 'utf8', mode: 0o700 });
  const shellCommand = `/bin/bash ${shellQuote(job.scriptPath)}`;
  const appleCommand = `do shell script ${JSON.stringify(shellCommand)} with administrator privileges`;
  emitLog(sender, job.id, 'system', '正在请求管理员权限，请在系统弹窗中确认…\n');
  tailFile(job, sender);
  const child = spawn('/usr/bin/osascript', ['-e', appleCommand]);
  job.child = child;
  child.stderr.on('data', (chunk) => emitLog(sender, job.id, 'stderr', chunk));
  child.on('error', (error) => emitLog(sender, job.id, 'stderr', `${error.message}\n`));
  child.on('close', (code, signal) => finishJob(job, sender, code ?? 1, signal));
}

ipcMain.handle('system:info', () => ({ platform: platformName(), architecture: process.arch, release: os.release(), appVersion: app.getVersion(), canExecute: ['win32', 'darwin'].includes(process.platform) }));

ipcMain.handle('installer:choose-directory', async (event) => {
  const parent = BrowserWindow.fromWebContents(event.sender);
  const options = {
    title: '选择软件安装目录',
    buttonLabel: '使用这个文件夹',
    properties: ['openDirectory', 'createDirectory', 'promptToCreate'],
  };
  const result = parent ? await dialog.showOpenDialog(parent, options) : await dialog.showOpenDialog(options);
  if (result.canceled || !result.filePaths[0]) return { canceled: true, path: null };
  const selected = normalizeInstallDirectory(result.filePaths[0], { forbiddenRoots: [process.env.SystemRoot] });
  return { canceled: false, path: selected };
});

ipcMain.handle('installer:run', (event, request) => {
  const effectiveRequest = process.env.ELECTRON_SMOKE_TEST === 'desktop'
    ? {
        ...request,
        script: platformName() === 'windows'
          ? "# 中文无副作用冒烟测试\nWrite-Output 'MXIM_SMOKE_LOG_OK'\nGet-Command powershell | Out-Null"
          : "# 中文无副作用冒烟测试\necho 'MXIM_SMOKE_LOG_OK'\ncommand -v bash >/dev/null",
        shell: platformName() === 'windows' ? 'powershell' : 'bash',
        displayName: '执行器冒烟测试',
        elevated: false,
        installDirectory: undefined,
      }
    : request;
  const { installDirectory, installDirectoryStrategy } = assertSafeRequest(effectiveRequest);
  const jobId = crypto.randomUUID();
  const files = createJobFiles(jobId, effectiveRequest, installDirectory, installDirectoryStrategy);
  const job = { id: jobId, ...files, installDirectory, installDirectoryStrategy, logOffset: 0, elevated: Boolean(effectiveRequest.elevated), cancelled: false, child: null, poller: null };
  jobs.set(jobId, job);
  emitLog(event.sender, jobId, 'system', `准备执行 ${effectiveRequest.displayName || '安装方案'}…\n`);
  if (installDirectory) emitLog(event.sender, jobId, 'system', `已选择安装目录：${installDirectory}\n安装完成后将核对目标目录中的关键文件。\n`);
  if (!job.elevated) runNormal(job, event.sender);
  else if (platformName() === 'windows') runElevatedWindows(job, event.sender);
  else runElevatedMac(job, event.sender);
  return { jobId, supportsCancel: !job.elevated };
});

ipcMain.handle('installer:cancel', (_event, jobId) => {
  const job = jobs.get(jobId);
  if (!job) return { cancelled: false };
  if (job.elevated) throw new Error('提权后的系统安装不能安全地强制终止，请等待当前步骤结束');
  job.cancelled = true;
  if (job.child && !job.child.killed) job.child.kill();
  return { cancelled: true };
});

app.whenReady().then(() => {
  createWindow();
  app.on('activate', () => { if (BrowserWindow.getAllWindows().length === 0) createWindow(); });
});
app.on('window-all-closed', () => { if (process.platform !== 'darwin') app.quit(); });
