from __future__ import annotations

import asyncio
import base64
import html
import json
import locale
import os
import re
import subprocess
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlparse

import httpx

from .ai import AIUnavailable, suggest_versions
from .catalog import find_software
from .db import db
from .settings import settings


PRE_RELEASE = re.compile(
    r"(?:alpha|beta|rc|preview|dev|nightly|snapshot|canary|(?:^|[-.])m\d+\b)",
    re.I,
)
VERSION_TOKEN = re.compile(
    r"(?<!\d)(?:v|version[\s:_-]*)?"
    r"(\d{1,4}(?:[._]\d{1,4}){1,3}(?:[-+][0-9A-Za-z][0-9A-Za-z.-]*)?)(?!\d)",
    re.I,
)
DATE_LIKE_TOKEN = re.compile(
    r"^(?:19|20)\d{2}[._-](?:0?[1-9]|1[0-2])[._-](?:0?[1-9]|[12]\d|3[01])$"
)
VERSION_CONTEXT = re.compile(
    r"\b(?:latest|stable|current|version|release|released|download|build|更新|版本|发布|下载)\b",
    re.I,
)
WINGET_VERSION_LINE = re.compile(r"^v?\d+(?:\.\d+)+(?:[-+._][0-9A-Za-z]+)*$")
VERSION_PIPELINE = "official-platform-search-ai-v4"
OFFICIAL_SOURCES = {
    "node",
    "go",
    "npm",
    "pypi",
    "github",
    "maven",
    "official-page",
    "jetbrains",
}
PLATFORM_PATTERNS = {
    "windows": (
        re.compile(r"\bwindows\b", re.I),
        re.compile(r"\bwin(?:32|64)?\b", re.I),
        re.compile(r"\bpc\b", re.I),
        re.compile(r"(?:电脑版|Windows\s*版|桌面版)", re.I),
    ),
    "macos": (
        re.compile(r"\bmac(?:os)?\b", re.I),
        re.compile(r"\bos\s*x\b", re.I),
        re.compile(r"(?:Mac\s*版|苹果电脑版)", re.I),
    ),
    "linux": (
        re.compile(r"\blinux\b", re.I),
        re.compile(r"(?:Linux\s*版)", re.I),
    ),
}
MOBILE_PATTERN = re.compile(
    r"\b(?:android|ios|iphone|ipad|app\s*store|google\s*play|harmony(?:os)?)\b|"
    r"(?:安卓版|手机版|移动版|鸿蒙版)",
    re.I,
)


def _version_key(value: str) -> tuple[int, ...]:
    numbers = re.findall(r"\d+", value)
    return tuple(int(number) for number in numbers[:4])


def _normalize_version(value: Any) -> str:
    raw = html.unescape(str(value or "")).strip()
    if not raw or PRE_RELEASE.search(raw):
        return ""
    match = VERSION_TOKEN.search(raw)
    if not match:
        return ""
    normalized = match.group(1).replace("_", ".").strip(" .-_")
    return "" if PRE_RELEASE.search(normalized) else normalized


def _clean_versions(values: list[Any]) -> list[str]:
    unique = {_normalize_version(value) for value in values}
    unique.discard("")
    return sorted(unique, key=_version_key, reverse=True)[:12]


def _explicitly_versioned(raw: str, prefix: str) -> bool:
    return raw.casefold().startswith("v") or bool(
        re.search(r"(?:version|版本)\s*[:：]?\s*$", prefix, re.I)
    )


def _looks_like_non_version(raw: str, numeric: str, prefix: str) -> bool:
    if _explicitly_versioned(raw, prefix):
        return False
    if DATE_LIKE_TOKEN.fullmatch(numeric):
        return True
    parts = numeric.replace("_", ".").split(".")
    return len(parts) == 4 and all(part.isdigit() and 0 <= int(part) <= 255 for part in parts)


def _extract_versions_from_text(value: str) -> list[str]:
    if not value:
        return []
    candidates: list[str] = []
    searchable = value[:250_000]
    for match in VERSION_TOKEN.finditer(searchable):
        raw = match.group(0).strip()
        numeric = match.group(1).split("-", 1)[0].split("+", 1)[0]
        prefix = searchable[max(0, match.start() - 24):match.start()]
        if _looks_like_non_version(raw, numeric, prefix):
            continue
        candidates.append(raw)
    return _clean_versions(candidates)


def _result_text(result: dict[str, str]) -> str:
    return "\n".join([
        str(result.get("title") or ""),
        str(result.get("description") or ""),
        str(result.get("content") or "")[:12_000],
        str(result.get("url") or ""),
    ])


def _platform_relevant_results(
    results: list[dict[str, str]],
    platform: str,
) -> list[dict[str, str]]:
    patterns = PLATFORM_PATTERNS.get(platform, ())
    if not patterns:
        return results
    target_matches: list[tuple[int, int, dict[str, str]]] = []
    non_mobile: list[dict[str, str]] = []
    for index, result in enumerate(results):
        text = _result_text(result)
        relevance = sum(len(pattern.findall(text)) for pattern in patterns)
        if relevance:
            target_matches.append((relevance, -index, result))
        if not MOBILE_PATTERN.search(text):
            non_mobile.append(result)
    if target_matches:
        return [
            result
            for _, _, result in sorted(target_matches, key=lambda row: (row[0], row[1]), reverse=True)
        ]
    return non_mobile


def _extract_versions_from_search_results(
    results: list[dict[str, str]],
    platform: str = "",
) -> list[str]:
    scores: dict[str, int] = {}
    relevant_results = _platform_relevant_results(results, platform) if platform else results
    for result_index, result in enumerate(relevant_results[:8]):
        fields = [
            (str(result.get("title") or ""), 8),
            (str(result.get("description") or ""), 5),
            (str(result.get("content") or "")[:12_000], 1),
        ]
        for text, field_weight in fields:
            for match in VERSION_TOKEN.finditer(text):
                raw = match.group(0).strip()
                numeric = match.group(1).split("-", 1)[0].split("+", 1)[0]
                prefix = text[max(0, match.start() - 24):match.start()]
                if _looks_like_non_version(raw, numeric, prefix):
                    continue
                version = _normalize_version(raw)
                if not version:
                    continue
                context = text[max(0, match.start() - 72):min(len(text), match.end() + 72)]
                if platform:
                    platform_context = text[
                        max(0, match.start() - 32):min(len(text), match.end() + 32)
                    ]
                    target_nearby = any(
                        pattern.search(platform_context)
                        for pattern in PLATFORM_PATTERNS.get(platform, ())
                    )
                    if MOBILE_PATTERN.search(platform_context) and not target_nearby:
                        continue
                context_bonus = 8 if VERSION_CONTEXT.search(context) else 0
                platform_bonus = 12 if platform and target_nearby else 0
                rank_bonus = max(0, 6 - result_index)
                scores[version] = (
                    scores.get(version, 0)
                    + field_weight
                    + context_bonus
                    + platform_bonus
                    + rank_bonus
                )
    return sorted(
        scores,
        key=lambda version: (scores[version], _version_key(version)),
        reverse=True,
    )[:12]


def _strip_html(value: str) -> str:
    without_scripts = re.sub(r"<(?:script|style)\b[^>]*>.*?</(?:script|style)>", " ", value, flags=re.I | re.S)
    without_tags = re.sub(r"<[^>]+>", " ", without_scripts)
    return re.sub(r"\s+", " ", html.unescape(without_tags)).strip()


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=httpx.Timeout(15.0, connect=7.0),
        headers={"User-Agent": "MengxinInstallManager/1.0"},
        follow_redirects=True,
    )


async def _fetch_json(url: str, params: dict[str, str] | None = None) -> Any:
    async with _client() as client:
        response = await client.get(url, params=params)
        response.raise_for_status()
        return response.json()


async def _fetch_text(url: str, params: dict[str, str] | None = None) -> str:
    async with _client() as client:
        response = await client.get(url, params=params)
        response.raise_for_status()
        return response.text


async def _post_json(
    url: str,
    *,
    headers: dict[str, str],
    payload: dict[str, Any],
) -> Any:
    async with _client() as client:
        response = await client.post(url, headers=headers, json=payload)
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


def _collect_version_fields(value: Any) -> list[str]:
    versions: list[str] = []
    if isinstance(value, dict):
        for key, nested in value.items():
            if key.casefold() == "version" and isinstance(nested, (str, int, float)):
                versions.append(str(nested))
            else:
                versions.extend(_collect_version_fields(nested))
    elif isinstance(value, list):
        for nested in value:
            versions.extend(_collect_version_fields(nested))
    return versions


def _extract_official_page_versions(page: str, parser: str) -> list[str]:
    text = _strip_html(page)
    if parser == "wechat-download":
        download_versions = re.findall(
            r"(?:立即)?下载\s*(\d+\.\d+\.\d+)\b",
            text,
            re.I,
        )
        return _clean_versions(download_versions) or _extract_versions_from_text(text)
    if parser == "python-downloads":
        return _clean_versions(re.findall(
            r"\bPython\s+(\d+\.\d+\.\d+)\b",
            text,
            re.I,
        ))
    if parser == "docker-release-notes":
        return _clean_versions(re.findall(
            r"(?<![\d.])(\d+\.\d+\.\d+)\s+(?:\d{4}-\d{2}-\d{2}|Download Docker Desktop)\b",
            text,
            re.I,
        ))
    if parser == "mongodb-release-archive":
        return _clean_versions(re.findall(
            r"(?<![\d.])(\d+\.\d+(?:\.\d+)?)\s+Release Notes\b",
            text,
            re.I,
        ))
    if parser == "vscode-updates":
        navigation_end = text.find("View All Releases")
        release_navigation = text[:navigation_end] if navigation_end > 0 else text[:2_500]
        return _clean_versions(re.findall(
            r"(?<![\d.])(1\.\d{2,3}(?:\.\d+)?)(?![\d.])",
            release_navigation,
        ))
    return _extract_versions_from_text(text)


def _item_official_url(item: dict[str, Any] | None, platform: str) -> str:
    if not item:
        return ""
    platform_urls = item.get("official_urls") or {}
    return str(platform_urls.get(platform) or item.get("version_url") or item.get("official_url") or "")


def _source_url(
    source: str,
    name: str,
    item: dict[str, Any] | None,
    platform: str,
) -> str:
    if item:
        platform_url = _item_official_url(item, platform)
        if platform_url:
            return platform_url
        if item.get("version_url"):
            return str(item["version_url"])
        if source == "github" and item.get("repo"):
            return f"https://github.com/{item['repo']}/releases"
        if item.get("official_url"):
            return str(item["official_url"])
    if source == "node":
        return "https://nodejs.org/dist/"
    if source == "go":
        return "https://go.dev/dl/"
    if source == "npm":
        return f"https://www.npmjs.com/package/{quote(name, safe='@/')}"
    if source == "pypi":
        return f"https://pypi.org/project/{quote(name)}/"
    if source == "maven":
        return "https://central.sonatype.com/"
    return ""


async def _from_source(
    source: str,
    name: str,
    item: dict[str, Any] | None,
    platform: str,
) -> list[str]:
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
        releases: list[Any] = []
        try:
            releases = await _fetch_json(
                f"https://api.github.com/repos/{item['repo']}/releases",
                {"per_page": "30"},
            )
        except httpx.HTTPError:
            pass
        versions = _clean_versions([
            release.get("tag_name", "") for release in releases if isinstance(release, dict)
        ])
        if versions:
            return versions
        tags = await _fetch_json(
            f"https://api.github.com/repos/{item['repo']}/tags",
            {"per_page": "50"},
        )
        return _clean_versions([tag.get("name", "") for tag in tags if isinstance(tag, dict)])
    if source == "maven" and ":" in ((item or {}).get("version_name") or name):
        group, artifact = ((item or {}).get("version_name") or name).split(":", 1)
        data = await _fetch_json(
            "https://search.maven.org/solrsearch/select",
            {"q": f'g:"{group}" AND a:"{artifact}"', "rows": "30", "core": "gav", "wt": "json"},
        )
        return _clean_versions([doc.get("v", "") for doc in data.get("response", {}).get("docs", [])])
    if source == "jetbrains" and item and item.get("version_url"):
        data = await _fetch_json(
            "https://data.services.jetbrains.com/products/releases",
            {"code": "IIU,IIC", "type": "release"},
        )
        return _clean_versions(_collect_version_fields(data))
    if source == "official-page" and item:
        url = _item_official_url(item, platform)
        if not url:
            return []
        page = await _fetch_text(url)
        return _extract_official_page_versions(page, str(item.get("version_parser") or ""))
    return []


def _official_candidates(
    item: dict[str, Any] | None,
    requested_source: str | None,
) -> list[str]:
    candidates: list[str] = []
    if item:
        primary = str(item.get("version_source") or item.get("source") or "")
        if primary == "pypi-runtime":
            primary = "official-page"
        if primary == "official":
            primary = "official-page"
        if primary in OFFICIAL_SOURCES:
            candidates.append(primary)
    if requested_source in OFFICIAL_SOURCES and requested_source not in candidates:
        candidates.append(requested_source)
    return candidates


async def _from_official(
    name: str,
    item: dict[str, Any] | None,
    requested_source: str | None,
    platform: str,
) -> tuple[list[str], str, str]:
    for source in _official_candidates(item, requested_source):
        for attempt in range(2):
            try:
                versions = await _from_source(source, name, item, platform)
            except (httpx.HTTPError, KeyError, TypeError, ValueError):
                versions = []
            if versions:
                return versions, f"official:{source}", _source_url(source, name, item, platform)
            if attempt == 0:
                await asyncio.sleep(0.2)
    return [], "", ""


def _firecrawl_results(data: Any) -> list[dict[str, str]]:
    web_results = data.get("data", {}).get("web", []) if isinstance(data, dict) else []
    results: list[dict[str, str]] = []
    for result in web_results:
        if not isinstance(result, dict):
            continue
        results.append({
            "title": str(result.get("title") or ""),
            "description": str(result.get("description") or ""),
            "content": str(result.get("markdown") or ""),
            "url": _normalize_search_url(str(result.get("url") or "")),
        })
    return results


def _html_search_results(page: str, block_pattern: str) -> list[dict[str, str]]:
    results: list[dict[str, str]] = []
    for block in re.findall(block_pattern, page, flags=re.I | re.S)[:8]:
        href_match = re.search(
            r'<h2\b[^>]*>.*?<a\b[^>]*href=["\']((?:https?:)?//[^"\']+)',
            block,
            flags=re.I | re.S,
        ) or re.search(r'href=["\']((?:https?:)?//[^"\']+)', block, flags=re.I)
        text = _strip_html(block)
        if text:
            results.append({
                "title": text[:300],
                "description": text,
                "content": "",
                "url": _normalize_search_url(href_match.group(1)) if href_match else "",
            })
    return results


def _normalize_search_url(value: str) -> str:
    url = html.unescape(value).strip()
    if url.startswith("//"):
        url = f"https:{url}"
    parsed = urlparse(url)
    if parsed.netloc.casefold().endswith("duckduckgo.com") and parsed.path == "/l/":
        target = parse_qs(parsed.query).get("uddg", [""])[0]
        return unquote(target)
    if parsed.netloc.casefold().endswith("bing.com") and parsed.path == "/ck/a":
        target = parse_qs(parsed.query).get("u", [""])[0]
        if target.startswith("a1"):
            encoded = target[2:]
            try:
                padding = "=" * (-len(encoded) % 4)
                decoded = base64.urlsafe_b64decode(f"{encoded}{padding}").decode("utf-8")
                return _normalize_search_url(decoded)
            except (ValueError, UnicodeDecodeError):
                pass
    return url if parsed.scheme in {"http", "https"} else ""


async def _search_firecrawl(query: str) -> list[dict[str, str]]:
    if not settings.firecrawl_api_key:
        return []
    base_url = settings.firecrawl_api_url.rstrip("/")
    data = await _post_json(
        f"{base_url}/v2/search",
        headers={"Authorization": f"Bearer {settings.firecrawl_api_key}"},
        payload={
            "query": query,
            "limit": 6,
            "sources": ["web"],
            "scrapeOptions": {"formats": [{"type": "markdown"}]},
        },
    )
    return _firecrawl_results(data)


async def _search_bing(query: str) -> list[dict[str, str]]:
    page = await _fetch_text(
        "https://www.bing.com/search",
        {"q": query, "count": "8", "setlang": "en"},
    )
    return _html_search_results(page, r'<li\b[^>]*class=["\'][^"\']*\bb_algo\b[^"\']*["\'][^>]*>.*?</li>')


async def _search_duckduckgo(query: str) -> list[dict[str, str]]:
    page = await _fetch_text("https://html.duckduckgo.com/html/", {"q": query})
    return _html_search_results(page, r'<div\b[^>]*class=["\'][^"\']*\bresult\b[^"\']*["\'][^>]*>.*?</div>\s*</div>')


async def _from_web_search(
    name: str,
    platform: str,
) -> tuple[list[str], str, str]:
    platform_query = {
        "windows": "Windows PC 电脑版",
        "macos": "macOS Mac版",
        "linux": "Linux",
    }.get(platform, platform)
    query = f'"{name}" {platform_query} latest stable version 官方下载 official download'
    providers = [
        ("firecrawl", _search_firecrawl),
        ("bing", _search_bing),
        ("duckduckgo", _search_duckduckgo),
    ]
    for provider_name, provider in providers:
        try:
            results = await provider(query)
        except (httpx.HTTPError, KeyError, TypeError, ValueError):
            continue
        relevant_results = _platform_relevant_results(results, platform)
        versions = _extract_versions_from_search_results(relevant_results, platform)
        if versions:
            source_url = next(
                (result.get("url", "") for result in relevant_results if result.get("url")),
                "",
            )
            return versions, f"web-search:{provider_name}", source_url
    return [], "", ""


async def get_versions(name: str, platform: str, requested_source: str | None = None) -> dict[str, Any]:
    item = find_software(name)
    software_id = item["id"] if item else name.casefold().strip()
    source_hint = requested_source if requested_source in OFFICIAL_SOURCES else "auto"
    cache_key = f"{software_id}:{platform}:{VERSION_PIPELINE}:{source_hint}"
    cached = await asyncio.to_thread(db.get_version_cache, cache_key)
    if cached:
        source_url = _item_official_url(item, platform) if item and cached["source"].startswith("official:") else ""
        return {
            "software": software_id,
            "versions": cached["versions"],
            "stable": cached["stable"],
            "source": "cache",
            "source_detail": cached["source"],
            "source_url": source_url,
        }

    versions, source_detail, source_url = await _from_official(name, item, requested_source, platform)
    actual_source = "official" if versions else ""

    if not versions:
        versions, source_detail, source_url = await _from_web_search(name, platform)
        actual_source = "web-search" if versions else ""

    windows_package = (item.get("package") or {}).get("windows") if item else None
    if not versions and platform == "windows" and windows_package and item.get("install_kind") != "official":
        versions = await _from_winget(windows_package)
        if versions:
            actual_source = "winget"
            source_detail = "package-manager:winget"
            source_url = _item_official_url(item, platform)

    if not versions and item:
        versions = _clean_versions(list(item.get("versions", [])))
        if versions:
            actual_source = "catalog"
            source_detail = "catalog:snapshot"
            source_url = _item_official_url(item, platform)

    if not versions:
        try:
            versions = _clean_versions(await suggest_versions(name, platform))
            if versions:
                actual_source = "ai"
                source_detail = "ai:inference"
        except (AIUnavailable, json.JSONDecodeError, TypeError, ValueError):
            versions = []

    if not versions:
        versions = ["最新稳定版"]
        actual_source = "fallback"
        source_detail = "fallback:generic"

    stable = versions[0]
    expires_at = (datetime.now(UTC) + timedelta(hours=12)).isoformat()
    await asyncio.to_thread(
        db.set_version_cache,
        cache_key,
        software_id,
        source_detail or actual_source,
        versions,
        stable,
        expires_at,
    )
    return {
        "software": software_id,
        "versions": versions,
        "stable": stable,
        "source": actual_source,
        "source_detail": source_detail or actual_source,
        "source_url": source_url,
    }
