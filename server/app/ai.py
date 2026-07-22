from __future__ import annotations

import json
from typing import Any

import httpx

from .settings import settings


class AIUnavailable(RuntimeError):
    pass


def completion_endpoint() -> str:
    base = settings.api_base_url.rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    if base.endswith("/v1"):
        return f"{base}/chat/completions"
    return f"{base}/v1/chat/completions"


async def chat_completion(
    messages: list[dict[str, str]], *, temperature: float = 0.1, max_tokens: int = 2400
) -> str:
    if not settings.api_key:
        raise AIUnavailable("DEEPSEEK_API_KEY 未配置")
    payload = {
        "model": settings.ai_model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    headers = {"Authorization": f"Bearer {settings.api_key}", "Content-Type": "application/json"}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(75.0, connect=15.0)) as client:
            response = await client.post(completion_endpoint(), headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()
        return data["choices"][0]["message"]["content"].strip()
    except (httpx.HTTPError, KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise AIUnavailable(f"AI 接口调用失败：{exc}") from exc


async def extract_software(query: str) -> dict[str, Any]:
    content = await chat_completion(
        [
            {
                "role": "system",
                "content": "你只提取用户想安装的软件。严格输出 JSON，不要 Markdown。字段：name、package_type（npm/pypi/github/maven/official/unknown）、package_name。",
            },
            {"role": "user", "content": query},
        ],
        max_tokens=200,
    )
    cleaned = content.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    return json.loads(cleaned)


async def suggest_versions(name: str, platform: str) -> list[str]:
    content = await chat_completion(
        [
            {
                "role": "system",
                "content": "给出软件最近三个稳定版本。严格输出 JSON 字符串数组，不含预览版、说明或 Markdown。",
            },
            {"role": "user", "content": f"软件：{name}\n平台：{platform}"},
        ],
        max_tokens=180,
    )
    cleaned = content.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    result = json.loads(cleaned)
    return [str(version) for version in result][:5]

