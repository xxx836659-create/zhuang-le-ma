const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const bundled = path.join(os.homedir(), '.cache', 'codex-runtimes', 'codex-primary-runtime', 'dependencies', 'python', 'python.exe');
const executable = process.env.MXIM_PYTHON || process.env.ZLM_PYTHON || process.env.PYTHON || (fs.existsSync(bundled) ? bundled : 'python');
const result = spawnSync(executable, process.argv.slice(2), { stdio: 'inherit', shell: false });
process.exit(result.status ?? 1);
