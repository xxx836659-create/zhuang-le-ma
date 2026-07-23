# 萌新安装管家

> 帮萌新把软件装明白。

“萌新安装管家”帮助编程初学者搜索软件、选择版本、生成可靠的中文安装方案，并在 Windows/macOS 桌面端一键执行。项目包含 FastAPI 服务端、React 管理后台和 Electron 桌面客户端。

## 项目结构

- `server/`：AI 方案、版本聚合、SQLite 缓存、反馈和管理 API
- `apps/admin/`：管理员 React 后台
- `apps/desktop/`：Windows/macOS Electron 客户端
- `scripts/live_ai_smoke.py`：真实 DeepSeek 链路测试
- `PROGRESS.md`：开发、修复与验证记录

## 环境要求

- Python 3.11+
- Node.js 20+
- Windows 10/11 或 macOS 12+

## 首次安装

```powershell
python -m pip install -r server/requirements.txt
npm.cmd install
```

复制 `server/.env.example` 为 `server/.env`，填写 `DEEPSEEK_API_KEY` 与 `DEEPSEEK_API_BASE_URL`，并修改默认 `ADMIN_API_KEY`。真实 `.env` 文件包含本地密钥，已被 Git 忽略，请勿提交。

版本号按固定可信度顺序获取：软件官网的结构化接口、官方发布页或官方仓库 → 联网搜索 → 系统包管理器与内置版本快照 → AI 推断 → “最新稳定版”兜底。可选配置 `FIRECRAWL_API_KEY` 来增强联网搜索；未配置时会自动使用公开搜索入口。搜索内容只用于提取版本线索，不会直接变成可执行安装命令。

## 开发启动

分别打开三个终端：

```powershell
# 1. 服务端（API 文档：http://127.0.0.1:8765/docs）
python -m uvicorn server.app.main:app --host 127.0.0.1 --port 8765 --reload

# 2. 管理后台（http://127.0.0.1:5174）
npm.cmd run dev:admin

# 3. Electron 桌面端
npm.cmd run dev:desktop
```

也可使用 `npm.cmd run dev:all` 同时启动三端。若系统没有全局 Python，可设置 `MXIM_PYTHON` 后通过 `node scripts/run-python.cjs ...` 启动；旧的 `ZLM_PYTHON` 仍作为兼容配置保留。

## 验证

```powershell
# API 单元/集成测试
npm.cmd run test:server

# 两个 React 应用的 TypeScript 和生产构建
npm.cmd run build

# 真实 DeepSeek：搜索 → 官方版本源 → AI 方案 → 结构校验
python scripts/live_ai_smoke.py

# Electron 真实页面端到端与无副作用脚本执行器测试
npm.cmd run smoke:e2e:desktop

# 管理后台真实页面端到端测试
npm.cmd run smoke:e2e:admin
```

## 构建桌面应用

```powershell
# 解包目录
npm.cmd run pack --workspace @mengxin-install-manager/desktop

# 当前平台安装器（Windows 生成 NSIS，macOS 生成 DMG）
npm.cmd run dist --workspace @mengxin-install-manager/desktop
```

当前 Windows 安装器位于 `apps/desktop/release/萌新安装管家-1.0.0-Windows.exe`。它未配置代码签名证书，公开分发前应补充签名。

## 安全边界

- 一键安装前必须由用户再次确认；管理员权限默认不勾选。
- 桌面端只接受与当前系统匹配的 PowerShell/Bash 脚本，并拦截格式化磁盘、递归删除系统根目录等高风险模式。
- 普通执行实时返回 stdout/stderr 并支持取消；提权任务由系统权限弹窗确认。
- 官方下载型软件只展示预置的官方网站链接，不执行安装脚本。
- 匿名用户只保存随机客户端 ID、平台、架构、应用版本和时间，不保存姓名或账户信息。
