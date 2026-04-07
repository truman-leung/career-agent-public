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

import json
from typing import Any, Dict, List
from urllib.parse import urlparse

from .browser_mcp import BrowserSession


DEFAULT_LINKEDIN_SESSION_CHECK_URL = "https://www.linkedin.com/jobs/"


def is_linkedin_url(url: str | None) -> bool:
    """Tell browser code when LinkedIn-specific login handling [auth handling] should apply."""

    hostname = urlparse(str(url or "")).netloc.casefold()
    return hostname.endswith("linkedin.com") or hostname.endswith(".linkedin.com")


def linkedin_session_probe(page: BrowserSession) -> Dict[str, Any]:
    """Check whether the current LinkedIn page has enough logged-in evidence [session probe] for job discovery."""

    script = """async (page) => {
        return JSON.stringify(await page.evaluate(() => {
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
        }));
    }"""
    raw = str(page.run_code_text(script) or "").strip()
    try:
        payload = json.loads(raw) if raw else {}
    except Exception:
        payload = {}
    current_url = str(payload.get("currentUrl") or page.current_url() or "")
    normalized_url = current_url.casefold()
    has_login_redirect = any(token in normalized_url for token in ("/login", "/authwall", "/checkpoint"))
    auth_detected = bool(payload.get("hasAccountSignal")) and not any(
        bool(payload.get(flag))
        for flag in ("hasLoginForm", "hasAuthWallClass", "hasBlockingDialog")
    ) and not has_login_redirect
    blocked_reason = ""
    if has_login_redirect:
        blocked_reason = "linkedin_session_missing"
    elif bool(payload.get("hasLoginForm")) or bool(payload.get("hasAuthWallClass")) or bool(payload.get("hasBlockingDialog")):
        blocked_reason = "linkedin_session_missing"
    elif not auth_detected:
        blocked_reason = "linkedin_session_missing"
    return {
        "auth_detected": auth_detected,
        "auth_blocked": bool(blocked_reason),
        "auth_block_reason": blocked_reason,
        "current_url": current_url,
        "page_title": str(payload.get("pageTitle") or ""),
        "signals": {
            "has_login_form": bool(payload.get("hasLoginForm")),
            "has_authwall_class": bool(payload.get("hasAuthWallClass")),
            "has_blocking_dialog": bool(payload.get("hasBlockingDialog")),
            "has_account_signal": bool(payload.get("hasAccountSignal")),
            "sign_in_text_present": bool(payload.get("signInTextPresent")),
            "join_now_text_present": bool(payload.get("joinNowTextPresent")),
        },
        "body_snippet": str(payload.get("bodySnippet") or ""),
    }


BOT_DETECTION_PATTERNS = {
    "captcha": [
        "captcha",
        "recaptcha",
        "hcaptcha",
    ],
    "verify_human": [
        "verify you are human",
        "verify that you are human",
        "confirm you are human",
        "prove you're human",
    ],
    "security_check": [
        "security check",
        "checking your browser",
        "enable javascript and cookies",
        "browser integrity check",
        "just a moment",
    ],
    "access_denied": [
        "access denied",
        "request blocked",
        "unusual traffic",
        "automated queries",
        "temporarily blocked",
    ],
}


def bot_detection_probe(page: BrowserSession) -> Dict[str, Any]:
    """Check for anti-bot pages [bot detection] before Curator wastes effort on a blocked site."""

    url = str(page.current_url() or "")
    title = str(page.title() or "")
    body = str(page.body_text() or "")
    haystack = " ".join([url, title, body]).casefold()
    signals: List[str] = []
    for label, patterns in BOT_DETECTION_PATTERNS.items():
        if any(pattern in haystack for pattern in patterns):
            signals.append(label)
    if "cf-chl-" in url.casefold() or "cloudflare" in haystack:
        signals.append("cloudflare_challenge")
    unique_signals = list(dict.fromkeys(signals))
    reason = "bot_detection_blocked" if unique_signals else ""
    return {
        "detected": bool(unique_signals),
        "reason": reason,
        "signals": unique_signals,
        "current_url": url,
        "page_title": title,
        "body_snippet": _body_snippet(body),
    }


def _body_snippet(text: str, limit: int = 400) -> str:
    """Trim page text into a short excerpt [snippet] that is safe to keep in telemetry."""

    return " ".join(str(text or "").split())[:limit]
