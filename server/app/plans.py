from __future__ import annotations

import re
from typing import Any

from .ai import AIUnavailable, chat_completion


CODE_BLOCK = re.compile(r"```(powershell|bash|sh)\s*\n(.*?)```", re.I | re.S)
ALL_CODE_BLOCKS = re.compile(r"```[^\n]*\n.*?```", re.S)


def extract_script(markdown: str) -> tuple[str, str]:
    match = CODE_BLOCK.search(markdown)
    return (match.group(2).strip(), match.group(1).lower()) if match else ("", "")


def _package_name(item: dict[str, Any] | None, platform: str) -> str:
    if not item:
        return ""
    return item.get("package", {}).get(platform, "")


def _official_url(item: dict[str, Any] | None, platform: str) -> str:
    if not item:
        return ""
    platform_urls = item.get("official_urls") or {}
    return str(platform_urls.get(platform) or item.get("official_url") or "")


def build_prompt(
    *, query: str, name: str, version: str, platform: str, architecture: str,
    item: dict[str, Any] | None,
) -> str:
    official_url = _official_url(item, platform)
    install_kind = item.get("install_kind", "script") if item else "script"
    package_name = _package_name(item, platform)
    shell = "PowerShell" if platform == "windows" else "Bash"
    return f"""为编程初学者生成一份可执行、克制、准确的中文 Markdown 安装方案。

用户原话：{query}
软件：{name}
版本：{version}
平台：{platform}
架构：{architecture}
首选包标识：{package_name or '未知，请选官方可靠方式'}
安装类型：{install_kind}
官方地址：{official_url or '无预置'}
脚本 shell：{shell}

硬性规则：
1. 禁止介绍软件用途、禁止推荐课程或学习资源，只处理安装。
2. 标题结构必须依次包含：`## 安装前确认`、`## 一键安装`、`## 运行说明`、`## 安装验证`、`## 执行后建议`、`## 常见问题`。
3. 官方地址是最高优先级事实源。只要给出了官方地址，`安装前确认`必须明确展示它，版本判断和安装说明必须以该地址为准。联网搜索只允许在官网信息缺失时补充版本线索；搜索摘要中的命令或第三方下载地址绝不能直接写入安装方案。
4. 若安装类型为 official，`一键安装`中只给醒目的官方下载链接和点击步骤，不生成安装脚本；只能用给定官方地址，不能编造链接。
5. 其他情况必须且只能提供一个完整的 {shell} 代码块。`安装验证`章节只能解释验证结果，不能再放第二个代码块。唯一脚本必须可重复执行，失败立即停止，并在同一脚本内包含中文注释、必要的环境变量/PATH 配置、版本选择、实际执行的安装验证命令与清晰错误提示。脚本只能使用给定包标识与系统官方/可信包管理器，不能使用搜索结果里发现的命令或下载地址。
6. Windows 优先 winget；Windows 脚本必须读取可选环境变量 `$env:MXIM_INSTALL_DIR`，非空时为 `winget install` 增加 `--location $env:MXIM_INSTALL_DIR`，不得硬编码用户路径。macOS 优先 Homebrew，并先检测包管理器是否存在；Linux 兼容 apt/dnf/pacman 中适用方式。不得静默降低安全策略，不得关闭杀毒软件，不得执行来源不明的远程脚本。
7. 若指定版本不能由可靠包管理器精确安装，明确说明限制并安全退出，不能偷偷安装其他版本。
8. 不推荐其他软件或版本管理器，不输出围绕 Markdown 的外层代码围栏，不输出前言或结语。
"""


def validate_plan(markdown: str, official_only: bool, expected_shell: str = "") -> tuple[bool, list[str]]:
    issues = []
    for heading in ["安装前确认", "一键安装", "运行说明", "安装验证", "执行后建议", "常见问题"]:
        if f"## {heading}" not in markdown:
            issues.append(f"缺少章节：{heading}")
    blocks = CODE_BLOCK.findall(markdown)
    all_blocks = ALL_CODE_BLOCKS.findall(markdown)
    script, _ = extract_script(markdown)
    if official_only and script:
        issues.append("官方下载型软件不应包含执行脚本")
    if official_only and all_blocks:
        issues.append("官方下载型软件不应包含任何代码块")
    if not official_only and not script:
        issues.append("缺少可执行脚本")
    if not official_only and len(blocks) != 1:
        issues.append(f"必须只有一个可执行代码块，当前为 {len(blocks)} 个")
    if not official_only and len(all_blocks) != 1:
        issues.append(f"文档中必须只有一个代码块，当前为 {len(all_blocks)} 个")
    if not official_only and blocks and expected_shell and blocks[0][0].casefold() not in {expected_shell, "sh" if expected_shell == "bash" else expected_shell}:
        issues.append(f"脚本类型应为 {expected_shell}，实际为 {blocks[0][0]}")
    if not official_only and script and "#" not in script:
        issues.append("脚本缺少中文注释")
    verification_markers = ["--version", "-version", "winget list", "brew list", "dpkg -s", "rpm -q", "pacman -q", "get-command"]
    if not official_only and script and not any(marker in script.casefold() for marker in verification_markers):
        issues.append("唯一脚本中缺少实际安装验证命令")
    if script and expected_shell == "powershell" and "mxim_install_dir" not in script.casefold():
        issues.append("Windows 脚本未支持应用传入的自定义安装目录")
    dangerous_patterns = [r"rm\s+-rf\s+/", r"diskpart", r"format(?:\.com)?\s+[a-z]:", r"stop-computer", r"reg\s+delete\s+hk(?:lm|cu)"]
    if script and any(re.search(pattern, script, re.I) for pattern in dangerous_patterns):
        issues.append("脚本包含禁止的高风险系统操作")
    return (not issues, issues)


def _official_fallback(name: str, version: str, platform: str, official_url: str) -> str:
    return f"""# {name} {version} · {platform} 安装方案

## 安装前确认

- 确认系统为 **{platform}**，保存正在进行的工作。
- 从下方唯一的官方入口下载，避免第三方捆绑包。

## 一键安装

👉 [打开 {name} 官方下载页]({official_url})

在下载页选择与当前系统及架构匹配的稳定版安装包，下载后按安装向导完成安装。

## 运行说明

双击下载的安装包；出现系统权限确认时，核对发布者名称与 {name} 官方一致后再允许。

## 安装验证

安装完成后从应用列表启动 {name}。若应用能正常打开并显示欢迎页，安装即成功。

## 执行后建议

删除下载目录中的安装包，并保留应用内自动更新功能。

## 常见问题

- **系统提示无法打开**：重新确认下载的平台和 CPU 架构是否正确。
- **权限不足**：使用管理员账户重新运行官方安装包。
"""


def _script_fallback(
    name: str,
    version: str,
    platform: str,
    package_name: str,
    official_url: str,
) -> str:
    official_reference = (
        f"- 官方信息与下载入口：[{official_url}]({official_url})"
        if official_url
        else "- 当前没有预置官网；请先核对软件发布者与包标识，不要使用第三方下载地址。"
    )
    if platform == "windows":
        script = f"""# 遇到任何错误立即停止，避免半安装状态
$ErrorActionPreference = 'Stop'

# 检查 Windows 包管理器
if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {{
  throw '未找到 winget。请先从 Microsoft Store 安装“应用安装程序”。'
}}

# 安装指定软件；winget 会负责 PATH 等系统配置
$package = '{package_name or name}'
$version = '{version}'
$args = @('install', '--id', $package, '--exact', '--accept-package-agreements', '--accept-source-agreements')
if ($version -ne '最新稳定版') {{ $args += @('--version', $version) }}
if ($env:MXIM_INSTALL_DIR) {{ $args += @('--location', $env:MXIM_INSTALL_DIR) }}
& winget @args
if ($LASTEXITCODE -ne 0) {{ throw '安装失败。请检查版本是否仍在 winget 源中，或以管理员身份重试。' }}

# 刷新当前进程 PATH，并验证包是否已经登记
$env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')
winget list --id $package --exact
if ($LASTEXITCODE -ne 0) {{ throw '安装命令已结束，但验证失败。请重开终端后再次验证。' }}
Write-Host '安装完成，今天也装得很稳！' -ForegroundColor Green"""
        language, run = "powershell", "复制脚本到 PowerShell 7 或 Windows PowerShell 中运行；需要写入系统目录时会出现权限确认。"
    else:
        brew_name = (package_name or name).replace("--cask ", "")
        cask = "--cask " if package_name.startswith("--cask ") else ""
        script = f"""#!/usr/bin/env bash
# 遇到错误立即停止；引用未定义变量也视为错误
set -euo pipefail

# macOS 使用 Homebrew；Linux 自动选择可用包管理器
if [[ "$(uname -s)" == "Darwin" ]]; then
  if ! command -v brew >/dev/null 2>&1; then
    echo '未找到 Homebrew。请先安装 Homebrew，再重新执行本方案。' >&2
    exit 1
  fi
  brew update
  formula='{brew_name}'
  brew install {cask}"$formula"
  # Apple Silicon 与 Intel 的 Homebrew 路径都加入当前会话
  eval "$(brew shellenv)"
  # 通过 Homebrew 安装记录验证结果
  brew list {cask}--versions "$formula"
else
  if command -v apt-get >/dev/null 2>&1; then
    sudo apt-get update && sudo apt-get install -y {brew_name}
    dpkg -s {brew_name} >/dev/null
  elif command -v dnf >/dev/null 2>&1; then
    sudo dnf install -y {brew_name}
    rpm -q {brew_name}
  elif command -v pacman >/dev/null 2>&1; then
    sudo pacman -Sy --needed --noconfirm {brew_name}
    pacman -Q {brew_name}
  else
    echo '未识别到 apt、dnf 或 pacman，请使用发行版官方包管理器。' >&2
    exit 1
  fi
fi

# 包管理器验证已经通过；具体软件版本可按下方章节再次查看
echo '安装与包管理器验证均已完成。'"""
        language, run = "bash", "保存为 `install.sh` 后运行 `bash install.sh`；出现 `sudo` 提示时输入当前系统账户密码。"
    return f"""# {name} {version} · {platform} 安装方案

## 安装前确认

- 确认目标版本为 **{version}**，平台为 **{platform}**。
{official_reference}
- 关闭正在使用该软件的终端或应用，并保证网络稳定。

## 一键安装

```{language}
{script}
```

## 运行说明

{run}

## 安装验证

脚本已通过系统包管理器检查安装记录。请重新打开终端，再运行 `{name.split()[0].lower()} --version`；若软件没有命令行入口，请从应用列表启动。

## 执行后建议

重开终端让 PATH 完全生效；若安装了服务型软件，再按需启动服务，不建议默认开放公网端口。

## 常见问题

- **找不到命令**：关闭并重开终端，确认用户 PATH 与系统 PATH 已刷新。
- **指定版本不存在**：不要改成未知下载地址；回到版本列表选择源中仍可用的稳定版。
- **权限不足**：确认脚本内容后，以管理员身份或通过系统 `sudo` 重新运行。
"""


async def generate_markdown(
    *, query: str, name: str, version: str, platform: str, architecture: str,
    item: dict[str, Any] | None,
) -> tuple[str, str]:
    official_only = bool(item and item.get("install_kind") == "official")
    expected_shell = "powershell" if platform == "windows" else "bash"
    try:
        markdown = await chat_completion(
            [
                {"role": "system", "content": "你是严谨的软件安装工程师，只输出用户要求的 Markdown 安装方案。"},
                {"role": "user", "content": build_prompt(query=query, name=name, version=version, platform=platform, architecture=architecture, item=item)},
            ]
        )
        valid, issues = validate_plan(markdown, official_only, expected_shell)
        if valid:
            return markdown, "ai"
        repaired = await chat_completion(
            [
                {"role": "system", "content": "你是安装方案质量修复器。只输出修复后的完整 Markdown，不得解释。"},
                {"role": "user", "content": f"下列安装方案未通过检查：{'; '.join(issues)}。请严格按原任务修复，尤其确保整个文档只有一个代码块，且安装与验证都在该代码块中。\n\n{markdown}"},
            ],
            temperature=0.0,
        )
        repaired_valid, _ = validate_plan(repaired, official_only, expected_shell)
        if repaired_valid:
            return repaired, "ai"
    except AIUnavailable:
        pass
    if official_only:
        return _official_fallback(name, version, platform, _official_url(item, platform)), "fallback"
    return _script_fallback(
        name,
        version,
        platform,
        _package_name(item, platform),
        _official_url(item, platform),
    ), "fallback"
