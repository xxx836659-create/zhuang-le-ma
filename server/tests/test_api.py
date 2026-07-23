from __future__ import annotations

from server.app.ai import AIUnavailable
from server.app.catalog import SOFTWARE_CATALOG, find_software
from server.app.plans import build_prompt, validate_plan
from server.app.versions import (
    _clean_versions,
    _extract_official_page_versions,
    _extract_versions_from_search_results,
    _extract_versions_from_text,
    _normalize_search_url,
    _parse_winget_versions,
)


def test_health_catalog_and_parse(client):
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    catalog = client.get("/api/catalog").json()["items"]
    assert len(catalog) >= 18
    assert any(item["id"] == "docker" for item in catalog)
    assert any(item["id"] == "wechat" for item in catalog)

    parsed = client.post("/api/software/parse", json={"query": "我想装 MySQL"}).json()
    assert parsed["software"] == "mysql"
    assert parsed["recognized_by"] == "catalog"

    wechat = client.post("/api/software/parse", json={"query": "安装微信电脑版"}).json()
    assert wechat["software"] == "wechat"
    assert wechat["recognized_by"] == "catalog"


def test_version_cache_preserves_official_provenance(client, monkeypatch):
    calls = []

    async def official_versions(_name, item, _requested_source, _platform):
        calls.append("official")
        return ["4.40.1", "4.39.0"], "official:official-page", item["version_url"]

    async def unexpected_search(*_args):
        raise AssertionError("官网已有版本时不应联网搜索")

    monkeypatch.setattr("server.app.versions._from_official", official_versions)
    monkeypatch.setattr("server.app.versions._from_web_search", unexpected_search)
    first = client.get("/api/versions", params={"software": "Docker", "platform": "windows"})
    assert first.status_code == 200
    assert first.json()["versions"] == ["4.40.1", "4.39.0"]
    assert first.json()["source"] == "official"
    assert first.json()["source_detail"] == "official:official-page"
    second = client.get("/api/versions", params={"software": "Docker", "platform": "windows"})
    assert second.status_code == 200
    assert second.json()["source"] == "cache"
    assert second.json()["source_detail"] == "official:official-page"
    assert calls == ["official"]


def test_official_source_precedes_windows_package_manager(client, monkeypatch):
    async def official_versions(_name, item, _requested_source, _platform):
        return ["8.4.7", "8.0.43"], "official:github", item["official_url"]

    async def unexpected_fallback(*_args):
        raise AssertionError("官网已有版本时不应进入降级源")

    monkeypatch.setattr("server.app.versions._from_official", official_versions)
    monkeypatch.setattr("server.app.versions._from_web_search", unexpected_fallback)
    monkeypatch.setattr("server.app.versions._from_winget", unexpected_fallback)
    response = client.get(
        "/api/versions",
        params={"software": "mysql", "platform": "windows", "source": "github"},
    )
    assert response.status_code == 200
    assert response.json()["versions"] == ["8.4.7", "8.0.43"]
    assert response.json()["source"] == "official"


def test_web_search_runs_only_after_official_source_is_empty(client, monkeypatch):
    calls = []

    async def no_official(*_args):
        calls.append("official")
        return [], "", ""

    async def searched_versions(*_args):
        calls.append("search")
        return ["3.2.1", "3.1.9"], "web-search:firecrawl", "https://example.com/releases"

    async def unexpected_ai(*_args):
        raise AssertionError("联网搜索已有结果时不应调用 AI")

    monkeypatch.setattr("server.app.versions._from_official", no_official)
    monkeypatch.setattr("server.app.versions._from_web_search", searched_versions)
    monkeypatch.setattr("server.app.versions.suggest_versions", unexpected_ai)
    response = client.get(
        "/api/versions",
        params={"software": "DemoTool", "platform": "linux"},
    )
    assert response.status_code == 200
    assert response.json()["versions"] == ["3.2.1", "3.1.9"]
    assert response.json()["source"] == "web-search"
    assert calls == ["official", "search"]


def test_windows_package_manager_is_controlled_fallback_after_search(client, monkeypatch):
    calls = []

    async def no_official(*_args):
        calls.append("official")
        return [], "", ""

    async def no_search(*_args):
        calls.append("search")
        return [], "", ""

    async def winget_versions(_package_id):
        calls.append("winget")
        return ["8.4.9", "8.4.8", "8.0.43"]

    monkeypatch.setattr("server.app.versions._from_official", no_official)
    monkeypatch.setattr("server.app.versions._from_web_search", no_search)
    monkeypatch.setattr("server.app.versions._from_winget", winget_versions)
    response = client.get(
        "/api/versions",
        params={"software": "mysql", "platform": "windows"},
    )
    assert response.status_code == 200
    assert response.json()["versions"] == ["8.4.9", "8.4.8", "8.0.43"]
    assert response.json()["source"] == "winget"
    assert calls == ["official", "search", "winget"]


def test_ai_inference_is_the_last_dynamic_version_source(client, monkeypatch):
    calls = []

    async def no_official(*_args):
        calls.append("official")
        return [], "", ""

    async def no_search(*_args):
        calls.append("search")
        return [], "", ""

    async def ai_versions(*_args):
        calls.append("ai")
        return ["2.7.1", "2.6.0"]

    monkeypatch.setattr("server.app.versions._from_official", no_official)
    monkeypatch.setattr("server.app.versions._from_web_search", no_search)
    monkeypatch.setattr("server.app.versions.suggest_versions", ai_versions)
    response = client.get(
        "/api/versions",
        params={"software": "UnknownTool", "platform": "linux"},
    )
    assert response.status_code == 200
    assert response.json()["versions"] == ["2.7.1", "2.6.0"]
    assert response.json()["source"] == "ai"
    assert calls == ["official", "search", "ai"]


def test_parse_winget_versions_ignores_localized_headers_and_previews():
    output = """已找到 MySQL [Oracle.MySQL]
版本
------
8.4.9
8.4.8
8.0.43
9.0.0-preview
"""
    assert _parse_winget_versions(output) == ["8.4.9", "8.4.8", "8.0.43"]


def test_text_version_extraction_ignores_dates_and_prereleases():
    text = (
        "Release notes updated 2026.07.23. "
        "Latest stable version: 4.2.1. Previous version 4.1.9. "
        "Preview build 5.0.0-beta. Service address 192.168.65.0."
    )
    assert _extract_versions_from_text(text) == ["4.2.1", "4.1.9"]


def test_official_page_parsers_ignore_unrelated_numbers():
    python = (
        "Download Python 3.14.6. Want to help test development versions of Python 3.15? "
        "Python 3.14.5 May 10, 2026 Download."
    )
    docker = (
        "4.65.0 2026-03-16 Download Docker Desktop "
        "Fixed networking at 192.168.65.0 and an issue in library 7.0."
    )
    mongodb = (
        "8.3.3 Release Notes Amazon Linux Archive: mongodb-windows-x86_64-8.3.3.zip "
        "Server Package: 2023.86.64"
    )
    vscode = (
        "Visual Studio Code 1.130 1.129 1.128 Release date 2026.07.22 "
        "Bundled extension 7.0"
    )
    wechat = (
        "微信 Windows 版 下载 4.1.12 (64位) 适用于 Windows7 及以上版本 "
        "下载 3.9.12 版本(32位)"
    )
    assert _extract_official_page_versions(python, "python-downloads") == ["3.14.6", "3.14.5"]
    assert _extract_official_page_versions(docker, "docker-release-notes") == ["4.65.0"]
    assert _extract_official_page_versions(mongodb, "mongodb-release-archive") == ["8.3.3"]
    assert _extract_official_page_versions(vscode, "vscode-updates") == ["1.130", "1.129", "1.128"]
    assert _extract_official_page_versions(wechat, "wechat-download") == ["4.1.12", "3.9.12"]


def test_milestone_releases_are_not_treated_as_stable():
    assert _clean_versions(["8.8-m03", "8.8.0", "8.7.1"]) == ["8.8.0", "8.7.1"]


def test_search_version_ranking_uses_release_context_not_dates():
    results = [
        {
            "title": "DemoTool 4.2.1 is the latest stable release",
            "description": "Published 2026.07.23; download version 4.2.1.",
            "content": "",
            "url": "https://example.com/releases",
        },
        {
            "title": "DemoTool 4.1.9 release notes",
            "description": "Older stable version.",
            "content": "",
            "url": "https://example.net/old",
        },
    ]
    versions = _extract_versions_from_search_results(results)
    assert versions[0] == "4.2.1"
    assert "2026.07.23" not in versions


def test_search_versions_are_filtered_to_the_requested_platform():
    results = [
        {
            "title": "微信 App Store",
            "description": "iPhone 和 iPad 最新移动版版本 8.0.76。",
            "content": "",
            "url": "https://apps.apple.com/app/wechat",
        },
        {
            "title": "微信 Windows 版",
            "description": "Windows PC 电脑版官方下载 4.1.12（64位）。",
            "content": "",
            "url": "https://pc.weixin.qq.com/",
        },
    ]
    assert _extract_versions_from_search_results(results, "windows") == ["4.1.12"]


def test_mixed_search_snippet_keeps_only_versions_near_the_target_platform():
    results = [{
        "title": (
            "微信 8.0.76 for Android 发布；微信 8.0.19 for HarmonyOS 发布；"
            "微信 4.1.12 for Windows 发布"
        ),
        "description": "",
        "content": "",
        "url": "https://weixin.qq.com/",
    }]
    assert _extract_versions_from_search_results(results, "windows") == ["4.1.12"]


def test_wechat_uses_platform_specific_official_pages(client, monkeypatch):
    requested_urls = []

    async def official_page(url, params=None):
        requested_urls.append((url, params))
        if "mac.weixin.qq.com" in url:
            return "微信 macOS 版 立即下载 4.1.12 Mac App Store 下载 4.1.11"
        return "微信 Windows 版 下载 4.1.12 (64位) 下载 3.9.12 版本(32位)"

    monkeypatch.setattr("server.app.versions._fetch_text", official_page)
    windows = client.get(
        "/api/versions",
        params={"software": "wechat", "platform": "windows"},
    ).json()
    macos = client.get(
        "/api/versions",
        params={"software": "wechat", "platform": "macos"},
    ).json()

    assert windows["versions"] == ["4.1.12", "3.9.12"]
    assert windows["source"] == "official"
    assert windows["source_url"] == "https://pc.weixin.qq.com/"
    assert macos["versions"] == ["4.1.12", "4.1.11"]
    assert macos["source_url"] == "https://mac.weixin.qq.com/"
    assert [url for url, _ in requested_urls] == [
        "https://pc.weixin.qq.com/",
        "https://mac.weixin.qq.com/",
    ]


def test_duckduckgo_redirect_is_resolved_to_source_page():
    value = (
        "//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.example.com%2Freleases"
        "&amp;rut=ignored"
    )
    assert _normalize_search_url(value) == "https://www.example.com/releases"

    bing = (
        "https://www.bing.com/ck/a?u="
        "a1aHR0cHM6Ly9wYy53ZWl4aW4ucXEuY29tLw&ntb=1"
    )
    assert _normalize_search_url(bing) == "https://pc.weixin.qq.com/"


def test_every_catalog_item_has_an_official_reference():
    assert all(item.get("official_url", "").startswith("https://") for item in SOFTWARE_CATALOG)


def test_plan_prompt_declares_official_source_precedence():
    item = find_software("mysql")
    prompt = build_prompt(
        query="安装 MySQL",
        name="MySQL",
        version="8.4.7",
        platform="windows",
        architecture="x64",
        item=item,
    )
    assert item["official_url"] in prompt
    assert "官方地址是最高优先级事实源" in prompt
    assert "搜索摘要中的命令或第三方下载地址绝不能直接写入安装方案" in prompt


def test_generate_feedback_and_admin_flow(client, admin_headers, monkeypatch):
    async def unavailable(*_args, **_kwargs):
        raise AIUnavailable("offline test")

    monkeypatch.setattr("server.app.plans.chat_completion", unavailable)
    payload = {
        "query": "我想装 Node.js",
        "software": "nodejs",
        "version": "22.17.1",
        "platform": "windows",
        "architecture": "x64",
        "client_id": "test-client-0001",
        "app_version": "1.0.0",
        "force_refresh": True,
    }
    generated = client.post("/api/plans/generate", json=payload)
    assert generated.status_code == 200
    plan = generated.json()
    assert plan["script_shell"] == "powershell"
    assert "## 安装验证" in plan["markdown"]
    assert "winget" in plan["script"]
    assert "$env:MXIM_INSTALL_DIR" in plan["script"]
    assert "--location" in plan["script"]
    assert "https://nodejs.org/en/download" in plan["markdown"]
    assert plan["install_directory"] is None

    cached = client.post("/api/plans/generate", json={**payload, "force_refresh": False})
    assert cached.json()["cached"] is True

    feedback = client.post(
        "/api/feedback",
        json={"plan_id": plan["id"], "client_id": "test-client-0001", "rating": "effective", "comment": "安装成功"},
    )
    assert feedback.status_code == 201

    assert client.get("/api/admin/summary").status_code == 401
    summary = client.get("/api/admin/summary", headers=admin_headers).json()
    assert summary["plans"]["total"] == 1
    assert summary["feedback"]["effective"] == 1
    assert summary["users"]["total"] == 1

    feedback_rows = client.get("/api/admin/feedback", headers=admin_headers).json()["items"]
    updated = client.patch(
        f"/api/admin/feedback/{feedback_rows[0]['id']}",
        headers=admin_headers,
        json={"status": "resolved"},
    )
    assert updated.status_code == 200


def test_mysql_plan_transmits_verified_install_directory_strategy(client, monkeypatch):
    async def unavailable(*_args, **_kwargs):
        raise AIUnavailable("offline test")

    monkeypatch.setattr("server.app.plans.chat_completion", unavailable)
    generated = client.post(
        "/api/plans/generate",
        json={
            "query": "我想装 MySQL",
            "software": "mysql",
            "version": "8.4.9",
            "platform": "windows",
            "architecture": "x64",
            "client_id": "test-client-mysql",
            "force_refresh": True,
        },
    )
    assert generated.status_code == 200
    strategy = generated.json()["install_directory"]
    assert strategy == {
        "kind": "msi_property",
        "package_id": "Oracle.MySQL",
        "property": "INSTALLDIR",
        "verify_relative_paths": ["bin\\mysqld.exe"],
    }


def test_official_download_has_no_script(client, monkeypatch):
    async def unavailable(*_args, **_kwargs):
        raise AIUnavailable("offline test")

    monkeypatch.setattr("server.app.plans.chat_completion", unavailable)
    generated = client.post(
        "/api/plans/generate",
        json={
            "query": "安装 VS Code",
            "software": "vscode",
            "version": "最新稳定版",
            "platform": "macos",
            "architecture": "arm64",
            "client_id": "test-client-0002",
            "force_refresh": True,
        },
    )
    assert generated.status_code == 200
    plan = generated.json()
    assert plan["script"] == ""
    assert "https://code.visualstudio.com/Download" in plan["markdown"]

    wechat = client.post(
        "/api/plans/generate",
        json={
            "query": "安装微信电脑版",
            "software": "wechat",
            "version": "4.1.12",
            "platform": "windows",
            "architecture": "x64",
            "client_id": "test-client-wechat",
            "force_refresh": True,
        },
    ).json()
    assert wechat["script"] == ""
    assert "https://pc.weixin.qq.com/" in wechat["markdown"]


def test_plan_validator_rejects_split_verification_and_wrong_shell():
    headings = "\n".join(f"## {name}" for name in ["安装前确认", "一键安装", "运行说明", "安装验证", "执行后建议", "常见问题"])
    split = headings + "\n```powershell\n# 安装\nwinget install Example.App\n```\n```powershell\n# 验证\nwinget list Example.App\n```"
    valid, issues = validate_plan(split, False, "powershell")
    assert not valid
    assert any("一个" in issue for issue in issues)

    wrong_shell = headings + "\n```bash\n# 验证\nbrew list --versions demo\n```"
    valid, issues = validate_plan(wrong_shell, False, "powershell")
    assert not valid
    assert any("脚本类型" in issue for issue in issues)
