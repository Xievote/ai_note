"""多模型统一适配：OpenAI / DeepSeek / Qwen 走 OpenAI 兼容协议，Gemini 走兼容层并保留原生兜底。

只依赖 requests，不安装各家官方 SDK；API Key 由用户在设置页填写，绝不硬编码、不写入日志。
"""
from __future__ import annotations

import requests

from app.schemas import ProviderMeta

PROVIDERS: dict[str, dict[str, str]] = {
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
    },
    "deepseek": {
        "label": "DeepSeek",
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
    },
    "qwen": {
        "label": "Qwen 通义千问",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen-plus",
    },
    "gemini": {
        "label": "Google Gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "model": "gemini-2.0-flash",
    },
}

SYSTEM_PROMPT = "你是专业的笔记整理助手，请使用简体中文，忠于原文、不臆造内容。"


class LLMError(Exception):
    """对外暴露的可读错误。"""


def provider_meta_list() -> list[ProviderMeta]:
    return [
        ProviderMeta(key=k, label=v["label"], base_url=v["base_url"], model=v["model"])
        for k, v in PROVIDERS.items()
    ]


def resolve(provider: str | None, base_url: str | None, model: str | None) -> tuple[str, str, str]:
    key = (provider or "openai").strip().lower()
    meta = PROVIDERS.get(key)
    if not meta:
        raise LLMError(f"不支持的模型厂商：{provider}")
    return key, (base_url or "").strip() or meta["base_url"], (model or "").strip() or meta["model"]


def _openai_compatible(base: str, api_key: str, model: str,
                       prompt: str, system: str, timeout: int) -> str:
    url = base.rstrip("/") + "/chat/completions"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.3,
    }
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=timeout)
    except requests.exceptions.Timeout as exc:
        raise LLMError("请求超时，请检查网络或代理设置") from exc
    except requests.exceptions.RequestException as exc:
        raise LLMError(f"网络请求失败：{exc}") from exc

    if resp.status_code != 200:
        # 只回显响应体，避免把含密钥的 URL 带进错误信息
        raise LLMError(f"API 返回 {resp.status_code}：{resp.text[:300]}")
    try:
        return (resp.json()["choices"][0]["message"]["content"] or "").strip()
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise LLMError(f"无法解析模型响应：{resp.text[:300]}") from exc


def _gemini_native(api_key: str, model: str, prompt: str, system: str, timeout: int) -> str:
    """Gemini 原生 generateContent 兜底；密钥放在 header 而非 URL，避免泄漏。"""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}
    payload = {"contents": [{"parts": [{"text": f"{system}\n\n{prompt}"}]}]}
    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=timeout)
    except requests.exceptions.RequestException as exc:
        raise LLMError(f"Gemini 原生接口请求失败：{exc}") from exc
    if resp.status_code != 200:
        raise LLMError(f"Gemini 原生接口返回 {resp.status_code}：{resp.text[:300]}")
    try:
        return (resp.json()["candidates"][0]["content"]["parts"][0]["text"] or "").strip()
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise LLMError(f"无法解析 Gemini 响应：{resp.text[:300]}") from exc


def chat(provider: str, api_key: str, base_url: str, model: str,
         prompt: str, *, timeout: int = 120) -> str:
    if not api_key or not api_key.strip():
        raise LLMError("尚未填写 API Key，请到「设置」页填写密钥")
    prov, base, mdl = resolve(provider, base_url, model)
    if prov == "gemini":
        try:
            return _openai_compatible(base, api_key, mdl, prompt, SYSTEM_PROMPT, timeout)
        except LLMError as compat_err:
            try:
                return _gemini_native(api_key, mdl, prompt, SYSTEM_PROMPT, timeout)
            except LLMError as native_err:
                raise LLMError(
                    f"Gemini 兼容层失败（{compat_err}），原生接口也失败（{native_err}）"
                ) from native_err
    return _openai_compatible(base, api_key, mdl, prompt, SYSTEM_PROMPT, timeout)


def test_connection(provider: str, api_key: str, base_url: str, model: str) -> str:
    reply = chat(provider, api_key, base_url, model, "请只回复两个字：OK", timeout=30)
    return reply[:60]
