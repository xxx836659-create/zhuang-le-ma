# 萌新安装管家 · 开发进度

最后更新：2026-07-16

## 当前阶段

阶段 5/5：三端开发、联调、构建与端到端验证已完成。

## 已完成

- [x] Python FastAPI 服务端：DeepSeek OpenAI Chat Completions 兼容层、SQLite 数据库、缓存、反馈和管理 API
- [x] 版本策略：服务端缓存 → Node/Go 官方源、npm、PyPI、GitHub Releases、Maven Central → 预置目录 → AI/安全兜底
- [x] AI 方案质量门：六章节、唯一脚本块、Shell 匹配、中文注释、脚本内验证、高风险命令拒绝和一次 AI 自动修复
- [x] 首次启动预置 17 个常见软件；修正了需求中的 `Doceker` 拼写并保留为 Docker 别名
- [x] React 管理后台：总览、方案检索/状态、反馈处理、匿名设备、管理员密钥设置
- [x] Electron + React 桌面端：自然语言搜索、平台/版本、Markdown、代码复制、官方链接、反馈
- [x] 本地脚本执行：Windows PowerShell、macOS Bash、危险模式拦截、普通/提权执行、实时日志、普通任务取消
- [x] 本地 DeepSeek 配置已安全写入 `server/.env`；文件被 Git 忽略
- [x] Python API 自动化测试 5/5 通过
- [x] 管理后台与桌面端 TypeScript 检查和 Vite 生产构建通过
- [x] 真实 DeepSeek 链路通过：官方 Node 源返回 12 个稳定版本，AI 方案六章节和唯一脚本块通过质量门
- [x] 桌面端用户路径通过：搜索 Node.js → 选择 26.4.0 → 生成 → 查看六章节/唯一脚本块
- [x] 无副作用 PowerShell IPC 冒烟通过：退出码 0，实时日志包含预期标记
- [x] 管理后台端到端通过：4 项总览统计和 3 条真实方案正常呈现
- [x] 生产版 `win-unpacked/萌新安装管家.exe` 启动及完整端到端冒烟通过
- [x] Windows NSIS 安装器生成成功（95.28 MB）

## 产物

- Windows 安装器：`apps/desktop/release/萌新安装管家-1.0.0-Windows.exe`
- Windows 解包版：`apps/desktop/release/win-unpacked/萌新安装管家.exe`
- 管理后台构建：`apps/admin/dist/`
- 服务端入口：`server.app.main:app`
- 安装器 SHA-256：`9B6DC7F4092717FFBF63C4F521B4D019AAD568E44CA7B71FA081ABE08041039C`

## 问题与解决方案

- PowerShell 禁止执行 `npm.ps1`：开发命令统一使用 `npm.cmd`。
- PATH 中没有 Python：测试环境使用 Codex 内置 Python 3.12；普通环境可使用系统 Python 3.11+。
- AI 首版把安装和验证拆成两个脚本块：增加唯一代码块校验，并在不合格时自动请求 AI 修复一次。
- `127.0.0.1` 被 CORS 预检拒绝：同时允许 `localhost` 与 `127.0.0.1` 的本地开发端口。
- Electron Builder 无法解析 `electron: latest`：固定为已验证的 Electron 43.1.1，并固定全部前端依赖版本。
- 初始 `app.asar` 重复包含构建依赖（38.2 MB）：将渲染依赖调整为开发依赖，降至约 2.2 MB。
- 浏览器自动化入口受本机 AppData 权限限制：改用 Electron 隐藏窗口加载真实页面并执行同等 DOM/IPC 端到端测试。

## 发布注意

- Windows 安装器未配置商业代码签名证书，系统可能显示未知发布者；正式公开分发前应配置签名证书。
- macOS 分支代码、Bash 与提权路径已实现，但当前 Windows 环境不能产出或实机验证 DMG；应在 macOS CI/设备运行 `npm run dist --workspace @mengxin-install-manager/desktop`。
- 管理后台默认密钥仅用于本地开发。部署前必须修改 `ADMIN_API_KEY`，并通过 HTTPS 暴露服务。

## 防死循环记录

没有同一问题连续修复超过 5 次；没有跳过的功能性阻塞。
