from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path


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


def call_claude_cli(system_prompt: str, user_message: str, model_name: str, timeout_seconds: int) -> str:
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
    return result.stdout


def call_anthropic(system_prompt: str, user_message: str, model_name: str, max_output_tokens: int) -> str:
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
    return "".join(block.text for block in message.content if hasattr(block, "text"))


def call_gemini(system_prompt: str, user_message: str, model_name: str, max_output_tokens: int, temperature: float) -> str:
    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        raise RuntimeError("google-genai package not installed") from exc

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not set")

    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=model_name,
        contents=user_message,
        config=types.GenerateContentConfig(
            system_instruction=system_prompt,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        ),
    )
    return response.text


def call_ollama(system_prompt: str, user_message: str, model_name: str, max_output_tokens: int, temperature: float, timeout_seconds: int) -> str:
    try:
        import requests
    except ImportError as exc:
        raise RuntimeError("requests package not installed") from exc

    base_url = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")
    response = requests.post(
        f"{base_url}/api/chat",
        json={
            "model": model_name,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_output_tokens,
            },
        },
        timeout=timeout_seconds,
    )
    response.raise_for_status()
    return response.json().get("message", {}).get("content", "")


def invoke_backend(
    backend: str,
    model_name: str,
    system_prompt: str,
    user_message: str,
    timeout_seconds: int,
    max_output_tokens: int,
    temperature: float,
) -> str:
    if backend == "manual_chat":
        raise RuntimeError("manual_chat backend cannot be executed automatically")
    if backend == "claude_cli":
        return call_claude_cli(system_prompt, user_message, model_name, timeout_seconds)
    if backend == "anthropic":
        return call_anthropic(system_prompt, user_message, model_name, max_output_tokens)
    if backend == "gemini":
        return call_gemini(system_prompt, user_message, model_name, max_output_tokens, temperature)
    if backend == "ollama":
        return call_ollama(system_prompt, user_message, model_name, max_output_tokens, temperature, timeout_seconds)
    raise RuntimeError(f"Unsupported backend: {backend}")
