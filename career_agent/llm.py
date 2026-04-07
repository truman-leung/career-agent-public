# ==============================================================================
# Copyright (c) 2026 Truman Chi Yau Leung. All rights reserved.
# PROPRIETARY COMPILATION & ARCHITECTURE NOTICE
#
# This file is part of a system governed by the PolyForm Noncommercial 1.0.0
# License and the project Terms of Service.
#
# While the raw syntax may be AI-generated, the architectural compilation,
# API integrations, and systems design are proprietary.
#
# Execution requires an active, authenticated API connection to the backend
# service. Commercial use (including enterprise integration, revenue
# generation, or SaaS deployment) is strictly prohibited without a paid
# commercial agreement.
#
# See TERMS_OF_SERVICE.md and LICENSE.md for details.
# ==============================================================================
from __future__ import annotations

import base64
import os
import json
import shutil
import subprocess
import sys
import re
from pathlib import Path
from typing import Any, Dict


def _normalized_multimodal_images(images: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for item in images or []:
        if not isinstance(item, dict):
            continue
        data_base64 = str(item.get("data_base64") or "").strip()
        mime_type = str(item.get("mime_type") or "").strip()
        if not data_base64 or not mime_type:
            continue
        normalized.append(
            {
                "data_base64": data_base64,
                "mime_type": mime_type,
                "capture_role": str(item.get("capture_role") or ""),
            }
        )
    return normalized


def _ollama_supports_multimodal(model_name: str) -> bool:
    normalized = str(model_name or "").strip().casefold()
    if not normalized:
        return False
    supported_prefixes = (
        "gemma3",
        "gemma4",
        "llava",
        "moondream",
        "minicpm-v",
        "qwen2-vl",
        "qwen2.5-vl",
        "qwen3-vl",
        "llama3.2-vision",
        "bakllava",
    )
    return normalized.startswith(supported_prefixes) or "vision" in normalized or "-vl" in normalized


def backend_supports_multimodal(backend: str, model_name: str) -> bool:
    normalized_backend = str(backend or "").strip().casefold()
    if normalized_backend == "gemini":
        return bool(str(model_name or "").strip())
    if normalized_backend == "ollama":
        return _ollama_supports_multimodal(model_name)
    return False


def _usage_field(payload: Any, *names: str) -> Any:
    for name in names:
        if payload is None:
            return None
        if isinstance(payload, dict) and name in payload:
            return payload[name]
        if hasattr(payload, name):
            return getattr(payload, name)
    return None


def _recursive_usage_field(payload: Any, *names: str) -> Any:
    direct = _usage_field(payload, *names)
    if direct is not None:
        return direct
    if isinstance(payload, dict):
        for value in payload.values():
            nested = _recursive_usage_field(value, *names)
            if nested is not None:
                return nested
    if isinstance(payload, list):
        for value in payload:
            nested = _recursive_usage_field(value, *names)
            if nested is not None:
                return nested
    return None


def _usage_metadata(
    *,
    prompt_tokens: Any = None,
    completion_tokens: Any = None,
    usage_source: str,
    extra: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    prompt_known = prompt_tokens is not None
    completion_known = completion_tokens is not None
    usage_available = prompt_known and completion_known
    metadata: Dict[str, Any] = {
        "prompt_eval_count": int(prompt_tokens or 0) if prompt_known else 0,
        "eval_count": int(completion_tokens or 0) if completion_known else 0,
        "usage_available": usage_available,
        "usage_source": usage_source if usage_available else "unavailable",
        "usage_estimated": False,
    }
    if extra:
        metadata.update(extra)
    return metadata


def _estimate_token_count(text: str, model_name: str = "") -> int:
    rendered = str(text or "")
    if not rendered:
        return 0
    try:
        import tiktoken  # type: ignore

        try:
            encoding = tiktoken.encoding_for_model(model_name or "gpt-4o-mini")
        except Exception:
            encoding = tiktoken.get_encoding("cl100k_base")
        return len(encoding.encode(rendered))
    except Exception:
        # Cheap local fallback so we still preserve rough cost visibility when
        # native usage is unavailable and tiktoken is not installed.
        normalized = re.sub(r"\s+", " ", rendered).strip()
        if not normalized:
            return 0
        return max(1, int(round(len(normalized) / 4.0)))


def _with_estimated_usage(
    response: Dict[str, Any],
    *,
    system_prompt: str,
    user_message: str,
    model_name: str,
) -> Dict[str, Any]:
    payload = dict(response or {})
    metadata = dict(payload.get("metadata") or {})
    if metadata.get("usage_available"):
        metadata.setdefault("usage_estimated", False)
        payload["metadata"] = metadata
        return payload
    try:
        prompt_tokens = _estimate_token_count(f"{system_prompt}\n{user_message}", model_name)
        completion_tokens = _estimate_token_count(str(payload.get("text") or ""), model_name)
    except Exception:
        metadata.update(
            {
                "prompt_eval_count": int(metadata.get("prompt_eval_count", 0) or 0),
                "eval_count": int(metadata.get("eval_count", 0) or 0),
                "usage_available": False,
                "usage_source": "unavailable",
                "usage_estimated": False,
            }
        )
        payload["metadata"] = metadata
        return payload
    metadata.update(
        {
            "prompt_eval_count": prompt_tokens,
            "eval_count": completion_tokens,
            "usage_available": False,
            "usage_source": "estimated_local_tokenizer",
            "usage_estimated": True,
        }
    )
    payload["metadata"] = metadata
    return payload


def _find_claude_cli() -> str | None:
    on_path = shutil.which("claude")
    if on_path:
        return on_path
    candidates = sorted(
        (Path.home() / "Library/Application Support/Claude/claude-code").glob("*/claude.app/Contents/MacOS/claude"),
        reverse=True,
    )
    if candidates:
        return str(candidates[0])
    return None


def _extract_text_from_claude_cli_payload(payload: Any) -> str | None:
    if isinstance(payload, str):
        text = payload.strip()
        return text or None
    if isinstance(payload, dict):
        for key in ("result", "text", "content", "completion", "output", "message"):
            value = payload.get(key)
            text = _extract_text_from_claude_cli_payload(value)
            if text:
                return text
    if isinstance(payload, list):
        parts = [_extract_text_from_claude_cli_payload(item) for item in payload]
        joined = "\n".join(part for part in parts if part)
        return joined or None
    return None


def _parse_claude_cli_stdout(stdout: str) -> Dict[str, Any]:
    rendered = str(stdout or "").strip()
    if not rendered:
        raise RuntimeError("claude CLI returned no content")

    try:
        payload = json.loads(rendered)
    except json.JSONDecodeError:
        return {
            "text": rendered,
            "metadata": _usage_metadata(usage_source="unavailable"),
        }

    text = _extract_text_from_claude_cli_payload(payload) or rendered
    return {
        "text": text,
        "metadata": _usage_metadata(
            prompt_tokens=_recursive_usage_field(payload, "prompt_tokens", "input_tokens", "prompt_token_count"),
            completion_tokens=_recursive_usage_field(
                payload,
                "completion_tokens",
                "output_tokens",
                "candidates_token_count",
                "candidate_token_count",
            ),
            usage_source="claude_cli_native",
        ),
    }


def call_claude_cli(system_prompt: str, user_message: str, model_name: str, timeout_seconds: int) -> str:
    return call_claude_cli_with_metadata(system_prompt, user_message, model_name, timeout_seconds)["text"]


def call_claude_cli_with_metadata(
    system_prompt: str,
    user_message: str,
    model_name: str,
    timeout_seconds: int,
) -> Dict[str, Any]:
    claude_bin = _find_claude_cli()
    if not claude_bin:
        raise RuntimeError("claude CLI not found")
    oauth_token = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")
    if not oauth_token:
        raise RuntimeError("CLAUDE_CODE_OAUTH_TOKEN not set")

    env = os.environ.copy()
    env["CLAUDE_CODE_OAUTH_TOKEN"] = oauth_token
    cmd = [
        claude_bin,
        "--model",
        model_name,
        "--system-prompt",
        system_prompt,
        "--no-session-persistence",
        "--output-format",
        "json",
        "--tools",
        "",
        "-p",
    ]
    result = subprocess.run(
        cmd,
        input=user_message,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout_seconds,
        env=env,
    )
    if result.returncode != 0:
        raise RuntimeError(f"claude CLI failed: {result.stderr[:500] or result.stdout[:500]}")
    return _parse_claude_cli_stdout(result.stdout)


def call_anthropic(system_prompt: str, user_message: str, model_name: str, max_output_tokens: int) -> str:
    return call_anthropic_with_metadata(system_prompt, user_message, model_name, max_output_tokens)["text"]


def call_anthropic_with_metadata(
    system_prompt: str,
    user_message: str,
    model_name: str,
    max_output_tokens: int,
) -> Dict[str, Any]:
    try:
        import anthropic
    except ImportError as exc:
        raise RuntimeError("anthropic package not installed") from exc

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY not set")

    client = anthropic.Anthropic(api_key=api_key)
    message = client.messages.create(
        model=model_name,
        max_tokens=max_output_tokens,
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}],
    )
    usage = getattr(message, "usage", None)
    return {
        "text": "".join(block.text for block in message.content if hasattr(block, "text")),
        "metadata": _usage_metadata(
            prompt_tokens=_usage_field(usage, "input_tokens"),
            completion_tokens=_usage_field(usage, "output_tokens"),
            usage_source="anthropic_native",
        ),
    }


def call_gemini(system_prompt: str, user_message: str, model_name: str, max_output_tokens: int, temperature: float) -> str:
    return call_gemini_with_metadata(system_prompt, user_message, model_name, max_output_tokens, temperature)["text"]


def call_gemini_with_metadata(
    system_prompt: str,
    user_message: str,
    model_name: str,
    max_output_tokens: int,
    temperature: float,
    *,
    images: list[dict[str, Any]] | None = None,
) -> Dict[str, Any]:
    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        raise RuntimeError("google-genai package not installed") from exc

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not set")

    client = genai.Client(api_key=api_key)
    normalized_images = _normalized_multimodal_images(images)
    image_parts = [
        types.Part.from_bytes(
            data=base64.b64decode(item["data_base64"]),
            mime_type=item["mime_type"],
        )
        for item in normalized_images
    ]
    contents: Any = user_message if not image_parts else [user_message, *image_parts]
    response = client.models.generate_content(
        model=model_name,
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=system_prompt,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        ),
    )
    usage = getattr(response, "usage_metadata", None)
    return {
        "text": response.text,
        "metadata": _usage_metadata(
            prompt_tokens=_usage_field(usage, "prompt_token_count"),
            completion_tokens=_usage_field(usage, "candidates_token_count", "candidate_token_count"),
            usage_source="gemini_native",
            extra={
                "multimodal_used": bool(image_parts),
                "visual_snapshot_count": len(image_parts),
            },
        ),
    }


def call_ollama(
    system_prompt: str,
    user_message: str,
    model_name: str,
    max_output_tokens: int,
    temperature: float,
    timeout_seconds: int,
    *,
    base_url: str | None = None,
    context_window_tokens: int | None = None,
    flash_attention: bool | None = None,
    kv_cache_type: str | None = None,
    top_p: float | None = None,
    top_k: int | None = None,
    seed: int | None = None,
) -> str:
    return call_ollama_with_metadata(
        system_prompt,
        user_message,
        model_name,
        max_output_tokens,
        temperature,
        timeout_seconds,
        base_url=base_url,
        context_window_tokens=context_window_tokens,
        flash_attention=flash_attention,
        kv_cache_type=kv_cache_type,
        top_p=top_p,
        top_k=top_k,
        seed=seed,
    )["text"]


def call_ollama_with_metadata(
    system_prompt: str,
    user_message: str,
    model_name: str,
    max_output_tokens: int,
    temperature: float,
    timeout_seconds: int,
    *,
    base_url: str | None = None,
    context_window_tokens: int | None = None,
    flash_attention: bool | None = None,
    kv_cache_type: str | None = None,
    top_p: float | None = None,
    top_k: int | None = None,
    seed: int | None = None,
    images: list[dict[str, Any]] | None = None,
) -> Dict[str, Any]:
    try:
        import requests
    except ImportError as exc:
        raise RuntimeError("requests package not installed") from exc

    base_url = (base_url or os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")).rstrip("/")
    options: Dict[str, Any] = {
        "temperature": temperature,
        "num_predict": max_output_tokens,
    }
    if context_window_tokens is not None:
        options["num_ctx"] = int(context_window_tokens)
    if top_p is not None:
        options["top_p"] = float(top_p)
    if top_k is not None:
        options["top_k"] = int(top_k)
    if seed is not None:
        options["seed"] = int(seed)
    if flash_attention is not None:
        options["flash_attn"] = bool(flash_attention)
    if kv_cache_type:
        options["kv_cache_type"] = str(kv_cache_type)
    normalized_images = _normalized_multimodal_images(images)
    user_payload: Dict[str, Any] = {"role": "user", "content": user_message}
    if normalized_images:
        user_payload["images"] = [item["data_base64"] for item in normalized_images]

    response = requests.post(
        f"{base_url}/api/chat",
        json={
            "model": model_name,
            "messages": [
                {"role": "system", "content": system_prompt},
                user_payload,
            ],
            "stream": False,
            "options": options,
        },
        timeout=timeout_seconds,
    )
    response.raise_for_status()
    payload = response.json()
    text = _extract_ollama_text(payload)
    return {
        "text": text,
        "metadata": {
            "prompt_eval_count": int(payload.get("prompt_eval_count", 0) or 0),
            "eval_count": int(payload.get("eval_count", 0) or 0),
            "prompt_eval_duration": int(payload.get("prompt_eval_duration", 0) or 0),
            "eval_duration": int(payload.get("eval_duration", 0) or 0),
            "load_duration": int(payload.get("load_duration", 0) or 0),
            "total_duration": int(payload.get("total_duration", 0) or 0),
            "done_reason": payload.get("done_reason"),
            "usage_available": True,
            "usage_source": "ollama_native",
            "multimodal_used": bool(normalized_images),
            "visual_snapshot_count": len(normalized_images),
            "raw_payload": payload,
        },
    }


def _extract_ollama_text(payload: Any) -> str:
    if not isinstance(payload, dict):
        return ""
    message = payload.get("message")
    if isinstance(message, dict):
        content = message.get("content")
        text = _coerce_ollama_content_to_text(content)
        if text:
            return text
    response_text = payload.get("response")
    if isinstance(response_text, str):
        return response_text
    return ""


def _coerce_ollama_content_to_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                if item:
                    parts.append(item)
                continue
            if isinstance(item, dict):
                text = item.get("text")
                if isinstance(text, str) and text:
                    parts.append(text)
                    continue
                nested = item.get("content")
                if isinstance(nested, str) and nested:
                    parts.append(nested)
                    continue
        return "".join(parts)
    return str(content) if content is not None else ""


def call_openai_compatible(
    system_prompt: str,
    user_message: str,
    model_name: str,
    max_output_tokens: int,
    temperature: float,
    timeout_seconds: int,
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    response_format: Dict[str, Any] | None = None,
    extra_body: Dict[str, Any] | None = None,
) -> str:
    return call_openai_compatible_with_metadata(
        system_prompt,
        user_message,
        model_name,
        max_output_tokens,
        temperature,
        timeout_seconds,
        base_url=base_url,
        api_key=api_key,
        response_format=response_format,
        extra_body=extra_body,
    )["text"]


def call_openai_compatible_with_metadata(
    system_prompt: str,
    user_message: str,
    model_name: str,
    max_output_tokens: int,
    temperature: float,
    timeout_seconds: int,
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    response_format: Dict[str, Any] | None = None,
    extra_body: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError("openai package not installed") from exc

    client = OpenAI(
        base_url=base_url or os.environ.get("OPENAI_COMPATIBLE_BASE_URL", "http://localhost:8000/v1"),
        api_key=api_key or os.environ.get("OPENAI_COMPATIBLE_API_KEY", "local"),
    )
    request_payload: Dict[str, Any] = {
        "model": model_name,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ],
        "temperature": temperature,
        "max_tokens": max_output_tokens,
        "timeout": timeout_seconds,
    }
    if response_format:
        request_payload["response_format"] = response_format
    if extra_body:
        request_payload["extra_body"] = extra_body

    response = client.chat.completions.create(**request_payload)
    message = response.choices[0].message
    usage = getattr(response, "usage", None)
    if getattr(message, "content", None):
        text = str(message.content)
    elif getattr(message, "refusal", None):
        text = str(message.refusal)
    else:
        raise RuntimeError("OpenAI-compatible backend returned no content.")
    return {
        "text": text,
        "metadata": _usage_metadata(
            prompt_tokens=_usage_field(usage, "prompt_tokens"),
            completion_tokens=_usage_field(usage, "completion_tokens"),
            usage_source="openai_native",
        ),
    }


def resolve_runtime_settings(config: Dict[str, Any], role: str, backend: str | None = None, model_name: str | None = None) -> Dict[str, Any]:
    if role not in {"curator", "strategist"}:
        raise ValueError(f"Unsupported role: {role}")
    legacy_key = role
    llm_key = f"{role}_llm"
    legacy_cfg = dict(config.get(legacy_key, {}))
    llm_cfg = dict(config.get(llm_key, {}))
    merged = dict(legacy_cfg)
    merged.update(llm_cfg)
    merged["backend"] = backend or merged.get("backend")
    merged["model"] = model_name or merged.get("model")
    return merged


def invoke_backend(
    backend: str,
    model_name: str,
    system_prompt: str,
    user_message: str,
    timeout_seconds: int,
    max_output_tokens: int,
    temperature: float,
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    response_format: Dict[str, Any] | None = None,
    extra_body: Dict[str, Any] | None = None,
) -> str:
    return invoke_backend_with_metadata(
        backend,
        model_name,
        system_prompt,
        user_message,
        timeout_seconds,
        max_output_tokens,
        temperature,
        base_url=base_url,
        api_key=api_key,
        response_format=response_format,
        extra_body=extra_body,
    )["text"]


def invoke_backend_with_metadata(
    backend: str,
    model_name: str,
    system_prompt: str,
    user_message: str,
    timeout_seconds: int,
    max_output_tokens: int,
    temperature: float,
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    response_format: Dict[str, Any] | None = None,
    extra_body: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    if backend == "manual_chat":
        raise RuntimeError("manual_chat backend cannot be executed automatically")
    if backend == "claude_cli":
        response = call_claude_cli_with_metadata(system_prompt, user_message, model_name, timeout_seconds)
        return _with_estimated_usage(response, system_prompt=system_prompt, user_message=user_message, model_name=model_name)
    if backend == "anthropic":
        response = call_anthropic_with_metadata(system_prompt, user_message, model_name, max_output_tokens)
        return _with_estimated_usage(response, system_prompt=system_prompt, user_message=user_message, model_name=model_name)
    if backend == "gemini":
        response = call_gemini_with_metadata(system_prompt, user_message, model_name, max_output_tokens, temperature)
        return _with_estimated_usage(response, system_prompt=system_prompt, user_message=user_message, model_name=model_name)
    if backend == "ollama":
        response = call_ollama_with_metadata(
            system_prompt,
            user_message,
            model_name,
            max_output_tokens,
            temperature,
            timeout_seconds,
            base_url=base_url,
            context_window_tokens=(
                int(extra_body["context_window_tokens"]) if extra_body and extra_body.get("context_window_tokens") is not None else None
            ),
            flash_attention=(
                bool(extra_body["flash_attention"]) if extra_body and extra_body.get("flash_attention") is not None else None
            ),
            kv_cache_type=(str(extra_body.get("kv_cache_type")) if extra_body and extra_body.get("kv_cache_type") else None),
            top_p=(float(extra_body["top_p"]) if extra_body and extra_body.get("top_p") is not None else None),
            top_k=(int(extra_body["top_k"]) if extra_body and extra_body.get("top_k") is not None else None),
            seed=(int(extra_body["seed"]) if extra_body and extra_body.get("seed") is not None else None),
        )
        return _with_estimated_usage(response, system_prompt=system_prompt, user_message=user_message, model_name=model_name)
    if backend == "openai_compatible":
        response = call_openai_compatible_with_metadata(
            system_prompt,
            user_message,
            model_name,
            max_output_tokens,
            temperature,
            timeout_seconds,
            base_url=base_url,
            api_key=api_key,
            response_format=response_format,
            extra_body=extra_body,
        )
        return _with_estimated_usage(response, system_prompt=system_prompt, user_message=user_message, model_name=model_name)
    raise RuntimeError(f"Unsupported backend: {backend}")


def invoke_multimodal_backend_with_metadata(
    backend: str,
    model_name: str,
    system_prompt: str,
    user_message: str,
    timeout_seconds: int,
    max_output_tokens: int,
    temperature: float,
    *,
    images: list[dict[str, Any]] | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    response_format: Dict[str, Any] | None = None,
    extra_body: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    normalized_images = _normalized_multimodal_images(images)
    if not normalized_images or not backend_supports_multimodal(backend, model_name):
        response = invoke_backend_with_metadata(
            backend,
            model_name,
            system_prompt,
            user_message,
            timeout_seconds,
            max_output_tokens,
            temperature,
            base_url=base_url,
            api_key=api_key,
            response_format=response_format,
            extra_body=extra_body,
        )
        metadata = dict(response.get("metadata") or {})
        metadata.setdefault("multimodal_used", False)
        metadata.setdefault("visual_snapshot_count", 0)
        response["metadata"] = metadata
        return response
    if backend == "gemini":
        response = call_gemini_with_metadata(
            system_prompt,
            user_message,
            model_name,
            max_output_tokens,
            temperature,
            images=normalized_images,
        )
        return _with_estimated_usage(response, system_prompt=system_prompt, user_message=user_message, model_name=model_name)
    if backend == "ollama":
        response = call_ollama_with_metadata(
            system_prompt,
            user_message,
            model_name,
            max_output_tokens,
            temperature,
            timeout_seconds,
            base_url=base_url,
            context_window_tokens=(
                int(extra_body["context_window_tokens"]) if extra_body and extra_body.get("context_window_tokens") is not None else None
            ),
            flash_attention=(
                bool(extra_body["flash_attention"]) if extra_body and extra_body.get("flash_attention") is not None else None
            ),
            kv_cache_type=(str(extra_body.get("kv_cache_type")) if extra_body and extra_body.get("kv_cache_type") else None),
            top_p=(float(extra_body["top_p"]) if extra_body and extra_body.get("top_p") is not None else None),
            top_k=(int(extra_body["top_k"]) if extra_body and extra_body.get("top_k") is not None else None),
            seed=(int(extra_body["seed"]) if extra_body and extra_body.get("seed") is not None else None),
            images=normalized_images,
        )
        return _with_estimated_usage(response, system_prompt=system_prompt, user_message=user_message, model_name=model_name)
    return invoke_backend_with_metadata(
        backend,
        model_name,
        system_prompt,
        user_message,
        timeout_seconds,
        max_output_tokens,
        temperature,
        base_url=base_url,
        api_key=api_key,
        response_format=response_format,
        extra_body=extra_body,
    )
