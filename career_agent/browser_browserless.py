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
import json
import re
import threading
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from .browser_mcp import (
    BrowserBackendError,
    BrowserRuntime,
    BrowserSession,
    GENERIC_LINK_LABELS,
    RECOMMENDED_PYTHON,
    format_python_version,
    python_version_supported,
)


def _browserless_launch_payload(profile_path: str | None, extra_args: List[str] | None = None) -> str:
    args: List[str] = []
    normalized_profile = str(profile_path or "").strip()
    if normalized_profile:
        args.append(f"--user-data-dir={normalized_profile}")
    args.extend(str(item).strip() for item in (extra_args or []) if str(item).strip())
    return json.dumps({"args": args}, ensure_ascii=False, separators=(",", ":"))


def _browserless_native_launch_payload(profile_path: str | None, extra_args: List[str] | None = None) -> str:
    normalized_profile = str(profile_path or "").strip()
    payload: Dict[str, Any] = {}
    if normalized_profile:
        payload["userDataDir"] = normalized_profile
    rendered_args = [str(item).strip() for item in (extra_args or []) if str(item).strip()]
    if rendered_args:
        payload["args"] = rendered_args
    if not payload:
        return ""
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def _browserless_raw_url(browser_cfg: Dict[str, Any]) -> str:
    base = str(browser_cfg.get("browserless_ws_url_base") or "").strip()
    if base:
        query = dict(parse_qsl(urlparse(base).query, keep_blank_values=True))
        profile_path = str(browser_cfg.get("browserless_profile_path") or "").strip()
        extra_args = [
            flag
            for flag, enabled in (
                ("--disable-web-security", bool(browser_cfg.get("allow_cross_origin_iframe_access", False))),
                ("--disable-site-isolation-trials", bool(browser_cfg.get("allow_cross_origin_iframe_access", False))),
            )
            if enabled
        ]
        connect_mode = str(browser_cfg.get("browserless_connect_mode") or "cdp").strip().casefold()
        if profile_path:
            if connect_mode == "native":
                launch_payload = _browserless_native_launch_payload(profile_path, extra_args=extra_args)
                if launch_payload:
                    query["launch"] = launch_payload
            elif "launch" not in query:
                launch_payload = _browserless_launch_payload(profile_path, extra_args=extra_args)
                if launch_payload != '{"args":[]}':
                    query["launch"] = launch_payload
        elif extra_args and "launch" not in query:
            launch_payload = (
                _browserless_native_launch_payload(None, extra_args=extra_args)
                if connect_mode == "native"
                else _browserless_launch_payload(None, extra_args=extra_args)
            )
            if launch_payload and launch_payload != '{"args":[]}':
                query["launch"] = launch_payload
        parsed = urlparse(base)
        return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", urlencode(query), ""))
    return str(browser_cfg.get("browserless_ws_url") or "").strip()


def _normalize_ws_url(ws_url: str, *, token: str = "", connect_mode: str = "cdp", stealth: bool = False) -> str:
    raw = str(ws_url or "").strip()
    if not raw:
        raise BrowserBackendError(
            "browser.browserless_ws_url_base or browser.browserless_ws_url must be configured for the Browserless v2 backend."
        )
    if raw.startswith("https://"):
        raw = "wss://" + raw[len("https://") :]
    elif raw.startswith("http://"):
        raw = "ws://" + raw[len("http://") :]
    parsed = urlparse(raw)
    scheme = parsed.scheme.casefold()
    if scheme not in {"ws", "wss"}:
        raise BrowserBackendError(
            f"Browserless v2 requires a ws:// or wss:// connection URL; received {ws_url!r}."
        )
    path = parsed.path or ""
    if path in {"", "/"}:
        if connect_mode == "native":
            path = "/chromium/playwright"
        elif stealth:
            path = "/chrome/stealth"
        else:
            path = ""
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    if token and "token" not in query:
        query["token"] = token
    if stealth and "stealth" not in query:
        query["stealth"] = "true"
    return urlunparse((parsed.scheme, parsed.netloc, path, "", urlencode(query), ""))


class BrowserlessBrowserRuntime(BrowserRuntime):
    def __init__(self, config: Dict[str, Any]) -> None:
        self._runtime_lock = threading.Lock()
        if not python_version_supported():
            raise BrowserBackendError(
                f"Browserless v2 support requires Python >= 3.10; current runtime is {format_python_version()}. "
                f"Use a dedicated Curator runtime such as .venv-curator with Python {RECOMMENDED_PYTHON}."
            )
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise BrowserBackendError(
                "Browserless v2 support requires the 'playwright' package in the local Curator runtime."
            ) from exc

        browser_cfg = dict(config.get("browser", {}))
        connect_mode = str(browser_cfg.get("browserless_connect_mode") or "cdp").strip().casefold()
        if connect_mode not in {"cdp", "native"}:
            raise BrowserBackendError("browser.browserless_connect_mode must be 'cdp' or 'native'.")
        self.connect_mode = connect_mode
        self.timeout_ms = int(browser_cfg.get("timeout_seconds", 30) or 30) * 1000
        self.network_capture_enabled = bool(browser_cfg.get("recent_network_capture_enabled", True))
        self.network_capture_max_events = max(5, int(browser_cfg.get("recent_network_capture_max_events", 30) or 30))
        self.network_capture_body_chars = max(80, int(browser_cfg.get("recent_network_capture_body_chars", 400) or 400))
        self.ws_url = _normalize_ws_url(
            _browserless_raw_url(browser_cfg),
            token=str(browser_cfg.get("browserless_token") or ""),
            connect_mode=self.connect_mode,
            stealth=bool(browser_cfg.get("browserless_stealth", False)),
        )
        self._sync_playwright_factory = sync_playwright
        self._sync_playwright = None
        self._browser = None
        self._context = None
        self._connect()

    def _connect(self) -> None:
        self._sync_playwright = self._sync_playwright_factory().start()
        try:
            if self.connect_mode == "native":
                self._browser = self._sync_playwright.chromium.connect(self.ws_url, timeout=self.timeout_ms)
            else:
                self._browser = self._sync_playwright.chromium.connect_over_cdp(self.ws_url, timeout=self.timeout_ms)
        except Exception:
            self._sync_playwright.stop()
            self._sync_playwright = None
            raise
        self._context = self._browser.contexts[0] if self._browser.contexts else self._browser.new_context()

    def _close_locked(self) -> None:
        context = self._context
        browser = self._browser
        sync_playwright = self._sync_playwright
        self._context = None
        self._browser = None
        self._sync_playwright = None
        try:
            if context is not None:
                try:
                    context.close()
                except Exception:
                    pass
            if browser is not None:
                browser.close()
        finally:
            if sync_playwright is not None:
                sync_playwright.stop()

    def new_page(self) -> BrowserSession:
        with self._runtime_lock:
            context = self._context
        if context is None:
            raise BrowserBackendError("Browserless runtime is closed.")
        page = context.new_page()
        session = BrowserlessBrowserSession(
            page,
            network_capture_enabled=self.network_capture_enabled,
            network_max_events=self.network_capture_max_events,
            network_body_chars=self.network_capture_body_chars,
        )
        session.attach_network_observers()
        return session

    def reboot(self) -> None:
        with self._runtime_lock:
            self._close_locked()
            self._connect()

    def close(self) -> None:
        with self._runtime_lock:
            self._close_locked()


@dataclass
class BrowserlessBrowserSession(BrowserSession):
    page: Any
    network_capture_enabled: bool = True
    network_max_events: int = 30
    network_body_chars: int = 400
    network_events: List[Dict[str, Any]] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.network_events is None:
            self.network_events = []

    def attach_network_observers(self) -> None:
        if not self.network_capture_enabled:
            return
        try:
            self.page.on("request", self._record_request_event)
            self.page.on("response", self._record_response_event)
        except Exception:
            self.network_capture_enabled = False

    def _trim_network_events(self) -> None:
        if len(self.network_events) > self.network_max_events:
            self.network_events[:] = self.network_events[-self.network_max_events :]

    def _record_request_event(self, request: Any) -> None:
        if not self.network_capture_enabled:
            return
        try:
            url = str(request.url or "")
            method = str(request.method or "")
            resource_type = str(request.resource_type or "")
        except Exception:
            return
        if not url:
            return
        self.network_events.append(
            {
                "phase": "request",
                "url": url[:320],
                "method": method[:16],
                "resource_type": resource_type[:32],
            }
        )
        self._trim_network_events()

    def _record_response_event(self, response: Any) -> None:
        if not self.network_capture_enabled:
            return
        try:
            url = str(response.url or "")
            status = int(response.status or 0)
            headers = dict(response.headers or {})
            content_type = str(headers.get("content-type") or headers.get("Content-Type") or "")
            request = getattr(response, "request", None)
            method = str(getattr(request, "method", "") or "")
            resource_type = str(getattr(request, "resource_type", "") or "")
        except Exception:
            return
        if not url:
            return
        excerpt = ""
        lowered_url = url.casefold()
        lowered_content_type = content_type.casefold()
        should_capture_body = (
            "json" in lowered_content_type
            or "text" in lowered_content_type
            or any(token in lowered_url for token in ("jobs-api", "/api/v1/public/", "/postings/", "/vacancies/", "/wday/cxs/"))
        )
        if should_capture_body:
            try:
                excerpt = str(response.text() or "")[: self.network_body_chars]
            except Exception:
                excerpt = ""
        self.network_events.append(
            {
                "phase": "response",
                "url": url[:320],
                "method": method[:16],
                "resource_type": resource_type[:32],
                "status": status,
                "content_type": content_type[:120],
                "response_excerpt": excerpt,
            }
        )
        self._trim_network_events()

    def _origin(self, url: str) -> str:
        parsed = urlparse(str(url or ""))
        if not parsed.scheme or not parsed.netloc:
            return ""
        return f"{parsed.scheme}://{parsed.netloc}".casefold()

    def _same_origin_frames(self) -> List[Any]:
        try:
            frames = list(self.page.frames)
        except Exception:
            return [self.page]
        main_origin = self._origin(self.current_url())
        selected: List[Any] = []
        seen: set[int] = set()
        for frame in frames:
            if id(frame) in seen:
                continue
            frame_url = str(getattr(frame, "url", "") or "")
            frame_origin = self._origin(frame_url)
            if frame == getattr(self.page, "main_frame", None) or not frame_url or not main_origin or frame_origin == main_origin:
                seen.add(id(frame))
                selected.append(frame)
        if not selected:
            return [self.page]
        return selected

    def _effective_surface_config(self, snippet: str) -> Dict[str, Any] | None:
        match = re.search(r"CAREER_AGENT_EFFECTIVE_SURFACE\s*=\s*(\{.*?\})\s*;", snippet, flags=re.DOTALL)
        if not match:
            return None
        try:
            payload = json.loads(match.group(1))
        except Exception:
            return None
        return payload if isinstance(payload, dict) else None

    def _frame_surface_kind(self, frame: Any, reported_kind: str) -> str:
        normalized = str(reported_kind or "")
        if normalized == "shadow_root":
            return "shadow_root"
        if frame == getattr(self.page, "main_frame", None):
            return "top_document"
        return "same_origin_frame"

    def _frame_effective_surface_collect(self, frame: Any, *, action: str, limit: int = 0) -> Dict[str, Any]:
        payload = frame.evaluate(
            """({ action, limit }) => {
                const normalize = (value) => (value || '').replace(/\\s+/g, ' ').trim();
                const genericLabels = new Set(%s);
                const isVisible = (node) => {
                    if (!node) return false;
                    const style = window.getComputedStyle(node);
                    if (!style || style.visibility === 'hidden' || style.display === 'none') return false;
                    const rect = node.getBoundingClientRect();
                    return rect.width > 0 && rect.height > 0;
                };
                const queryAllDeep = (roots, selectors) => {
                    const results = [];
                    const seen = new Set();
                    const visit = (root) => {
                        if (!root) return;
                        for (const selector of selectors) {
                            let nodes = [];
                            try {
                                nodes = Array.from(root.querySelectorAll(selector));
                            } catch {
                                nodes = [];
                            }
                            for (const node of nodes) {
                                if (seen.has(node)) continue;
                                seen.add(node);
                                results.push(node);
                            }
                        }
                        let shadowHosts = [];
                        try {
                            shadowHosts = Array.from(root.querySelectorAll('*')).filter((node) => Boolean(node.shadowRoot));
                        } catch {
                            shadowHosts = [];
                        }
                        for (const host of shadowHosts) visit(host.shadowRoot);
                    };
                    for (const root of roots) visit(root);
                    return results;
                };
                const baseRoots = [document.body || document.documentElement].filter(Boolean);
                const scopedRoots = queryAllDeep(
                    baseRoots,
                    ['main', '[role="main"]', '[class*="job"]', '[class*="career"]', '[class*="opening"]', '[class*="position"]', '[role="list"]', '[role="grid"]', 'section', 'article']
                ).filter((node) => isVisible(node));
                const surfaceKindFor = (node) => {
                    const root = typeof node.getRootNode === 'function' ? node.getRootNode() : null;
                    return root && String(root).includes('ShadowRoot') ? 'shadow_root' : 'top_document';
                };
                const titleTextFor = (container, fallbackNode) => {
                    if (!container) return '';
                    const selectors = [
                        'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
                        '[data-automation-id="jobTitle"]',
                        '[data-automation-id="jobPostingTitle"]',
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
                const collectSmartLinks = (roots, maxItems) => {
                    const results = new Map();
                    let genericLabelCount = 0;
                    let contextEnrichedCount = 0;
                    for (const node of queryAllDeep(roots, ['a[href]'])) {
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
                        const item = { href, text, surface_kind: surfaceKindFor(node), context_enriched: enriched };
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
                    return { items, genericLabelCount, contextEnrichedCount, meaningfulLinkCount };
                };
                if (action === 'links' || action === 'scoped_links') {
                    const roots = action === 'scoped_links' && scopedRoots.length ? scopedRoots : baseRoots;
                    const collected = collectSmartLinks(roots, limit);
                    return {
                        items: collected.items,
                        generic_label_count: collected.genericLabelCount,
                        context_enriched_count: collected.contextEnrichedCount,
                        meaningful_link_count: collected.meaningfulLinkCount,
                    };
                }
                if (action === 'controls') {
                    const buttons = [];
                    for (const node of queryAllDeep(baseRoots, ['button', 'a', '[role="button"]'])) {
                        if (!isVisible(node)) continue;
                        const text = normalize(node.innerText || node.textContent || node.getAttribute('aria-label') || node.getAttribute('title') || '');
                        if (!text) continue;
                        buttons.push(text);
                        if (buttons.length >= 20) break;
                    }
                    const searchInputs = [];
                    for (const node of queryAllDeep(baseRoots, ['input', 'textarea', '[role="searchbox"]'])) {
                        if (!isVisible(node)) continue;
                        const meta = normalize([
                            node.getAttribute('type') || '',
                            node.getAttribute('placeholder') || '',
                            node.getAttribute('aria-label') || '',
                            node.getAttribute('name') || '',
                            node.getAttribute('id') || '',
                            node.getAttribute('role') || '',
                        ].join(' ')).toLowerCase();
                        if (!meta.includes('search') && !meta.includes('keyword') && !meta.includes('filter')) continue;
                        searchInputs.push(normalize(node.getAttribute('placeholder') || node.getAttribute('aria-label') || node.getAttribute('name') || 'search'));
                        if (searchInputs.length >= 5) break;
                    }
                    return { buttons, search_inputs: searchInputs };
                }
                if (action === 'signature') {
                    const roots = scopedRoots.length ? scopedRoots : baseRoots;
                    const visibleLinks = queryAllDeep(roots, ['a[href]']).filter((node) => isVisible(node));
                    const collected = collectSmartLinks(roots, 120);
                    const hasJobContainer = queryAllDeep(
                        baseRoots,
                        ['[class*="job"]', '[class*="career"]', '[class*="opening"]', '[class*="position"]', '[role="list"]', '[role="grid"]']
                    ).some((node) => isVisible(node));
                    return {
                        visible_link_count: visibleLinks.length,
                        meaningful_link_count: collected.meaningfulLinkCount,
                        context_enriched_count: collected.contextEnrichedCount,
                        generic_label_count: collected.genericLabelCount,
                        has_job_container: hasJobContainer,
                    };
                }
                return {};
            }""" % json.dumps(list(GENERIC_LINK_LABELS), ensure_ascii=False),
            {"action": action, "limit": int(limit or 0)},
        )
        return payload if isinstance(payload, dict) else {}

    def _effective_surface_payload(self, config: Dict[str, Any]) -> str:
        action = str(config.get("action") or "")
        limit = int(config.get("limit", 0) or 0)
        target_text = str(config.get("target_text") or "")
        query = str(config.get("query") or "")
        frames = self._same_origin_frames()
        metadata = {
            "effective_surface_mode": "same_origin_frame" if len(frames) > 1 else "top_document",
            "effective_surface_frame_count": max(0, len(frames) - 1),
        }
        if action in {"links", "scoped_links"}:
            items: List[Dict[str, Any]] = []
            seen: set[tuple[str, str, str]] = set()
            remaining = max(limit, 0) or 200
            generic_label_count = 0
            context_enriched_count = 0
            meaningful_link_count = 0
            for frame in frames:
                try:
                    payload = self._frame_effective_surface_collect(frame, action=action, limit=remaining)
                except Exception:
                    continue
                generic_label_count += int(payload.get("generic_label_count", 0) or 0)
                context_enriched_count += int(payload.get("context_enriched_count", 0) or 0)
                meaningful_link_count += int(payload.get("meaningful_link_count", 0) or 0)
                for item in payload.get("items", []) if isinstance(payload, dict) else []:
                    if not isinstance(item, dict):
                        continue
                    href = str(item.get("href") or "")
                    text = str(item.get("text") or "")
                    surface_kind = self._frame_surface_kind(frame, str(item.get("surface_kind") or ""))
                    key = (href, text, surface_kind)
                    if not href or not text or key in seen:
                        continue
                    seen.add(key)
                    items.append(
                        {
                            "href": href,
                            "text": text,
                            "surface_kind": surface_kind,
                            "frame_url": str(getattr(frame, "url", "") or ""),
                        }
                    )
                    if limit > 0 and len(items) >= limit:
                        return json.dumps(
                            {
                                **metadata,
                                "items": items,
                                "generic_label_count": generic_label_count,
                                "context_enriched_count": context_enriched_count,
                                "meaningful_link_count": meaningful_link_count,
                            },
                            ensure_ascii=False,
                        )
                remaining = max(0, limit - len(items)) if limit > 0 else 200
            return json.dumps(
                {
                    **metadata,
                    "items": items,
                    "generic_label_count": generic_label_count,
                    "context_enriched_count": context_enriched_count,
                    "meaningful_link_count": meaningful_link_count,
                },
                ensure_ascii=False,
            )
        if action == "controls":
            buttons: List[str] = []
            search_inputs: List[str] = []
            seen_buttons: set[str] = set()
            seen_inputs: set[str] = set()
            for frame in frames:
                try:
                    payload = self._frame_effective_surface_collect(frame, action="controls")
                except Exception:
                    continue
                for text in payload.get("buttons", []) if isinstance(payload, dict) else []:
                    normalized = re.sub(r"\s+", " ", str(text or "")).strip()
                    if not normalized or normalized in seen_buttons:
                        continue
                    seen_buttons.add(normalized)
                    buttons.append(normalized)
                    if len(buttons) >= 20:
                        break
                for text in payload.get("search_inputs", []) if isinstance(payload, dict) else []:
                    normalized = re.sub(r"\s+", " ", str(text or "")).strip()
                    if not normalized or normalized in seen_inputs:
                        continue
                    seen_inputs.add(normalized)
                    search_inputs.append(normalized)
                    if len(search_inputs) >= 5:
                        break
            return json.dumps({**metadata, "buttons": buttons[:20], "search_inputs": search_inputs[:5]}, ensure_ascii=False)
        if action == "signature":
            visible_link_count = 0
            meaningful_link_count = 0
            context_enriched_count = 0
            generic_label_count = 0
            has_job_container = False
            for frame in frames:
                try:
                    payload = self._frame_effective_surface_collect(frame, action="signature")
                except Exception:
                    continue
                visible_link_count += int(payload.get("visible_link_count", 0) or 0)
                meaningful_link_count += int(payload.get("meaningful_link_count", 0) or 0)
                context_enriched_count += int(payload.get("context_enriched_count", 0) or 0)
                generic_label_count += int(payload.get("generic_label_count", 0) or 0)
                has_job_container = has_job_container or bool(payload.get("has_job_container"))
            return json.dumps(
                {
                    **metadata,
                    "visible_link_count": visible_link_count,
                    "meaningful_link_count": meaningful_link_count,
                    "context_enriched_count": context_enriched_count,
                    "generic_label_count": generic_label_count,
                    "has_job_container": has_job_container,
                },
                ensure_ascii=False,
            )
        if action == "click_text":
            normalized_target = re.sub(r"\s+", " ", target_text or "").strip().casefold()
            if not normalized_target:
                return json.dumps({**metadata, "clicked": False, "target": ""}, ensure_ascii=False)
            for frame in frames:
                try:
                    payload = frame.evaluate(
                        """(targetText) => {
                            const normalize = (value) => (value || '').replace(/\\s+/g, ' ').trim();
                            const isVisible = (node) => {
                                if (!node) return false;
                                const style = window.getComputedStyle(node);
                                if (!style || style.visibility === 'hidden' || style.display === 'none') return false;
                                const rect = node.getBoundingClientRect();
                                return rect.width > 0 && rect.height > 0;
                            };
                            const queryAllDeep = (roots, selectors) => {
                                const results = [];
                                const seen = new Set();
                                const visit = (root) => {
                                    if (!root) return;
                                    for (const selector of selectors) {
                                        let nodes = [];
                                        try { nodes = Array.from(root.querySelectorAll(selector)); } catch { nodes = []; }
                                        for (const node of nodes) {
                                            if (seen.has(node)) continue;
                                            seen.add(node);
                                            results.push(node);
                                        }
                                    }
                                    let shadowHosts = [];
                                    try { shadowHosts = Array.from(root.querySelectorAll('*')).filter((node) => Boolean(node.shadowRoot)); } catch { shadowHosts = []; }
                                    for (const host of shadowHosts) visit(host.shadowRoot);
                                };
                                for (const root of roots) visit(root);
                                return results;
                            };
                            const roots = [document.body || document.documentElement].filter(Boolean);
                            for (const node of queryAllDeep(roots, ['a', 'button', '[role="button"]', '[role="link"]', 'input[type="submit"]', 'input[type="button"]'])) {
                                if (!isVisible(node)) continue;
                                const text = normalize(node.innerText || node.textContent || node.getAttribute('value') || node.getAttribute('aria-label') || node.getAttribute('title') || '');
                                if (!text) continue;
                                const normalized = text.toLowerCase();
                                if (normalized !== targetText && !normalized.includes(targetText)) continue;
                                node.click();
                                const root = typeof node.getRootNode === 'function' ? node.getRootNode() : null;
                                return { clicked: true, target: text, surface_kind: root && String(root).includes('ShadowRoot') ? 'shadow_root' : 'top_document' };
                            }
                            return { clicked: false, target: '' };
                        }""",
                        normalized_target,
                    )
                except Exception:
                    continue
                if isinstance(payload, dict) and payload.get("clicked"):
                    return json.dumps(
                        {
                            **metadata,
                            "clicked": True,
                            "target": str(payload.get("target") or target_text),
                            "surface_kind": self._frame_surface_kind(frame, str(payload.get("surface_kind") or "")),
                        },
                        ensure_ascii=False,
                    )
            return json.dumps({**metadata, "clicked": False, "target": target_text}, ensure_ascii=False)
        if action == "search_submit":
            for frame in frames:
                try:
                    payload = frame.evaluate(
                        """(queryText) => {
                            const normalize = (value) => (value || '').replace(/\\s+/g, ' ').trim();
                            const isVisible = (node) => {
                                if (!node) return false;
                                const style = window.getComputedStyle(node);
                                if (!style || style.visibility === 'hidden' || style.display === 'none') return false;
                                const rect = node.getBoundingClientRect();
                                return rect.width > 0 && rect.height > 0;
                            };
                            const queryAllDeep = (roots, selectors) => {
                                const results = [];
                                const seen = new Set();
                                const visit = (root) => {
                                    if (!root) return;
                                    for (const selector of selectors) {
                                        let nodes = [];
                                        try { nodes = Array.from(root.querySelectorAll(selector)); } catch { nodes = []; }
                                        for (const node of nodes) {
                                            if (seen.has(node)) continue;
                                            seen.add(node);
                                            results.push(node);
                                        }
                                    }
                                    let shadowHosts = [];
                                    try { shadowHosts = Array.from(root.querySelectorAll('*')).filter((node) => Boolean(node.shadowRoot)); } catch { shadowHosts = []; }
                                    for (const host of shadowHosts) visit(host.shadowRoot);
                                };
                                for (const root of roots) visit(root);
                                return results;
                            };
                            const roots = [document.body || document.documentElement].filter(Boolean);
                            const inputs = queryAllDeep(roots, ['input', 'textarea', '[role="searchbox"]']).filter((node) => {
                                if (!isVisible(node)) return false;
                                const meta = normalize([
                                    node.getAttribute('type') || '',
                                    node.getAttribute('placeholder') || '',
                                    node.getAttribute('aria-label') || '',
                                    node.getAttribute('name') || '',
                                    node.getAttribute('id') || '',
                                    node.getAttribute('role') || '',
                                ].join(' ')).toLowerCase();
                                return meta.includes('search') || meta.includes('keyword') || meta.includes('filter');
                            });
                            if (!inputs.length) return { submitted: false, method: 'no_search_input' };
                            const input = inputs[0];
                            input.focus();
                            input.value = '';
                            input.dispatchEvent(new Event('input', { bubbles: true }));
                            input.value = queryText || '';
                            input.dispatchEvent(new Event('input', { bubbles: true }));
                            input.dispatchEvent(new Event('change', { bubbles: true }));
                            const submitCandidates = queryAllDeep(roots, ['button', 'a', '[role="button"]', 'input[type="submit"]']);
                            for (const node of submitCandidates) {
                                if (!isVisible(node)) continue;
                                const text = normalize(node.innerText || node.textContent || node.getAttribute('value') || node.getAttribute('aria-label') || '').toLowerCase();
                                if (!text.includes('search') && !text.includes('find') && !text.includes('view all jobs') && !text.includes('view results') && !text.includes('apply filters')) continue;
                                node.click();
                                return { submitted: true, method: 'submitted_button' };
                            }
                            if (input.form && typeof input.form.requestSubmit === 'function') {
                                input.form.requestSubmit();
                                return { submitted: true, method: 'submitted_form' };
                            }
                            input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', bubbles: true }));
                            input.dispatchEvent(new KeyboardEvent('keyup', { key: 'Enter', code: 'Enter', bubbles: true }));
                            return { submitted: true, method: 'submitted_enter' };
                        }""",
                        query,
                    )
                except Exception:
                    continue
                if isinstance(payload, dict) and payload.get("submitted"):
                    return json.dumps({**metadata, **payload}, ensure_ascii=False)
            return json.dumps({**metadata, "submitted": False, "method": ""}, ensure_ascii=False)
        if action == "scroll":
            for frame in frames:
                try:
                    frame.evaluate(
                        """() => {
                            const delta = Math.max(window.innerHeight * 1.15, 1800);
                            window.scrollBy(0, delta);
                            return true;
                        }"""
                    )
                except Exception:
                    continue
            return json.dumps({**metadata, "scrolled": True}, ensure_ascii=False)
        return json.dumps(metadata, ensure_ascii=False)

    def navigate(self, url: str) -> None:
        self.page.goto(url, wait_until="domcontentloaded", timeout=30000)

    def close(self) -> None:
        try:
            self.page.close()
        except Exception:
            return None

    def current_url(self) -> str:
        return str(self.page.url or "")

    def title(self) -> str:
        try:
            return str(self.page.title() or "")
        except Exception:
            return ""

    def wait_for_timeout(self, timeout_ms: int) -> None:
        self.page.wait_for_timeout(max(timeout_ms, 0))

    def collect_links(self) -> List[Dict[str, str]]:
        try:
            payload = json.loads(self._effective_surface_payload({"action": "links", "limit": 200}))
        except Exception:
            return []
        items = payload.get("items", []) if isinstance(payload, dict) else []
        return [
            {"href": str(item.get("href") or ""), "text": str(item.get("text") or "")}
            for item in items
            if isinstance(item, dict)
        ]

    def click_first_visible(self, selectors: Iterable[str], timeout_ms: int) -> Optional[str]:
        for selector in selectors:
            if not selector:
                continue
            for frame in self._same_origin_frames():
                try:
                    locator = frame.locator(str(selector)).first
                    if not locator.is_visible(timeout=250):
                        continue
                    locator.click(timeout=max(timeout_ms, 500))
                    self.wait_for_timeout(timeout_ms)
                    return str(selector)
                except Exception:
                    continue
        return None

    def body_text(self) -> str:
        parts: List[str] = []
        seen: set[str] = set()
        for frame in self._same_origin_frames():
            try:
                text = frame.evaluate(
                    """() => {
                        const body = document.body;
                        return body ? (body.innerText || '') : '';
                    }"""
                )
            except Exception:
                continue
            normalized = re.sub(r"\s+", " ", str(text or "")).strip()
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            parts.append(normalized)
        return " ".join(parts).strip()

    def extract_text_candidates(self, selectors: Iterable[str]) -> List[Dict[str, str]]:
        candidates: List[Dict[str, str]] = []
        for selector in selectors:
            if not selector:
                continue
            for frame in self._same_origin_frames():
                try:
                    locator = frame.locator(str(selector))
                    count = min(locator.count(), 3)
                except Exception:
                    continue
                for index in range(count):
                    try:
                        text = re.sub(r"\s+", " ", str(locator.nth(index).inner_text(timeout=500) or "")).strip()
                    except Exception:
                        continue
                    if text:
                        candidates.append({"selector": str(selector), "text": text})
                        break
                if candidates and candidates[-1]["selector"] == str(selector):
                    break
        return candidates

    def first_text(self, selectors: Iterable[str], timeout_ms: int = 500) -> Optional[str]:
        for selector in selectors:
            value = self.read_text(str(selector), timeout_ms=timeout_ms)
            if value:
                return value
        return None

    def read_text(self, selector: str, timeout_ms: int = 750) -> Optional[str]:
        for frame in self._same_origin_frames():
            try:
                locator = frame.locator(str(selector)).first
                if not locator.is_visible(timeout=min(timeout_ms, 300)):
                    continue
                text = locator.inner_text(timeout=timeout_ms)
            except Exception:
                continue
            normalized = re.sub(r"\s+", " ", str(text or "")).strip()
            if normalized:
                return normalized
        return None

    def snapshot_text(self, max_chars: int) -> str:
        return self.body_text()[:max_chars]

    def capture_visual_snapshot(
        self,
        *,
        capture_role: str,
        image_format: str = "jpeg",
        quality: int = 60,
        max_bytes: int = 524288,
    ) -> Dict[str, Any] | None:
        rendered_format = "png" if str(image_format or "").strip().casefold() == "png" else "jpeg"
        screenshot_kwargs: Dict[str, Any] = {
            "type": rendered_format,
            "full_page": False,
            "animations": "disabled",
            "caret": "hide",
            "scale": "css",
        }
        if rendered_format == "jpeg":
            screenshot_kwargs["quality"] = max(1, min(int(quality or 60), 100))
        try:
            raw = self.page.screenshot(**screenshot_kwargs)
        except Exception:
            return None
        byte_count = len(raw or b"")
        if byte_count <= 0 or byte_count > max(1024, int(max_bytes or 524288)):
            return None
        viewport = getattr(self.page, "viewport_size", None) or {}
        return {
            "capture_role": str(capture_role or ""),
            "mime_type": f"image/{rendered_format}",
            "width": int(viewport.get("width", 0) or 0),
            "height": int(viewport.get("height", 0) or 0),
            "byte_count": byte_count,
            "data_base64": base64.b64encode(raw).decode("ascii"),
        }

    def run_code_text(self, code: str) -> str:
        snippet = str(code or "")
        config = self._effective_surface_config(snippet)
        if config is not None:
            return self._effective_surface_payload(config)
        lowered = snippet.replace(" ", "")
        if "async(page)=>page.url()" in lowered:
            return self.current_url()
        if "async(page)=>page.title()" in lowered:
            return self.title()
        if "window.scrollBy" in snippet:
            self.page.evaluate("() => { window.scrollBy(0, Math.max(window.innerHeight, 1200)); }")
            return "scrolled"
        if "return lines.join" in snippet:
            return self._header_text()
        if "headingPatterns" in snippet and "stopPatterns" in snippet:
            return self._section_candidates(snippet)
        if "hasLoginForm" in snippet and "hasAccountSignal" in snippet:
            return self._linkedin_probe_payload()
        return ""

    def html_text(self) -> str:
        try:
            return str(self.page.content() or "")
        except Exception:
            return ""

    def frame_urls(self) -> List[str]:
        try:
            return [str(frame.url or "") for frame in list(self.page.frames) if str(frame.url or "")]
        except Exception:
            return []

    def recent_network_activity(self) -> List[Dict[str, Any]]:
        return [dict(item) for item in self.network_events]

    def _header_text(self) -> str:
        payload = self.page.evaluate(
            """() => {
                const normalize = (value) => (value || '').replace(/\\s+/g, ' ').trim();
                const root = document.querySelector('main, article') || document.body;
                const nodes = Array.from(root.querySelectorAll('h1,h2,h3,p,span,li,div')).slice(0, 80);
                const lines = [];
                for (const node of nodes) {
                    const text = normalize(node.innerText || '');
                    if (!text || text.length > 160) continue;
                    if (lines.includes(text)) continue;
                    lines.push(text);
                    if (lines.length >= 25) break;
                }
                return lines;
            }"""
        )
        if not isinstance(payload, list):
            return ""
        return "\n".join(str(item) for item in payload if str(item))

    def _section_candidates(self, snippet: str) -> str:
        heading_match = re.search(r"const headingPatterns = (\[[\s\S]*?\]);", snippet)
        stop_match = re.search(r"const stopPatterns = (\[[\s\S]*?\]);", snippet)
        try:
            heading_patterns = json.loads(heading_match.group(1)) if heading_match else []
            stop_patterns = json.loads(stop_match.group(1)) if stop_match else []
        except Exception:
            return "[]"
        payload = self.page.evaluate(
            """({ headingPatterns, stopPatterns }) => {
                const shouldMatchHeading = (text) => headingPatterns.some(pattern => text.includes(pattern));
                const trimAtStop = (text) => {
                    let cut = text.length;
                    const lower = text.toLowerCase();
                    for (const marker of stopPatterns) {
                        const index = lower.indexOf(marker);
                        if (index > 500 && index < cut) cut = index;
                    }
                    return text.slice(0, cut).trim();
                };
                const headings = Array.from(document.querySelectorAll('h1,h2,h3,h4,[role="heading"],strong,b'));
                const results = [];
                const seen = new Set();
                for (const heading of headings) {
                    const headingText = (heading.innerText || '').replace(/\\s+/g, ' ').trim().toLowerCase();
                    if (!headingText || !shouldMatchHeading(headingText)) continue;
                    const container = heading.closest('section,article,div,main') || heading.parentElement;
                    if (!container) continue;
                    const text = trimAtStop((container.innerText || '').replace(/\\s+/g, ' ').trim());
                    if (!text || text.length < 200) continue;
                    const key = headingText + '::' + text.slice(0, 120);
                    if (seen.has(key)) continue;
                    seen.add(key);
                    results.push({ selector: `section_heading:${headingText}`, text });
                }
                return results.slice(0, 6);
            }""",
            {"headingPatterns": heading_patterns, "stopPatterns": stop_patterns},
        )
        return json.dumps(payload if isinstance(payload, list) else [], ensure_ascii=False)

    def _linkedin_probe_payload(self) -> str:
        payload = self.page.evaluate(
            """() => {
                const text = (value) => (value || '').replace(/\\s+/g, ' ').trim();
                const bodyText = text(document.body?.innerText || '').toLowerCase();
                const hasLoginForm = Boolean(
                    document.querySelector("input[name='session_key'], input[name='session_password'], form[action*='login'], form[action*='checkpoint']")
                );
                const hasAuthWallClass = Boolean(
                    document.querySelector("[class*='authwall'], [data-test-id*='authwall'], .guest-homepage, .nav__button-secondary")
                );
                const dialogs = Array.from(document.querySelectorAll("[role='dialog'], .artdeco-modal, .modal"));
                const hasBlockingDialog = dialogs.some((node) => {
                    const nodeText = text(node.innerText || '').toLowerCase();
                    return nodeText.includes('sign in') || nodeText.includes('join now') || nodeText.includes('log in');
                });
                const links = Array.from(document.querySelectorAll("nav a, header a, a"));
                const hasAccountSignal = Boolean(
                    document.querySelector("img.global-nav__me-photo") ||
                    document.querySelector("button[aria-label*='Me']") ||
                    document.querySelector("a[href*='/feed/']") ||
                    document.querySelector("a[href*='/mynetwork/']") ||
                    document.querySelector("a[href*='/messaging/']") ||
                    document.querySelector("[data-control-name='nav.settings']") ||
                    links.some((node) => {
                        const href = node.getAttribute('href') || '';
                        return href.includes('/feed/') || href.includes('/mynetwork/') || href.includes('/messaging/');
                    })
                );
                return {
                    currentUrl: window.location.href,
                    pageTitle: document.title || '',
                    hasLoginForm,
                    hasAuthWallClass,
                    hasBlockingDialog,
                    hasAccountSignal,
                    signInTextPresent: bodyText.includes('sign in'),
                    joinNowTextPresent: bodyText.includes('join now'),
                    bodySnippet: bodyText.slice(0, 400),
                };
            }"""
        )
        return json.dumps(payload if isinstance(payload, dict) else {}, ensure_ascii=False)


def browserless_connection_summary(browser_cfg: Dict[str, Any]) -> Dict[str, Any]:
    connect_mode = str(browser_cfg.get("browserless_connect_mode") or "cdp")
    profile_path = str(browser_cfg.get("browserless_profile_path") or "")
    extra_args = [
        arg
        for arg, enabled in (
            ("--disable-web-security", bool(browser_cfg.get("allow_cross_origin_iframe_access", False))),
            ("--disable-site-isolation-trials", bool(browser_cfg.get("allow_cross_origin_iframe_access", False))),
        )
        if enabled
    ]
    try:
        url = _normalize_ws_url(
            _browserless_raw_url(browser_cfg),
            token=str(browser_cfg.get("browserless_token") or ""),
            connect_mode=connect_mode,
            stealth=bool(browser_cfg.get("browserless_stealth", False)),
        )
    except Exception as exc:
        return {"ok": False, "error": str(exc), "resolved_ws_url": ""}
    return {
        "ok": True,
        "error": "",
        "resolved_ws_url": url,
        "profile_path": profile_path,
        "user_data_dir": profile_path if str(connect_mode).strip().casefold() == "native" else "",
        "launch_payload": (
            _browserless_native_launch_payload(profile_path, extra_args=extra_args)
            if str(connect_mode).strip().casefold() == "native"
            else _browserless_launch_payload(profile_path, extra_args=extra_args)
        ),
    }
