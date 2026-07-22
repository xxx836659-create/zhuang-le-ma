const fs = require('node:fs');
const path = require('node:path');

function samePath(left, right, platform) {
  if (platform === 'win32') return left.toLowerCase() === right.toLowerCase();
  return left === right;
}

function isInside(candidate, parent, pathApi) {
  const relative = pathApi.relative(parent, candidate);
  return relative === '' || (!relative.startsWith('..') && !pathApi.isAbsolute(relative));
}

function normalizeInstallDirectory(value, options = {}) {
  if (value === undefined || value === null || value === '') return null;
  if (typeof value !== 'string') throw new Error('安装目录格式不正确');

  const platform = options.platform || process.platform;
  const pathApi = platform === 'win32' ? path.win32 : path.posix;
  const filesystem = options.filesystem || fs;
  const candidate = value.trim();

  if (!candidate) return null;
  if (candidate.length > 1024 || /[\0\r\n]/.test(candidate)) throw new Error('安装目录包含无效字符');
  if (!pathApi.isAbsolute(candidate)) throw new Error('请选择完整的绝对路径');

  const normalized = pathApi.normalize(candidate);
  if (platform === 'win32' && !/^[a-z]:\\/i.test(normalized)) {
    throw new Error('请选择本机磁盘上的安装目录，不支持网络或设备路径');
  }

  const root = pathApi.parse(normalized).root;
  if (samePath(normalized, root, platform)) throw new Error('不能直接安装到磁盘根目录，请先选择或新建一个文件夹');

  for (const forbidden of options.forbiddenRoots || []) {
    if (!forbidden) continue;
    const normalizedForbidden = pathApi.normalize(forbidden);
    if (isInside(normalized, normalizedForbidden, pathApi)) {
      throw new Error('不能把软件安装到 Windows 系统目录');
    }
  }

  let stats;
  try {
    stats = filesystem.statSync(normalized);
  } catch {
    throw new Error('所选安装目录不存在，请通过“选择目录”新建或选择文件夹');
  }
  if (!stats.isDirectory()) throw new Error('所选路径不是文件夹');
  return normalized;
}

function normalizeInstallDirectoryStrategy(value, installDirectory, platform = process.platform) {
  if (!installDirectory) return null;
  if (platform !== 'win32' && platform !== 'windows') return null;
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    throw new Error('该软件没有经过验证的自定义安装目录规则，不能保证安装到所选位置');
  }
  if (value.kind !== 'msi_property') throw new Error('不支持的自定义安装目录规则');
  if (typeof value.package_id !== 'string' || !/^[A-Za-z0-9][A-Za-z0-9._+-]{0,127}$/.test(value.package_id)) {
    throw new Error('自定义安装目录规则中的软件包标识无效');
  }
  if (typeof value.property !== 'string' || !/^[A-Z][A-Z0-9_]{0,63}$/.test(value.property)) {
    throw new Error('自定义安装目录规则中的 MSI 属性无效');
  }
  if (!Array.isArray(value.verify_relative_paths) || value.verify_relative_paths.length === 0 || value.verify_relative_paths.length > 8) {
    throw new Error('自定义安装目录规则缺少安装结果校验文件');
  }
  const verifyRelativePaths = value.verify_relative_paths.map((candidate) => {
    if (typeof candidate !== 'string' || !candidate.trim() || candidate.length > 260 || /[\0\r\n]/.test(candidate)) {
      throw new Error('自定义安装目录规则中的校验路径无效');
    }
    const normalized = path.win32.normalize(candidate.trim());
    if (path.win32.isAbsolute(normalized) || normalized === '..' || normalized.startsWith(`..${path.win32.sep}`)) {
      throw new Error('自定义安装目录规则中的校验路径必须位于安装目录内');
    }
    return normalized;
  });
  return {
    kind: value.kind,
    package_id: value.package_id,
    property: value.property,
    verify_relative_paths: verifyRelativePaths,
  };
}

function powershellQuote(value) {
  return `'${String(value).replaceAll("'", "''")}'`;
}

function shellQuote(value) {
  return `'${String(value).replaceAll("'", `'"'"'`)}'`;
}

function decorateScriptForInstallDirectory(script, platform, installDirectory, strategy) {
  if (!installDirectory) return script;

  if (platform === 'windows') {
    const normalizedStrategy = normalizeInstallDirectoryStrategy(strategy, installDirectory, platform);
    const quoted = powershellQuote(installDirectory);
    const packageId = powershellQuote(normalizedStrategy.package_id);
    const property = powershellQuote(normalizedStrategy.property);
    const verifyRelativePaths = normalizedStrategy.verify_relative_paths.map(powershellQuote).join(', ');
    const bootstrap = `# 装了吗：使用该软件安装器实际支持的参数传递并校验自定义目录
$env:ZLM_INSTALL_DIR = ${quoted}
$script:ZlmExpectedPackageId = ${packageId}
$script:ZlmInstallProperty = ${property}
$script:ZlmVerifyRelativePaths = @(${verifyRelativePaths})
$script:ZlmInstallAttempted = $false
$script:ZlmWingetExecutable = (Get-Command winget.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1).Source
if ($script:ZlmWingetExecutable) {
  function Invoke-ZlmWinget {
    $zlmWingetArgs = @($args)
    if ($zlmWingetArgs.Count -gt 0 -and [string]$zlmWingetArgs[0] -ieq 'install') {
      $zlmPackageId = ''
      for ($zlmIndex = 0; $zlmIndex -lt $zlmWingetArgs.Count - 1; $zlmIndex++) {
        if ([string]$zlmWingetArgs[$zlmIndex] -ieq '--id') {
          $zlmPackageId = [string]$zlmWingetArgs[$zlmIndex + 1]
          break
        }
      }
      if ($zlmPackageId -ine $script:ZlmExpectedPackageId) {
        throw ('自定义目录安装要求脚本使用经过验证的软件包：' + $script:ZlmExpectedPackageId)
      }

      # --location 会被 MSI 映射成 TARGETDIR；MySQL 等 WiX 安装包实际读取 INSTALLDIR。
      $zlmCleanArgs = @()
      for ($zlmIndex = 0; $zlmIndex -lt $zlmWingetArgs.Count; $zlmIndex++) {
        if ([string]$zlmWingetArgs[$zlmIndex] -ieq '--location') {
          if ($zlmIndex + 1 -lt $zlmWingetArgs.Count) { $zlmIndex++ }
          continue
        }
        $zlmCleanArgs += $zlmWingetArgs[$zlmIndex]
      }
      $zlmWingetArgs = @($zlmCleanArgs)
      $zlmPropertyArgument = $script:ZlmInstallProperty + '="' + $env:ZLM_INSTALL_DIR + '"'
      $zlmCustomIndex = -1
      for ($zlmIndex = 0; $zlmIndex -lt $zlmWingetArgs.Count - 1; $zlmIndex++) {
        if ([string]$zlmWingetArgs[$zlmIndex] -ieq '--custom') {
          $zlmCustomIndex = $zlmIndex
          break
        }
      }
      if ($zlmCustomIndex -ge 0) {
        $zlmWingetArgs[$zlmCustomIndex + 1] = ([string]$zlmWingetArgs[$zlmCustomIndex + 1]) + ' ' + $zlmPropertyArgument
      } else {
        $zlmWingetArgs += @('--custom', $zlmPropertyArgument)
      }
      $script:ZlmInstallAttempted = $true
      Write-Output ('正在把 ' + $script:ZlmExpectedPackageId + ' 精确安装到：' + $env:ZLM_INSTALL_DIR)
    }
    & $script:ZlmWingetExecutable @zlmWingetArgs
  }
  function winget { Invoke-ZlmWinget @args }
  function winget.exe { Invoke-ZlmWinget @args }
}
Write-Output ('目标安装目录：' + $env:ZLM_INSTALL_DIR)

`;
    const verification = `

if ($script:ZlmInstallAttempted) {
  $zlmMissingPaths = @()
  foreach ($zlmRelativePath in $script:ZlmVerifyRelativePaths) {
    $zlmExpectedPath = Join-Path -Path $env:ZLM_INSTALL_DIR -ChildPath $zlmRelativePath
    if (-not (Test-Path -LiteralPath $zlmExpectedPath -PathType Leaf)) {
      $zlmMissingPaths += $zlmExpectedPath
    }
  }
  if ($zlmMissingPaths.Count -gt 0) {
    throw ('安装器没有把软件安装到所选目录，缺少关键文件：' + ($zlmMissingPaths -join '；'))
  }
  Write-Host ('已确认软件安装在目标目录：' + $env:ZLM_INSTALL_DIR) -ForegroundColor Green
}
`;
    return `${bootstrap}${script}${verification}`;
  }

  return `# 装了吗：把用户选择的目录交给支持自定义位置的安装器\nexport ZLM_INSTALL_DIR=${shellQuote(installDirectory)}\nprintf '目标安装目录：%s\\n' "$ZLM_INSTALL_DIR"\n\n${script}`;
}

module.exports = { decorateScriptForInstallDirectory, normalizeInstallDirectory, normalizeInstallDirectoryStrategy };
