from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from contextlib import asynccontextmanager
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from .ai import AIUnavailable, extract_software
from .catalog import find_software, public_catalog
from .db import db, now_iso
from .plans import extract_script, generate_markdown
from .schemas import FeedbackRequest, ParseRequest, PlanRequest, StatusRequest
from .settings import settings
from .versions import get_versions


@asynccontextmanager
async def lifespan(_: FastAPI):
    await asyncio.to_thread(db.initialize)
    yield


app = FastAPI(
    title="萌新安装管家 API",
    description="帮萌新把软件装明白：版本聚合、AI 安装方案与反馈管理。",
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.allowed_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def require_admin(x_admin_key: Annotated[str | None, Header()] = None) -> None:
    if not x_admin_key or x_admin_key != settings.admin_api_key:
        raise HTTPException(status_code=401, detail="管理员密钥无效")


def _client_upsert(client_id: str, platform: str, architecture: str, app_version: str) -> None:
    timestamp = now_iso()
    db.execute(
        """
        INSERT INTO clients(id, platform, architecture, app_version, first_seen, last_seen)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET platform=excluded.platform, architecture=excluded.architecture,
          app_version=excluded.app_version, last_seen=excluded.last_seen
        """,
        (client_id, platform, architecture, app_version, timestamp, timestamp),
    )


def _plan_response(plan: dict[str, Any], item: dict[str, Any] | None, *, cached: bool) -> dict[str, Any]:
    install_directory = None
    if item:
        strategy = (item.get("install_directory") or {}).get(plan["platform"])
        package_id = (item.get("package") or {}).get(plan["platform"])
        if strategy and package_id:
            install_directory = {**strategy, "package_id": package_id}
    return {**plan, "cached": cached, "install_directory": install_directory}


@app.get("/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "萌新安装管家 API",
        "ai_configured": bool(settings.api_key),
        "model": settings.ai_model,
    }


@app.get("/api/catalog")
async def catalog() -> dict[str, Any]:
    return {"items": public_catalog(), "slogan": "帮萌新把软件装明白。"}


@app.post("/api/software/parse")
async def parse_software(payload: ParseRequest) -> dict[str, Any]:
    item = find_software(payload.query)
    if item:
        return {"software": item["id"], "name": item["name"], "source": item["source"], "recognized_by": "catalog"}
    try:
        result = await extract_software(payload.query)
        name = str(result.get("name") or payload.query).strip()
        return {
            "software": name.casefold().replace(" ", "-"),
            "name": name,
            "source": result.get("package_type", "unknown"),
            "package_name": result.get("package_name") or name,
            "recognized_by": "ai",
        }
    except (AIUnavailable, json.JSONDecodeError, TypeError, ValueError):
        name = payload.query.removeprefix("我想装").removeprefix("安装").strip()
        return {"software": name.casefold().replace(" ", "-"), "name": name, "source": "unknown", "recognized_by": "fallback"}


@app.get("/api/versions")
async def versions(
    software: Annotated[str, Query(min_length=1, max_length=100)],
    platform: Annotated[str, Query(pattern="^(windows|macos|linux)$")],
    source: str | None = None,
) -> dict[str, Any]:
    return await get_versions(software, platform, source)


@app.post("/api/plans/generate")
async def generate_plan(payload: PlanRequest) -> dict[str, Any]:
    item = find_software(payload.software)
    name = item["name"] if item else payload.software
    cache_key = hashlib.sha256(
        f"{name}|{payload.version}|{payload.platform}|{payload.architecture}".encode()
    ).hexdigest()
    if not payload.force_refresh:
        cached = await asyncio.to_thread(db.fetch_one, "SELECT * FROM plans WHERE cache_key = ? AND status = 'active'", (cache_key,))
        if cached:
            await asyncio.to_thread(db.execute, "UPDATE plans SET use_count = use_count + 1, updated_at = ? WHERE id = ?", (now_iso(), cached["id"]))
            await asyncio.to_thread(_client_upsert, payload.client_id, payload.platform, payload.architecture, payload.app_version)
            return _plan_response(cached, item, cached=True)

    markdown, source = await generate_markdown(
        query=payload.query, name=name, version=payload.version,
        platform=payload.platform, architecture=payload.architecture, item=item,
    )
    script, shell = extract_script(markdown)
    plan_id, timestamp = str(uuid.uuid4()), now_iso()
    await asyncio.to_thread(
        db.execute,
        """
        INSERT INTO plans(id, cache_key, query, software, display_name, version, platform, architecture,
          markdown, script, script_shell, source, ai_model, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(cache_key) DO UPDATE SET markdown=excluded.markdown, script=excluded.script,
          script_shell=excluded.script_shell, source=excluded.source, ai_model=excluded.ai_model,
          status='active', updated_at=excluded.updated_at
        """,
        (plan_id, cache_key, payload.query, item["id"] if item else payload.software, name,
         payload.version, payload.platform, payload.architecture, markdown, script, shell,
         source, settings.ai_model if source == "ai" else "", timestamp, timestamp),
    )
    stored = await asyncio.to_thread(db.fetch_one, "SELECT * FROM plans WHERE cache_key = ?", (cache_key,))
    await asyncio.to_thread(_client_upsert, payload.client_id, payload.platform, payload.architecture, payload.app_version)
    return _plan_response(stored, item, cached=False)


@app.post("/api/feedback", status_code=201)
async def submit_feedback(payload: FeedbackRequest) -> dict[str, str]:
    if not await asyncio.to_thread(db.fetch_one, "SELECT id FROM plans WHERE id = ?", (payload.plan_id,)):
        raise HTTPException(status_code=404, detail="方案不存在")
    feedback_id = str(uuid.uuid4())
    await asyncio.to_thread(
        db.execute,
        "INSERT INTO feedback(id, plan_id, client_id, rating, comment, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (feedback_id, payload.plan_id, payload.client_id, payload.rating, payload.comment.strip(), now_iso()),
    )
    return {"id": feedback_id, "message": "收到，装得好不好我们都记下啦。"}


@app.get("/api/admin/summary", dependencies=[Depends(require_admin)])
async def admin_summary() -> dict[str, Any]:
    plans = await asyncio.to_thread(db.fetch_one, "SELECT COUNT(*) total, COALESCE(SUM(use_count),0) uses FROM plans")
    feedback = await asyncio.to_thread(db.fetch_one, "SELECT COUNT(*) total, SUM(rating='effective') effective, SUM(status='new') pending FROM feedback")
    users = await asyncio.to_thread(db.fetch_one, "SELECT COUNT(*) total FROM clients")
    return {"plans": plans, "feedback": feedback, "users": users}


@app.get("/api/admin/plans", dependencies=[Depends(require_admin)])
async def admin_plans(search: str = "", status: str = "", limit: int = Query(100, ge=1, le=500)) -> dict[str, Any]:
    clauses, params = [], []
    if search:
        clauses.append("(display_name LIKE ? OR version LIKE ? OR platform LIKE ?)")
        params.extend([f"%{search}%"] * 3)
    if status:
        clauses.append("status = ?")
        params.append(status)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = await asyncio.to_thread(db.fetch_all, f"SELECT * FROM plans {where} ORDER BY updated_at DESC LIMIT ?", tuple([*params, limit]))
    return {"items": rows}


@app.patch("/api/admin/plans/{plan_id}", dependencies=[Depends(require_admin)])
async def update_plan_status(plan_id: str, payload: StatusRequest) -> dict[str, str]:
    if payload.status not in {"active", "hidden", "archived"}:
        raise HTTPException(status_code=422, detail="方案状态无效")
    await asyncio.to_thread(db.execute, "UPDATE plans SET status = ?, updated_at = ? WHERE id = ?", (payload.status, now_iso(), plan_id))
    return {"status": payload.status}


@app.get("/api/admin/feedback", dependencies=[Depends(require_admin)])
async def admin_feedback(limit: int = Query(100, ge=1, le=500)) -> dict[str, Any]:
    rows = await asyncio.to_thread(
        db.fetch_all,
        """SELECT f.*, p.display_name, p.version, p.platform FROM feedback f
        JOIN plans p ON p.id = f.plan_id ORDER BY f.created_at DESC LIMIT ?""",
        (limit,),
    )
    return {"items": rows}


@app.patch("/api/admin/feedback/{feedback_id}", dependencies=[Depends(require_admin)])
async def update_feedback_status(feedback_id: str, payload: StatusRequest) -> dict[str, str]:
    if payload.status not in {"new", "reviewed", "resolved"}:
        raise HTTPException(status_code=422, detail="反馈状态无效")
    await asyncio.to_thread(db.execute, "UPDATE feedback SET status = ? WHERE id = ?", (payload.status, feedback_id))
    return {"status": payload.status}


@app.get("/api/admin/users", dependencies=[Depends(require_admin)])
async def admin_users(limit: int = Query(100, ge=1, le=500)) -> dict[str, Any]:
    rows = await asyncio.to_thread(db.fetch_all, "SELECT * FROM clients ORDER BY last_seen DESC LIMIT ?", (limit,))
    return {"items": rows}
