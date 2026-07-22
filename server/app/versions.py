from __future__ import annotations

import asyncio
import json
import locale
import os
import re
import subprocess
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote

import httpx

from .ai import AIUnavailable, suggest_versions
from .catalog import find_software
from .db import db


PRE_RELEASE = re.compile(r"(?:alpha|beta|rc|preview|dev|nightly|snapshot)", re.I)
WINGET_VERSION_LINE = re.compile(r"^v?\d+(?:\.\d+)+(?:[-+._][0-9A-Za-z]+)*$")


def _version_key(value: str) -> tuple[int, ...]:
    numbers = re.findall(r"\d+", value)
    return tuple(int(number) for number in numbers[:4])


def _clean_versions(values: list[str]) -> list[str]:
    unique = {value.lstrip("v").strip() for value in values if value and not PRE_RELEASE.search(value)}
    return sorted(unique, key=_version_key, reverse=True)[:12]


async def _fetch_json(url: str, params: dict[str, str] | None = None) -> Any:
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(12.0, connect=6.0),
        headers={"User-Agent": "ZhuangLeMa/1.0"},
        follow_redirects=True,
    ) as client:
        response = await client.get(url, params=params)
        response.raise_for_status()
        return response.json()


def _decode_command_output(value: bytes) -> str:
    encodings = ["utf-8", locale.getpreferredencoding(False), "mbcs", "gb18030"]
    for encoding in dict.fromkeys(encodings):
        try:
            return value.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            continue
    return value.decode("utf-8", errors="replace")


def _parse_winget_versions(output: str) -> list[str]:
    return _clean_versions([
        line.strip() for line in output.splitlines()
        if WINGET_VERSION_LINE.fullmatch(line.strip())
    ])


def _run_winget(package_id: str) -> list[str]:
    if os.name != "nt" or not package_id:
        return []
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        result = subprocess.run(
            [
                "winget", "show", "--id", package_id, "--exact", "--versions",
                "--source", "winget", "--accept-source-agreements", "--disable-interactivity",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=20,
            creationflags=creationflags,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if result.returncode != 0:
        return []
    return _parse_winget_versions(_decode_command_output(result.stdout))


async def _from_winget(package_id: str) -> list[str]:
    return await asyncio.to_thread(_run_winget, package_id)


async def _from_source(source: str, name: str, item: dict[str, Any] | None) -> list[str]:
    if source == "winget" and item:
        return await _from_winget((item.get("package") or {}).get("windows", ""))
    if source == "node":
        data = await _fetch_json("https://nodejs.org/dist/index.json")
        return _clean_versions([release.get("version", "") for release in data])
    if source == "go":
        data = await _fetch_json("https://go.dev/dl/", {"mode": "json", "include": "all"})
        return _clean_versions([release.get("version", "").removeprefix("go") for release in data])
    if source == "npm":
        data = await _fetch_json(f"https://registry.npmjs.org/{quote(name, safe='@/')}")
        return _clean_versions(list(data.get("versions", {}).keys()))
    if source == "pypi":
        data = await _fetch_json(f"https://pypi.org/pypi/{quote(name)}/json")
        return _clean_versions(list(data.get("releases", {}).keys()))
    if source == "github" and item and item.get("repo"):
        data = await _fetch_json(f"https://api.github.com/repos/{item['repo']}/releases", {"per_page": "20"})
        return _clean_versions([release.get("tag_name", "") for release in data])
    if source == "maven" and ":" in ((item or {}).get("version_name") or name):
        group, artifact = ((item or {}).get("version_name") or name).split(":", 1)
        data = await _fetch_json(
            "https://search.maven.org/solrsearch/select",
            {"q": f'g:"{group}" AND a:"{artifact}"', "rows": "20", "core": "gav", "wt": "json"},
        )
        return _clean_versions([doc.get("v", "") for doc in data.get("response", {}).get("docs", [])])
    return list(item.get("versions", [])) if item else []


async def get_versions(name: str, platform: str, requested_source: str | None = None) -> dict[str, Any]:
    item = find_software(name)
    software_id = item["id"] if item else name.casefold().strip()
    windows_package = (item.get("package") or {}).get("windows") if item else None
    source = "winget" if platform == "windows" and windows_package and item.get("install_kind") != "official" else requested_source or (item.get("source") if item else "unknown")
    if source in {"pypi-runtime", "official"}:
        source = "static"
    cache_key = f"{software_id}:{platform}:{source}"
    cached = await asyncio.to_thread(db.get_version_cache, cache_key)
    if cached:
        return {"software": software_id, "versions": cached["versions"], "stable": cached["stable"], "source": "cache", "source_detail": cached["source"]}

    versions: list[str] = []
    actual_source = source
    try:
        versions = await _from_source(source, name, item)
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        versions = []
    if not versions and item and source != "winget":
        versions = list(item.get("versions", []))
        actual_source = "catalog"
    if not versions and source == "winget":
        versions = ["最新稳定版"]
        actual_source = "winget-fallback"
    if not versions:
        try:
            versions = await suggest_versions(name, platform)
            actual_source = "ai"
        except (AIUnavailable, json.JSONDecodeError, TypeError):
            versions = ["最新稳定版"]
            actual_source = "fallback"

    versions = _clean_versions(versions) or versions[:5]
    stable = versions[0]
    expires_at = (datetime.now(UTC) + timedelta(hours=12)).isoformat()
    await asyncio.to_thread(
        db.set_version_cache, cache_key, software_id, actual_source, versions, stable, expires_at
    )
    return {"software": software_id, "versions": versions, "stable": stable, "source": actual_source}
