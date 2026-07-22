from __future__ import annotations

from server.app.ai import AIUnavailable
from server.app.plans import validate_plan
from server.app.versions import _parse_winget_versions


def test_health_catalog_and_parse(client):
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    catalog = client.get("/api/catalog").json()["items"]
    assert len(catalog) >= 17
    assert any(item["id"] == "docker" for item in catalog)

    parsed = client.post("/api/software/parse", json={"query": "我想装 MySQL"}).json()
    assert parsed["software"] == "mysql"
    assert parsed["recognized_by"] == "catalog"


def test_version_cache_uses_catalog_without_network(client):
    first = client.get("/api/versions", params={"software": "Docker", "platform": "windows"})
    assert first.status_code == 200
    assert first.json()["stable"]
    second = client.get("/api/versions", params={"software": "Docker", "platform": "windows"})
    assert second.status_code == 200
    assert second.json()["source"] == "cache"


def test_windows_versions_follow_installable_winget_versions(client, monkeypatch):
    async def winget_versions(_package_id):
        return ["8.4.9", "8.4.8", "8.0.43"]

    monkeypatch.setattr("server.app.versions._from_winget", winget_versions)
    response = client.get(
        "/api/versions",
        params={"software": "mysql", "platform": "windows", "source": "github"},
    )
    assert response.status_code == 200
    assert response.json()["versions"] == ["8.4.9", "8.4.8", "8.0.43"]
    assert response.json()["stable"] == "8.4.9"
    assert response.json()["source"] == "winget"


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
