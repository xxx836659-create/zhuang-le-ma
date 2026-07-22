from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from server.app.main import app


def main() -> None:
    with TestClient(app) as client:
        parsed_response = client.post("/api/software/parse", json={"query": "我想装 Node.js"})
        parsed_response.raise_for_status()
        parsed = parsed_response.json()

        versions_response = client.get(
            "/api/versions",
            params={"software": parsed["software"], "platform": "windows"},
        )
        versions_response.raise_for_status()
        versions = versions_response.json()

        plan_response = client.post(
            "/api/plans/generate",
            json={
                "query": "我想装 Node.js",
                "software": parsed["software"],
                "version": versions["stable"],
                "platform": "windows",
                "architecture": "x64",
                "client_id": "live-smoke-client",
                "app_version": "1.0.0",
                "force_refresh": True,
            },
        )
        plan_response.raise_for_status()
        plan = plan_response.json()
        required = ["安装前确认", "一键安装", "运行说明", "安装验证", "执行后建议", "常见问题"]
        missing = [heading for heading in required if f"## {heading}" not in plan["markdown"]]
        if missing or not plan["script"]:
            raise RuntimeError(f"生成方案结构不合格，缺失：{missing}，脚本长度：{len(plan['script'])}")
        print(json.dumps({
            "parse": {"software": parsed["software"], "recognized_by": parsed["recognized_by"]},
            "versions": {"stable": versions["stable"], "count": len(versions["versions"]), "source": versions["source"]},
            "plan": {"id": plan["id"], "source": plan["source"], "shell": plan["script_shell"], "markdown_length": len(plan["markdown"]), "script_length": len(plan["script"]), "missing_headings": missing},
        }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
