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

import asyncio
import json
import queue
import threading
import time
import sys
from urllib import error as urllib_error
from urllib import request as urllib_request
from abc import ABC, abstractmethod
from dataclasses import dataclass
from concurrent.futures import Future
from typing import Any, Dict, Iterable, List, Optional


class BrowserBackendError(RuntimeError):
    """Raised when the configured browser backend cannot satisfy a request."""


MIN_SUPPORTED_PYTHON = (3, 10)
RECOMMENDED_PYTHON = "3.11+"
MCP_LINK_COLLECTION_LIMIT = 200
MCP_SELECTOR_MATCH_LIMIT = 3
GENERIC_LINK_LABELS = (
    "apply",
    "apply now",
    "apply today",
    "view job",
    "view role",
    "view opening",
    "job details",
    "details",
    "learn more",
    "see details",
    "read more",
    "open",
    "apply for this job",
)

SMART_LINK_COLLECTOR_JS = r"""
(options = {}) => {
    const normalize = (value) => (value || '').replace(/\s+/g, ' ').trim();
    const genericLabels = new Set(%s);
    const maxItems = Math.max(0, Number(options.limit || 0));
    const isVisible = (node) => {
        if (!node) return false;
        const doc = node.ownerDocument || document;
        const view = doc.defaultView || window;
        const style = view.getComputedStyle(node);
        if (!style || style.display === 'none' || style.visibility === 'hidden') return false;
        const rect = node.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0;
    };
    const titleTextFor = (container, fallbackNode) => {
        if (!container) return '';
        const selectors = [
            'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
            '[data-automation-id="jobTitle"]',
            '[data-automation-id="jobPostingTitle"]',
            '[data-automation-id="jobResultsItem"] [data-automation-id="jobTitle"]',
            '[class*="job-title"]',
            '[class*="job_title"]',
            '[class*="role-title"]',
            '[class*="role_title"]',
            '[class*="opening-title"]',
            '[class*="posting-title"]',
            '[class*="position-title"]',
            '[class*="title"]',
        ];
        for (const selector of selectors) {
            let nodes = [];
            try {
                nodes = Array.from(container.querySelectorAll(selector));
            } catch {
                nodes = [];
            }
            for (const node of nodes) {
                if (node === fallbackNode || !isVisible(node)) continue;
                const text = normalize(
                    node.innerText || node.textContent || node.getAttribute('aria-label') || node.getAttribute('title') || ''
                );
                if (!text) continue;
                if (text.length < 4 && !/[A-Z]/.test(text)) continue;
                return text;
            }
        }
        return '';
    };
    const scoreText = (text, enriched) => {
        const normalized = normalize(text);
        const lower = normalized.toLowerCase();
        const generic = genericLabels.has(lower) || normalized.length < 6;
        return (enriched ? 1000 : 0) + (generic ? 0 : 200) + normalized.length;
    };
    const results = new Map();
    let genericLabelCount = 0;
    let contextEnrichedCount = 0;
    for (const node of Array.from(document.querySelectorAll('a[href]'))) {
        if (!isVisible(node)) continue;
        const href = normalize(node.getAttribute('href') || node.href || '');
        let text = normalize(node.innerText || node.textContent || node.getAttribute('aria-label') || node.getAttribute('title') || '');
        if (!href || !text || href.startsWith('javascript:')) continue;
        const lowerText = text.toLowerCase();
        const generic = genericLabels.has(lowerText) || text.length < 6;
        let enriched = false;
        if (generic) {
            genericLabelCount += 1;
            const container = node.closest(
                'article, li, tr, section, div.opening, tr.job-post, div.posting, li.opening-job, [data-automation-id="jobResultsItem"], [data-automation-id="compositeContainer"], [class*="card"], [class*="item"], [class*="job"], [class*="role"], [class*="opening"], [class*="position"]'
            );
            const headingText = titleTextFor(container, node);
            if (headingText && headingText.toLowerCase() !== lowerText) {
                text = `[${headingText}] ${text}`;
                enriched = true;
                contextEnrichedCount += 1;
            }
        }
        const item = { href, text, context_enriched: enriched };
        const existing = results.get(href);
        if (!existing || scoreText(text, enriched) > scoreText(existing.text, Boolean(existing.context_enriched))) {
            results.set(href, item);
        }
        if (maxItems > 0 && results.size >= maxItems) break;
    }
    const items = Array.from(results.values());
    const meaningfulLinkCount = items.filter((item) => {
        const normalized = normalize(item.text);
        return Boolean(item.context_enriched) || !genericLabels.has(normalized.toLowerCase());
    }).length;
    return {
        items,
        generic_label_count: genericLabelCount,
        context_enriched_count: contextEnrichedCount,
        meaningful_link_count: meaningfulLinkCount,
    };
}
""" % json.dumps(list(GENERIC_LINK_LABELS), ensure_ascii=False)


class BrowserSession(ABC):
    @abstractmethod
    def navigate(self, url: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def close(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def current_url(self) -> str:
        raise NotImplementedError

    @abstractmethod
    def title(self) -> str:
        raise NotImplementedError

    @abstractmethod
    def wait_for_timeout(self, timeout_ms: int) -> None:
        raise NotImplementedError

    @abstractmethod
    def collect_links(self) -> List[Dict[str, str]]:
        raise NotImplementedError

    @abstractmethod
    def click_first_visible(self, selectors: Iterable[str], timeout_ms: int) -> Optional[str]:
        raise NotImplementedError

    @abstractmethod
    def body_text(self) -> str:
        raise NotImplementedError

    @abstractmethod
    def extract_text_candidates(self, selectors: Iterable[str]) -> List[Dict[str, str]]:
        raise NotImplementedError

    @abstractmethod
    def first_text(self, selectors: Iterable[str], timeout_ms: int = 500) -> Optional[str]:
        raise NotImplementedError

    @abstractmethod
    def read_text(self, selector: str, timeout_ms: int = 750) -> Optional[str]:
        raise NotImplementedError

    @abstractmethod
    def snapshot_text(self, max_chars: int) -> str:
        raise NotImplementedError

    @abstractmethod
    def capture_visual_snapshot(
        self,
        *,
        capture_role: str,
        image_format: str = "jpeg",
        quality: int = 60,
        max_bytes: int = 524288,
    ) -> Dict[str, Any] | None:
        raise NotImplementedError

    @abstractmethod
    def run_code_text(self, code: str) -> str:
        raise NotImplementedError

    @abstractmethod
    def html_text(self) -> str:
        raise NotImplementedError

    @abstractmethod
    def frame_urls(self) -> List[str]:
        raise NotImplementedError

    @abstractmethod
    def recent_network_activity(self) -> List[Dict[str, Any]]:
        raise NotImplementedError


class BrowserRuntime(ABC):
    @abstractmethod
    def new_page(self) -> BrowserSession:
        raise NotImplementedError

    @abstractmethod
    def reboot(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def close(self) -> None:
        raise NotImplementedError


def _tool_text(result: Any) -> str:
    content = getattr(result, "content", None)
    if isinstance(content, str):
        return content.strip()

    parts: List[str] = []
    for item in content or []:
        if isinstance(item, dict):
            text = item.get("text")
        else:
            text = getattr(item, "text", None)
        if text:
            parts.append(str(text))
    if parts:
        return "\n".join(parts).strip()

    structured = getattr(result, "structuredContent", None)
    if structured is None:
        structured = getattr(result, "structured_content", None)
    if structured is not None:
        return json.dumps(structured, ensure_ascii=False)
    return ""


def _extract_run_code_result(text: str) -> str:
    marker = "### Result"
    if marker not in text:
        return text.strip()
    result = text.split(marker, 1)[1].lstrip()
    if "\n### " in result:
        result = result.split("\n### ", 1)[0]
    result = result.strip()
    if result.startswith("```") and result.endswith("```"):
        lines = result.splitlines()
        if len(lines) >= 3:
            result = "\n".join(lines[1:-1]).strip()
    try:
        decoded = json.loads(result)
    except Exception:
        return result
    if isinstance(decoded, str):
        return decoded
    return json.dumps(decoded, ensure_ascii=False)


def _parse_json_payload(text: str, *, fallback: Any) -> Any:
    if not text:
        return fallback
    try:
        return json.loads(text)
    except Exception:
        return fallback


def format_python_version(version_info: tuple[int, ...] | None = None) -> str:
    parts = version_info or tuple(sys.version_info[:3])
    return ".".join(str(part) for part in parts[:3])


def python_version_supported(version_info: tuple[int, ...] | None = None) -> bool:
    parts = version_info or tuple(sys.version_info[:3])
    return tuple(parts[:2]) >= MIN_SUPPORTED_PYTHON


def probe_playwright_mcp_http_endpoint(mcp_url: str, timeout_seconds: int = 5) -> Dict[str, Any]:
    request = urllib_request.Request(
        mcp_url,
        data=b"{}",
        method="POST",
        headers={
            "content-type": "application/json",
            "accept": "application/json, text/event-stream",
        },
    )
    result: Dict[str, Any] = {
        "reachable": False,
        "streamable_http": False,
        "status_code": 0,
        "detail": "",
    }
    try:
        with urllib_request.urlopen(request, timeout=timeout_seconds) as response:
            body = response.read().decode("utf-8", "replace")
            result["reachable"] = True
            result["status_code"] = int(response.status)
            result["detail"] = body[:300]
            result["streamable_http"] = True
            return result
    except urllib_error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        detail = body[:300]
        result["reachable"] = True
        result["status_code"] = int(exc.code)
        result["detail"] = detail
        if exc.code in {400, 406} and (
            "text/event-stream" in detail
            or "Parse error" in detail
            or "jsonrpc" in detail
            or "Invalid request" in detail
        ):
            result["streamable_http"] = True
        return result
    except urllib_error.URLError as exc:
        result["detail"] = str(getattr(exc, "reason", exc))
        return result


def _diagnose_startup_error(exc: Exception, mcp_url: str, timeout_seconds: int) -> BrowserBackendError:
    if not python_version_supported():
        return BrowserBackendError(
            f"Playwright MCP support requires Python >= 3.10; current runtime is {format_python_version()}. "
            f"Use a dedicated Curator runtime such as .venv-curator with Python {RECOMMENDED_PYTHON}."
        )
    probe = probe_playwright_mcp_http_endpoint(mcp_url, timeout_seconds=min(timeout_seconds, 5))
    if not probe.get("reachable"):
        return BrowserBackendError(
            f"Could not reach Playwright MCP at {mcp_url}. "
            f"Endpoint detail: {probe.get('detail') or 'connection failed'}."
        )
    if not probe.get("streamable_http"):
        return BrowserBackendError(
            f"Playwright MCP endpoint at {mcp_url} is reachable but did not look like a streamable HTTP MCP endpoint. "
            f"HTTP {probe.get('status_code')}: {probe.get('detail') or 'unexpected response'}."
        )
    return BrowserBackendError(
        f"Playwright MCP endpoint at {mcp_url} is reachable and looks like streamable HTTP, "
        f"but SDK session initialization failed: {exc}"
    )


class PlaywrightMcpClient:
    def __init__(self, mcp_url: str, timeout_seconds: int = 30) -> None:
        self.mcp_url = mcp_url
        self.timeout_seconds = timeout_seconds
        self._request_queue: "queue.Queue[tuple[str, Any, Future[Any]]]" = queue.Queue()
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._startup_error: Exception | None = None

    def start(self) -> "PlaywrightMcpClient":
        self._thread = threading.Thread(target=self._thread_main, name="playwright-mcp-client", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=self.timeout_seconds)
        if self._startup_error is not None:
            raise BrowserBackendError(str(self._startup_error)) from self._startup_error
        if not self._ready.is_set():
            raise BrowserBackendError("Timed out while initializing the Playwright MCP session.")
        return self

    def _thread_main(self) -> None:
        asyncio.run(self._worker())

    async def _worker(self) -> None:
        if not python_version_supported():
            self._startup_error = BrowserBackendError(
                f"Playwright MCP support requires Python >= 3.10; current runtime is {format_python_version()}. "
                f"Use a dedicated Curator runtime such as .venv-curator with Python {RECOMMENDED_PYTHON}."
            )
            self._ready.set()
            return
        try:
            import httpx
            from mcp import ClientSession
            from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client
        except ImportError as exc:
            self._startup_error = BrowserBackendError(
                "Playwright MCP support requires the 'mcp' and 'httpx' packages. "
                "Install them in a supported Curator runtime before using browser.backend=playwright_mcp."
            )
            self._ready.set()
            return

        try:
            timeout = httpx.Timeout(self.timeout_seconds, read=self.timeout_seconds)
            http_client = create_mcp_http_client(timeout=timeout)
            async with http_client:
                async with streamable_http_client(url=self.mcp_url, http_client=http_client) as streams:
                    read_stream, write_stream, _ = streams
                    async with ClientSession(read_stream, write_stream) as session:
                        await session.initialize()
                        self._ready.set()
                        await self._serve_requests(session)
        except Exception as exc:
            if not self._ready.is_set():
                self._startup_error = _diagnose_startup_error(exc, self.mcp_url, self.timeout_seconds)
                self._ready.set()
                return
            while not self._request_queue.empty():
                try:
                    _, _, future = self._request_queue.get_nowait()
                except queue.Empty:
                    break
                future.set_exception(BrowserBackendError(str(exc)))

    async def _serve_requests(self, session: Any) -> None:
        while True:
            action, payload, future = await asyncio.to_thread(self._request_queue.get)
            if action == "shutdown":
                future.set_result(None)
                break
            if action != "call_tool":
                future.set_exception(BrowserBackendError(f"Unsupported MCP worker action: {action}"))
                continue
            name, arguments = payload
            try:
                result = await asyncio.wait_for(
                    session.call_tool(name, arguments or {}),
                    timeout=self.timeout_seconds,
                )
            except Exception as exc:
                future.set_exception(BrowserBackendError(str(exc)))
            else:
                future.set_result(result)

    def close(self) -> None:
        if self._thread is None:
            return
        future: Future[Any] = Future()
        self._request_queue.put(("shutdown", None, future))
        try:
            future.result(timeout=self.timeout_seconds)
        finally:
            self._thread.join(timeout=self.timeout_seconds)
            self._thread = None

    def call_tool(self, name: str, arguments: Dict[str, Any] | None = None) -> Any:
        if not self._ready.is_set():
            raise BrowserBackendError("Playwright MCP session has not been initialized.")
        future: Future[Any] = Future()
        self._request_queue.put(("call_tool", (name, arguments or {}), future))
        return future.result(timeout=self.timeout_seconds + 5)


class PlaywrightMcpBrowserRuntime(BrowserRuntime):
    def __init__(self, config: Dict[str, Any]) -> None:
        browser_cfg = dict(config.get("browser", {}))
        self.mcp_url = str(browser_cfg.get("mcp_url") or "").strip()
        self.timeout_seconds = int(browser_cfg.get("timeout_seconds", 30))
        self.snapshot_mode = str(browser_cfg.get("snapshot_mode") or "text")
        self._client_lock = threading.Lock()
        if not self.mcp_url:
            raise BrowserBackendError("browser.mcp_url must be configured for the Playwright MCP backend.")
        self._client: PlaywrightMcpClient | None = self._start_client()

    def _start_client(self) -> PlaywrightMcpClient:
        client = PlaywrightMcpClient(self.mcp_url, timeout_seconds=self.timeout_seconds)
        client.start()
        return client

    def _close_client_detached(self, client: PlaywrightMcpClient) -> None:
        def target() -> None:
            try:
                client.close()
            except Exception:
                return None

        threading.Thread(
            target=target,
            name="playwright-mcp-client-close",
            daemon=True,
        ).start()

    def new_page(self) -> BrowserSession:
        with self._client_lock:
            client = self._client
        if client is None:
            raise BrowserBackendError("Playwright MCP runtime is closed.")
        return PlaywrightMcpBrowserSession(client, snapshot_mode=self.snapshot_mode)

    def reboot(self) -> None:
        replacement = self._start_client()
        old_client: PlaywrightMcpClient | None = None
        with self._client_lock:
            old_client = self._client
            self._client = replacement
        if old_client is not None:
            self._close_client_detached(old_client)

    def close(self) -> None:
        with self._client_lock:
            client = self._client
            self._client = None
        if client is None:
            return
        try:
            client.call_tool("browser_close", {})
        except Exception:
            pass
        client.close()


@dataclass
class PlaywrightMcpBrowserSession(BrowserSession):
    client: PlaywrightMcpClient
    snapshot_mode: str = "text"

    def navigate(self, url: str) -> None:
        self.client.call_tool("browser_navigate", {"url": url})

    def close(self) -> None:
        try:
            self.client.call_tool("browser_close", {})
        except Exception:
            return None

    def current_url(self) -> str:
        return self._run_code_text("async (page) => page.url()")

    def title(self) -> str:
        return self._run_code_text("async (page) => page.title()")

    def wait_for_timeout(self, timeout_ms: int) -> None:
        time.sleep(max(timeout_ms, 0) / 1000.0)

    def collect_links(self) -> List[Dict[str, str]]:
        text = self._run_code_text(
            f"""async (page) => {{
                return JSON.stringify(await page.evaluate(
                    {SMART_LINK_COLLECTOR_JS},
                    {{ limit: {MCP_LINK_COLLECTION_LIMIT} }}
                ));
            }}"""
        )
        payload = _parse_json_payload(text, fallback={})
        items = payload.get("items", []) if isinstance(payload, dict) else payload if isinstance(payload, list) else []
        return [item for item in items if isinstance(item, dict)]

    def click_first_visible(self, selectors: Iterable[str], timeout_ms: int) -> Optional[str]:
        rendered_selectors = [str(selector) for selector in selectors if str(selector)]
        if not rendered_selectors:
            return None
        try:
            clicked_selector = self._run_code_text(
                f"""async (page) => {{
                    const selectors = {json.dumps(rendered_selectors)};
                    for (const selector of selectors) {{
                        try {{
                            const locator = page.locator(selector).first();
                            if (!await locator.isVisible({{"timeout": 250}})) continue;
                            await locator.click({{"timeout": Math.max({int(timeout_ms or 0)}, 500)}});
                            return selector;
                        }} catch {{}}
                    }}
                    return "";
                }}"""
            )
        except Exception:
            return None
        if not clicked_selector:
            return None
        self.wait_for_timeout(timeout_ms)
        return str(clicked_selector)

    def body_text(self) -> str:
        return self._run_code_text(
            """async (page) => {
                const text = await page.evaluate(() => {
                    const body = document.body;
                    return body ? (body.innerText || '') : '';
                });
                return text.replace(/\\s+/g, ' ').trim();
            }"""
        )

    def extract_text_candidates(self, selectors: Iterable[str]) -> List[Dict[str, str]]:
        selector_payload = json.dumps(list(selectors))
        text = self._run_code_text(
            f"""async (page) => {{
                const selectors = {selector_payload};
                const results = [];
                const seen = new Set();
                for (const selector of selectors) {{
                    const locator = page.locator(selector);
                    const count = Math.min(await locator.count(), {MCP_SELECTOR_MATCH_LIMIT});
                    for (let index = 0; index < count; index += 1) {{
                        let text = '';
                        try {{
                            text = ((await locator.nth(index).innerText()) || '').trim();
                        }} catch {{
                            text = '';
                        }}
                        if (!text) continue;
                        const key = selector + '::' + text.slice(0, 120);
                        if (seen.has(key)) continue;
                        seen.add(key);
                        results.push({{ selector, text }});
                        break;
                    }}
                }}
                return JSON.stringify(results);
            }}"""
        )
        payload = _parse_json_payload(text, fallback=[])
        return [item for item in payload if isinstance(item, dict)]

    def first_text(self, selectors: Iterable[str], timeout_ms: int = 500) -> Optional[str]:
        rendered_selectors = [str(selector) for selector in selectors if str(selector)]
        if not rendered_selectors:
            return None
        try:
            text = self._run_code_text(
                f"""async (page) => {{
                    const selectors = {json.dumps(rendered_selectors)};
                    for (const selector of selectors) {{
                        try {{
                            const locator = page.locator(selector).first();
                            const count = await locator.count();
                            if (!count) continue;
                            const value = ((await locator.innerText({{"timeout": {max(timeout_ms, 1)}}})) || '').replace(/\\s+/g, ' ').trim();
                            if (value) return value;
                        }} catch {{}}
                    }}
                    return "";
                }}"""
            )
        except Exception:
            return None
        return text or None

    def read_text(self, selector: str, timeout_ms: int = 750) -> Optional[str]:
        return self.first_text([selector], timeout_ms=timeout_ms)

    def snapshot_text(self, max_chars: int) -> str:
        try:
            result = self.client.call_tool("browser_snapshot", {})
            text = _tool_text(result)
        except Exception:
            text = ""
        return text[:max_chars]

    def capture_visual_snapshot(
        self,
        *,
        capture_role: str,
        image_format: str = "jpeg",
        quality: int = 60,
        max_bytes: int = 524288,
    ) -> Dict[str, Any] | None:
        rendered_format = "png" if str(image_format or "").strip().casefold() == "png" else "jpeg"
        rendered_quality = max(1, min(int(quality or 60), 100))
        rendered_limit = max(1024, int(max_bytes or 524288))
        quality_clause = f", quality: {rendered_quality}" if rendered_format == "jpeg" else ""
        try:
            payload_text = self._run_code_text(
                f"""async (page) => {{
                    const viewport = await page.evaluate(() => ({{
                        width: Math.max(0, Math.floor(window.innerWidth || 0)),
                        height: Math.max(0, Math.floor(window.innerHeight || 0)),
                    }}));
                    const buffer = await page.screenshot({{
                        type: "{rendered_format}",
                        fullPage: false,
                        animations: "disabled",
                        caret: "hide",
                        scale: "css"{quality_clause}
                    }});
                    return JSON.stringify({{
                        data_base64: buffer.toString("base64"),
                        mime_type: "image/{rendered_format}",
                        width: Number(viewport.width || 0),
                        height: Number(viewport.height || 0),
                        byte_count: Number(buffer.length || 0),
                    }});
                }}"""
            )
            payload = _parse_json_payload(payload_text, fallback={})
        except Exception:
            return None
        if not isinstance(payload, dict):
            return None
        data_base64 = str(payload.get("data_base64") or "").strip()
        byte_count = int(payload.get("byte_count", 0) or 0)
        if not data_base64 or byte_count <= 0 or byte_count > rendered_limit:
            return None
        return {
            "capture_role": str(capture_role or ""),
            "mime_type": str(payload.get("mime_type") or f"image/{rendered_format}"),
            "width": int(payload.get("width", 0) or 0),
            "height": int(payload.get("height", 0) or 0),
            "byte_count": byte_count,
            "data_base64": data_base64,
        }

    def run_code_text(self, code: str) -> str:
        return self._run_code_text(code)

    def html_text(self) -> str:
        return self._run_code_text("async (page) => await page.content()")

    def frame_urls(self) -> List[str]:
        text = self._run_code_text(
            """async (page) => JSON.stringify(
                page.frames().map(frame => frame.url()).filter(Boolean)
            )"""
        )
        payload = _parse_json_payload(text, fallback=[])
        return [str(item) for item in payload if str(item)]

    def recent_network_activity(self) -> List[Dict[str, Any]]:
        return []

    def _run_code_text(self, code: str) -> str:
        result = self.client.call_tool("browser_run_code", {"code": code})
        return _extract_run_code_result(_tool_text(result))
