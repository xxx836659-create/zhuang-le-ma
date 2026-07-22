const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const test = require('node:test');

const { decorateScriptForInstallDirectory, normalizeInstallDirectory, normalizeInstallDirectoryStrategy } = require('./install-directory.cjs');

const MYSQL_STRATEGY = {
  kind: 'msi_property',
  package_id: 'Oracle.MySQL',
  property: 'INSTALLDIR',
  verify_relative_paths: ['bin\\mysqld.exe'],
};

test('安装目录只接受存在的绝对文件夹，并拒绝磁盘根目录', () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'mxim-install-dir-'));
  const file = path.join(directory, 'not-a-directory.txt');
  fs.writeFileSync(file, 'test');
  try {
    assert.equal(normalizeInstallDirectory(directory), path.normalize(directory));
    assert.throws(() => normalizeInstallDirectory('relative-folder'), /绝对路径/);
    assert.throws(() => normalizeInstallDirectory(path.parse(directory).root), /根目录/);
    assert.throws(() => normalizeInstallDirectory(file), /不是文件夹/);
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
});

test('安装目录拒绝 Windows 系统目录及其子目录', { skip: process.platform !== 'win32' }, () => {
  const windowsDirectory = process.env.SystemRoot;
  assert.ok(windowsDirectory);
  assert.throws(
    () => normalizeInstallDirectory(windowsDirectory, { forbiddenRoots: [windowsDirectory] }),
    /Windows 系统目录/,
  );
});

test('Windows 脚本使用安装器识别的 MSI 属性并校验目标目录', () => {
  const decorated = decorateScriptForInstallDirectory('winget install --id Oracle.MySQL', 'windows', "D:\\Apps\\Coder's Tools", MYSQL_STRATEGY);
  assert.match(decorated, /\$env:MXIM_INSTALL_DIR = 'D:\\Apps\\Coder''s Tools'/);
  assert.match(decorated, /--custom/);
  assert.match(decorated, /INSTALLDIR/);
  assert.match(decorated, /bin\\mysqld\.exe/);
  assert.match(decorated, /Test-Path -LiteralPath/);
  assert.match(decorated, /function winget/);
});

test('Windows 自定义安装目录拒绝未登记或越界的安装规则', () => {
  assert.throws(
    () => normalizeInstallDirectoryStrategy(null, 'D:\\Apps\\MySQL', 'windows'),
    /没有经过验证/,
  );
  assert.throws(
    () => normalizeInstallDirectoryStrategy({ ...MYSQL_STRATEGY, verify_relative_paths: ['..\\outside.exe'] }, 'D:\\Apps\\MySQL', 'windows'),
    /必须位于安装目录内/,
  );
});

test('Windows 注入脚本可由 PowerShell 执行并读到选择的目录', { skip: process.platform !== 'win32' }, () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'mxim-powershell-dir-'));
  const scriptPath = path.join(directory, 'verify.ps1');
  try {
    const script = decorateScriptForInstallDirectory("Write-Output ('MXIM_DIR=' + $env:MXIM_INSTALL_DIR)", 'windows', directory, MYSQL_STRATEGY);
    fs.writeFileSync(scriptPath, `\uFEFF${script}`, 'utf8');
    const result = spawnSync('powershell.exe', ['-NoLogo', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', scriptPath], { encoding: 'utf8' });
    assert.equal(result.status, 0, result.stderr);
    assert.match(result.stdout, /MXIM_DIR=/);
    assert.ok(result.stdout.toLowerCase().includes(directory.toLowerCase()));
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
});

test('Windows 脚本只在目标目录关键文件存在时通过安装位置校验', { skip: process.platform !== 'win32' }, () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'mxim-location-check-'));
  const scriptPath = path.join(directory, 'verify-location.ps1');
  const installDirectory = path.join(directory, 'mysql');
  fs.mkdirSync(installDirectory);
  try {
    const missing = decorateScriptForInstallDirectory('$script:MximInstallAttempted = $true', 'windows', installDirectory, MYSQL_STRATEGY);
    fs.writeFileSync(scriptPath, `\uFEFF${missing}`, 'utf8');
    const failed = spawnSync('powershell.exe', ['-NoLogo', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', scriptPath], { encoding: 'utf8' });
    assert.notEqual(failed.status, 0);

    fs.mkdirSync(path.join(installDirectory, 'bin'));
    fs.writeFileSync(path.join(installDirectory, 'bin', 'mysqld.exe'), 'test');
    const success = spawnSync('powershell.exe', ['-NoLogo', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', scriptPath], { encoding: 'utf8' });
    assert.equal(success.status, 0, success.stderr);
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
});

test('Windows 执行时把 winget location 改写为 MySQL INSTALLDIR', { skip: process.platform !== 'win32' }, () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'mxim-winget-args-'));
  const installDirectory = path.join(directory, 'mysql');
  const capturePath = path.join(directory, 'capture.cmd');
  const argumentsPath = path.join(directory, 'arguments.txt');
  const scriptPath = path.join(directory, 'run.ps1');
  const quote = (value) => `'${String(value).replaceAll("'", "''")}'`;
  fs.mkdirSync(path.join(installDirectory, 'bin'), { recursive: true });
  fs.writeFileSync(path.join(installDirectory, 'bin', 'mysqld.exe'), 'test');
  fs.writeFileSync(capturePath, `@echo off\r\n> "${argumentsPath}" echo %*\r\nexit /b 0\r\n`, 'utf8');
  try {
    const original = `$script:MximWingetExecutable = ${quote(capturePath)}\nwinget install --id Oracle.MySQL --location 'D:\\ignored'`;
    const script = decorateScriptForInstallDirectory(original, 'windows', installDirectory, MYSQL_STRATEGY);
    fs.writeFileSync(scriptPath, `\uFEFF${script}`, 'utf8');
    const result = spawnSync('powershell.exe', ['-NoLogo', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', scriptPath], { encoding: 'utf8' });
    assert.equal(result.status, 0, result.stderr);
    const captured = fs.readFileSync(argumentsPath, 'utf8');
    assert.doesNotMatch(captured, /--location/i);
    assert.match(captured, /--custom/i);
    assert.ok(captured.includes(`INSTALLDIR="${installDirectory}"`), captured);
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
});
