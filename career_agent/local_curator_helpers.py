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
import random
import re
import resource
import subprocess
import threading
import time
import unicodedata
import uuid
import http.cookiejar
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import parse_qs, quote, unquote, urldefrag, urljoin, urlparse, urlencode, urlunparse
import urllib.request
from urllib import error as urllib_error

from .ats_router import AtsRouteResult, classify_ats_route

REPO_ROOT = Path(__file__).resolve().parent.parent
_APP_GIT_SHA: str | None = None
_APP_GIT_SHA_LOCK = threading.Lock()


def _resolve_app_git_sha() -> str:
    try:
        completed = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
            timeout=2,
        )
    except Exception:
        return ""
    if completed.returncode != 0:
        return ""
    return str(completed.stdout or "").strip()


def _current_app_git_sha() -> str:
    global _APP_GIT_SHA
    if _APP_GIT_SHA is None:
        with _APP_GIT_SHA_LOCK:
            if _APP_GIT_SHA is None:
                _APP_GIT_SHA = _resolve_app_git_sha()
    return str(_APP_GIT_SHA or "")


DOM_GUIDANCE_LINES = [
    "State verification: verify main, article, or a known ATS content wrapper before extracting job text.",
    "Expansion logic: click Show more or See more, then wait for a DOM mutation before extraction.",
    "Mutation confirmation: accept expansion only after text length grows, node count increases, aria-expanded changes, or the target subtree becomes visible.",
    "Failure recovery: if the primary selector fails, scan #app, .posting-body, [data-ui='job-description'], [data-automation-id*='job'], main, and article.",
    "Container ranking: choose the deepest content-rich node with responsibilities or requirements language.",
    "Boilerplate rejection: reject containers dominated by nav, footer, cookie, or isolated equal-opportunity language.",
    "Stable extraction target: once a valid content node is chosen, extract from that node only.",
    "Short-body retry: retry once when the extracted description is suspiciously short before accepting it.",
    "Search recovery: if employer-site navigation fails, use up to two provider-backed external search queries to recover the canonical job-detail page.",
    "Bot protection: stop on CAPTCHA, verify-human, security-check, or access-denied pages and log the block reason.",
]

LINKEDIN_GUIDANCE_LINES = [
    "Prefer the split-pane detail view when available.",
    "Confirm the selected card changed before reading the detail pane.",
    "Dismiss cookie, sign-in, and auth-intercept modals before extraction.",
    "Expand See more and verify text-length growth before capture.",
    "Never treat recommendation rails, recruiter sidebars, or feed content as job-description content.",
    "If the detail pane is stale, wait on changed title, company, or job URL fragment before extraction.",
    "If auth or anti-bot friction blocks extraction, mark the packet blocked instead of guessing.",
    "Use low concurrency and repeated-state detection on LinkedIn.",
]

GENERIC_DESCRIPTION_SELECTORS = [
    "[data-ui='job-description']",
    "[data-automation-id*='job']",
    "[data-automation-id='jobPostingDescription']",
    ".posting-body",
    ".posting-page",
    ".job-description",
    ".jobDescriptionText",
    ".description",
    ".content",
    "main article",
    "article",
    "main",
    "#app",
]

ASHBY_DETAIL_DESCRIPTION_SELECTORS = [
    "[data-testid='job-description']",
    "[data-testid*='description']",
    "[data-testid*='posting']",
    ".job-posting-description",
    ".job-posting",
    ".job-posting-content",
]

WORKDAY_DETAIL_DESCRIPTION_SELECTORS = [
    "[data-automation-id='jobPostingDescription']",
    "[data-automation-id*='jobDescription']",
    "[data-automation-id*='jobPosting']",
    "[data-automation-id*='description']",
    "[data-automation-id='jobPostingDescription'] *",
    "[data-automation-id='jobPostingDescription'] div",
    "[data-automation-id='jobPostingDescription'] section",
]

WORKDAY_DETAIL_HYDRATION_SELECTORS = [
    "[data-automation-id='jobPostingDescription']",
    "[data-automation-id*='jobDescription']",
    "[data-automation-id*='jobPosting']",
]

GENERIC_TITLE_SELECTORS = [
    "h1",
    "[data-automation-id='jobPostingHeader'] h1",
    ".top-card-layout__title",
    ".posting-headline h2",
]

GENERIC_COMPANY_SELECTORS = [
    "[data-automation-id='company']",
    ".topcard__org-name-link",
    ".topcard__flavor",
    ".posting-categories + div a",
]

GENERIC_LOCATION_SELECTORS = [
    "[data-automation-id='locations']",
    ".topcard__flavor--bullet",
    ".posting-categories .sort-by-location",
    ".location",
]

GENERIC_SHOW_MORE_SELECTORS = [
    "button:has-text('Show more')",
    "button:has-text('See more')",
    "button[aria-expanded='false']",
    "[role='button'][aria-expanded='false']",
]

SHORT_DESCRIPTION_CHARS = 1000
API_SHORT_DESCRIPTION_CHARS = 300
JOB_SECTION_HEADINGS = [
    "job description",
    "about the role",
    "about this role",
    "responsibilities",
    "what you'll do",
    "what you will do",
    "qualifications",
    "requirements",
]
SECTION_STOP_PATTERNS = [
    "similar jobs",
    "discover where this job fits",
    "benefits",
    "our benefits",
    "hiring process",
    "application process",
    "additional information",
    "equal opportunity",
    "privacy notice",
    "cookie",
    "recommended for you",
]
ROLE_LOCATION_PATTERNS = [
    re.compile(r"\b(remote|hybrid|on-site|onsite)\b", re.IGNORECASE),
    re.compile(r"\b(multiple locations)\b", re.IGNORECASE),
    re.compile(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*,\s*(?:ON|QC|BC|AB|MB|NS|NB|NL|PE|SK|NT|NU|YT))\b"),
    re.compile(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*,\s*(?:CA|USA|UK|CAN|United States|Canada))\b", re.IGNORECASE),
]
PLANNER_ACTIONS = {"navigate", "click", "wait", "run_code", "snapshot", "extract", "external_search", "mark_blocked"}
DISCOVERY_ACTIONS = {"scroll", "click_category_link", "click_load_more", "click_next_page", "use_search_field", "stop"}
DEFAULT_PLANNER_MAX_STEPS = 4
DEFAULT_GEMMA_STEP_BENCHMARK_CAPS = [1, 2, 3, 5, 8]
DEFAULT_SEARCH_RECOVERY_MAX_ATTEMPTS = 2
DEFAULT_CAREER_PAGE_DISCOVERY_ROUNDS = 3
DEFAULT_CAREER_PAGE_DISCOVERY_STEP = 10
DEFAULT_CAREER_PAGE_DISCOVERY_NAVIGATION_STEP_CAP = 4
DEFAULT_CAREER_PAGE_DISCOVERY_SEARCH_QUERY_CAP = 3
DEFAULT_DISCOVERY_PREFLIGHT_STEP_CAP = 2
DEFAULT_DISCOVERY_PREFLIGHT_SCROLL_RATIO = 0.8
DEFAULT_INEFFECTIVE_SEARCH_CAP = 2
DISCOVERY_SURFACE_OVERLAP_THRESHOLD = 0.8
MATERIAL_DOM_MUTATION_THRESHOLD = 3
ANCHOR_SETTLE_TIMEOUT_MS = 3000
MCP_CAREER_PAGE_PREP_STAGE_TIMEOUT_SECONDS = 30
MCP_CAREER_PAGE_EXTRACT_STAGE_TIMEOUT_SECONDS = 30

BOARD_RECOVERY_DENY_PATTERNS = (
    "/apply/",
    "/autofillwithresume",
    "/candidate",
    "/candidates",
    "/login",
    "/signin",
    "/maintenance-page",
)

PROVIDER_UNAVAILABLE_TITLE_MARKERS = (
    "workday is currently unavailable",
    "temporarily unavailable",
    "maintenance",
)

PROVIDER_UNAVAILABLE_BODY_MARKERS = (
    "workday is currently unavailable",
    "scheduled maintenance",
    "under maintenance",
    "temporarily unavailable",
)

AUTH_SURFACE_TITLE_MARKERS = (
    "sign in",
    "log in",
    "login",
    "single sign-on",
    "sso",
)

AUTH_SURFACE_URL_MARKERS = (
    "/signin",
    "/sign-in",
    "/login",
    "/log-in",
    "/sso",
    "/auth/",
)

AUTH_SURFACE_BODY_MARKERS = (
    "sign in",
    "log in",
    "single sign-on",
    "sso",
    "enter your email",
    "continue with email",
    "continue with sso",
    "sign in to continue",
    "use your work email",
    "employer login",
)

PEOPLESOFT_SURFACE_URL_MARKERS = (
    "/pshrextp/start.html",
    "hrs_hram.hrs_ce.gbl",
    "/employee/hrms/c/hrs_",
)

PEOPLESOFT_SURFACE_HTML_MARKERS = (
    "ptifrmtgtframe",
    "hrs_hram.hrs_ce.gbl",
    "submitaction_win0",
    "sch_job_title",
    "/pshrextp/",
)

PEOPLESOFT_OPEN_SEARCH_PATTERNS = (
    "search jobs",
    "job search",
    "view jobs",
    "view job openings",
    "view openings",
    "search openings",
)

PEOPLESOFT_LANDING_STATE_PATTERNS = (
    "applicant home",
    "my applications",
    "search jobs",
    "job search",
)
MCP_COOLDOWN_PACKET_COUNT = 2
MCP_CONTENTION_ERROR_PATTERNS = (
    "browser is already in use",
    "playwright_mcp_poisoned_state",
    "playwright_mcp_stage_timeout",
)
DISCOVERY_DISALLOWED_TARGET_PATTERNS = (
    "applicant privacy notice",
    "privacy notice",
    "privacy policy",
    "clear all active filters",
    "clear active filters",
    "clear all filters",
    "clear filters",
    "cookie",
    "cookie settings",
    "terms",
    "terms of use",
    "help",
    "support",
    "faq",
    "accessibility",
    "legal",
    "skip to main content",
    "skip navigation",
    "sitemap",
)

CAREER_PAGE_LOAD_MORE_SELECTORS = [
    "button[data-automation-id='loadMoreJobs']",
    "button:has-text('Load more')",
    "button:has-text('Show more')",
    "button:has-text('See more')",
    "button:has-text('More jobs')",
    "button:has-text('View more')",
    "a:has-text('Load more')",
    "a:has-text('Show more')",
]

CAREER_PAGE_PREFLIGHT_REVEAL_SELECTORS = [
    "button:has-text('See more')",
    "a:has-text('See more')",
    "button:has-text('Show more')",
    "a:has-text('Show more')",
    "button:has-text('View more')",
    "a:has-text('View more')",
]

CAREER_PAGE_NEXT_PAGE_SELECTORS = [
    "a[aria-label='Next Page']",
    "a[aria-label='Next']",
    "button[aria-label='Next Page']",
    "button[aria-label='Next']",
    "a:has-text('Next')",
    "button:has-text('Next')",
]

BOARD_ENTRY_STRONG_PHRASES = (
    "view open positions",
    "view open roles",
    "browse jobs",
    "browse openings",
    "all jobs",
    "open positions",
    "open roles",
    "job openings",
    "search jobs",
    "see open roles",
)

BOARD_ENTRY_MEDIUM_PHRASES = (
    "careers",
    "positions",
    "roles",
    "join us",
    "join our team",
    "current openings",
    "work with us",
    "explore opportunities",
    "explore careers",
    "find jobs",
)

BOARD_ENTRY_ROUTE_HINTS = (
    "/careers",
    "/jobs",
    "/openings",
    "/positions",
    "/job-search",
    "greenhouse.io",
    "jobs.lever.co",
    "jobs.ashbyhq.com",
    "myworkdayjobs.com",
    "workdayjobs.com",
)

BOARD_ENTRY_PENALTY_TERMS = (
    "pricing",
    "login",
    "docs",
    "developers",
    "investors",
    "enterprise",
    "about",
    "for good",
    "for-good",
    "principles",
    "extraordinary",
    "security",
    "comparison",
    "student",
    "summer",
    "intern",
    "co-op",
    "campus",
    "university",
    "graduate",
    "apprenticeship",
    "early career",
)

ROUTED_SURFACE_PREFLIGHT_PHRASES = (
    "search jobs",
    "view all jobs",
    "find jobs",
    "search openings",
    "view open positions",
    "view open roles",
    "browse jobs",
)

ROUTING_BUSINESS_PENALTY_TERMS = (
    "policy",
    "businesses",
    "premiums",
    "claims",
    "health-care",
    "representatives",
    "student-programs",
    "experience-rating",
)

CAREER_SURFACE_PATH_HINTS = (
    "/careers",
    "/jobs",
    "/job",
    "/openings",
    "/positions",
    "/opportunities",
    "/join-us",
)

NON_JOB_PATH_TOKENS = (
    "/blog/",
    "/news/",
    "/insights/",
    "/about/",
    "/program/",
    "/policy",
    "/student-programs/",
    "/businesses/",
    "/premiums-and-payment/",
    "/health-care-providers/",
    "/representatives/",
)

ATS_PLATFORM_HOSTS: Dict[str, tuple[str, ...]] = {
    "Greenhouse": ("boards.greenhouse.io", "greenhouse.io"),
    "Lever": ("jobs.lever.co",),
    "Ashby": ("jobs.ashbyhq.com", "ashbyhq.com"),
    "Workday": ("myworkdayjobs.com", "workdayjobs.com"),
    "SmartRecruiters": ("careers.smartrecruiters.com", "jobs.smartrecruiters.com", "smartrecruiters.com"),
}



BROWSERLESS_CLOSED_PATTERNS = (
    "target page, context or browser has been closed",
    "browsercontext.new_page",
    "target closed",
    "browser has been closed",
)

COMPANY_UI_NOISE_PATTERNS = (
    "jobs at ",
    "featured jobs",
    "sign in",
    "join now",
    "people also viewed",
    "linkedin",
    "indeed",
    "glassdoor",
    "workday",
    "greenhouse",
    "lever",
    "ashby",
)

LANDING_TITLE_PATTERNS = (
    "careers",
    "careers at",
    "jobs",
    "jobs at",
    "join us",
    "join our team",
    "open positions",
    "opportunities",
    "working at",
    "work with us",
    "life at ",
    "about us",
    "our culture",
    "why work here",
)

DETAIL_SECTION_PATTERNS = (
    "responsibilities",
    "requirements",
    "qualifications",
    "about the role",
    "what you'll do",
    "what you will do",
    "you will",
)

APPLY_SIGNAL_PATTERNS = (
    "apply now",
    "apply for this job",
    "submit application",
    "job description",
    "requisition id",
    "req id",
)

BOARD_URL_PATTERNS = (
    "/jobs/search",
    "/jobs/collections",
    "/jobs?",
    "/job-listing",
    "/open-positions",
    "/careers/search",
    "jobs.ashbyhq.com/",
    "jobs.lever.co/",
    "boards.greenhouse.io/",
    "myworkdayjobs.com/",
    "workdayjobs.com/",
)

SOCIAL_HOST_PATTERNS = (
    "x.com",
    "twitter.com",
    "linkedin.com",
    "facebook.com",
    "instagram.com",
    "youtube.com",
    "tiktok.com",
)

CAREER_TAXONOMY_SEGMENTS = {
    "discipline",
    "disciplines",
    "department",
    "departments",
    "team",
    "teams",
    "function",
    "functions",
    "category",
    "categories",
    "location",
    "locations",
}

MARKETING_EDITORIAL_TOKENS = (
    "principles",
    "extraordinary",
    "culture",
    "values",
    "manifesto",
    "story",
    "stories",
    "blog",
    "life-at",
    "for-good",
    "for good",
    "philanthropy",
    "social-impact",
    "esg",
    "our-strategy",
    "corporate-strategy-report",
)

DEPARTMENT_LINK_TEXTS = {
    "commercial",
    "customer support",
    "data",
    "design",
    "designers",
    "engineering",
    "engineering & data",
    "finance",
    "human resources",
    "legal",
    "marketing",
    "operations",
    "people",
    "product",
    "product principles",
    "sales",
}

ROLE_LINK_KEYWORDS = (
    "analyst",
    "architect",
    "consultant",
    "coordinator",
    "designer",
    "developer",
    "director",
    "engineer",
    "manager",
    "marketer",
    "owner",
    "partner",
    "producer",
    "program",
    "project",
    "recruiter",
    "scientist",
    "security",
    "specialist",
    "strategist",
    "support",
)

GENERIC_ROLE_FAMILY_STOPWORDS = {
    "and",
    "associate",
    "chief",
    "co",
    "director",
    "for",
    "global",
    "group",
    "head",
    "ii",
    "iii",
    "iv",
    "intern",
    "junior",
    "lead",
    "level",
    "manager",
    "of",
    "op",
    "principal",
    "senior",
    "staff",
    "team",
    "the",
    "vice",
    "vp",
}

ROLE_FAMILY_SIGNAL_TOKENS = {
    "accountant",
    "accounting",
    "access",
    "affairs",
    "analyst",
    "compliance",
    "content",
    "data",
    "defence",
    "design",
    "designer",
    "developer",
    "development",
    "editor",
    "engineering",
    "engineer",
    "finance",
    "financial",
    "government",
    "growth",
    "infrastructure",
    "legal",
    "lending",
    "marketing",
    "market",
    "operations",
    "platform",
    "policy",
    "product",
    "program",
    "project",
    "public",
    "quality",
    "recovery",
    "regulatory",
    "relations",
    "research",
    "sales",
    "science",
    "scientist",
    "security",
    "social",
    "strategy",
    "strategic",
    "support",
    "technical",
    "writer",
}

AMBIGUOUS_ROLE_FAMILY_TOKENS = {
    "experience",
    "growth",
    "operation",
    "operations",
    "platform",
    "policy",
    "program",
    "programs",
    "project",
    "research",
    "security",
    "strategy",
    "strategic",
    "support",
    "technical",
}

RELEVANCE_ABBREVIATION_MAP = {
    "sr": "senior",
    "srs": "seniors",
    "mktg": "marketing",
    "acctg": "accounting",
    "m&a": "mna",
}

EXACT_INCLUDE_WEIGHT = 10.0
TOKEN_INCLUDE_WEIGHT = 3.0
SENIORITY_WEIGHT = 2.0
OFF_FAMILY_PENALTY_WEIGHT = 5.0
HARD_SKIP_RELEVANCE_SCORE = -100.0

QUALIFYING_ROLE_NOUNS = {
    "analyst",
    "architect",
    "designer",
    "developer",
    "director",
    "engineer",
    "lead",
    "manager",
    "owner",
    "specialist",
}

OFF_FAMILY_PENALTY_LEXICON: Dict[str, tuple[str, ...]] = {
    "marketing_family": ("marketing", "marketer", "growth", "seo", "content"),
    "finance_family": ("finance", "financial", "accountant", "accounting", "audit", "tax"),
    "editorial_family": ("editorial", "editor", "writer", "copywriter"),
    "strategic_family": ("bizops", "strategy", "corporate development", "mna"),
    "operations_family": ("lending", "recovery", "fraud", "compliance", "operations"),
    "social_family": ("social", "community", "creator", "influencer"),
    "infra_family": ("infrastructure", "network", "support", "helpdesk"),
}

UNSUPPORTED_COMPOUND_HARD_EXCLUDES = (
    "product marketing",
    "growth marketing",
    "corporate development",
)


_ATS_API_TEMPLATES: Dict[str, str] = {
    "Greenhouse": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true",
    "Lever":      "https://api.lever.co/v0/postings/{slug}?mode=json",
    "Ashby":      "https://api.ashbyhq.com/posting-api/job-board/{slug}",
    "SmartRecruiters": "https://api.smartrecruiters.com/v1/companies/{slug}/postings",
}

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_HTML_ENTITY_RE = re.compile(r"&(?:amp|lt|gt|nbsp|quot|#\d+|#x[\da-fA-F]+);")
_HTML_ENTITY_MAP = {"&amp;": "&", "&lt;": "<", "&gt;": ">", "&nbsp;": " ", "&quot;": '"'}

try:
    from bs4 import BeautifulSoup  # type: ignore[import-not-found]
except Exception:  # pragma: no cover - optional dependency
    BeautifulSoup = None

def _strip_html(html: str) -> str:
    """Strip HTML tags and decode common entities to plain text."""
    text = _HTML_TAG_RE.sub(" ", html or "")
    text = _HTML_ENTITY_RE.sub(lambda m: _HTML_ENTITY_MAP.get(m.group(0), " "), text)
    return re.sub(r"\s+", " ", text).strip()

def _html_to_text(html: str) -> str:
    rendered = str(html or "")
    if not rendered:
        return ""
    if BeautifulSoup is not None:
        try:
            return re.sub(r"\s+", " ", BeautifulSoup(rendered, "html.parser").get_text(" ")).strip()
        except Exception:
            pass
    return _strip_html(rendered)

def _load_fresh_keys_local(path: Path) -> list[str]:
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    if not isinstance(payload, list):
        return []
    return [str(item) for item in payload if isinstance(item, str)]

def _extract_ats_slug(target_url: str, ats_platform: str) -> str | None:
    route = classify_ats_route(target_url)
    if route.ats_platform and route.ats_platform.casefold() == str(ats_platform or "").casefold():
        return route.slug or None
    return None

def _workday_frontend_segments(route: AtsRouteResult | None) -> tuple[str, str]:
    """Return the optional locale and portal segments for a Workday frontend route."""

    frontend_url = str((route.frontend_url if route else "") or (route.target_url if route else "") or "").strip()
    if not frontend_url:
        return "", ""
    segments = [segment for segment in urlparse(frontend_url).path.split("/") if segment]
    if not segments:
        return "", ""
    locale = segments[0] if re.match(r"^[a-z]{2}(?:[-_][A-Z]{2})?$", segments[0]) else ""
    portal_index = 1 if locale else 0
    portal = segments[portal_index] if len(segments) > portal_index else ""
    return locale, portal

def _render_company_candidate(value: Any) -> str:
    """Normalize one employer-like text fragment [company candidate] into a stable company label."""

    rendered = str(value or "").strip()
    if not rendered:
        return ""
    rendered = rendered.rsplit("/", 1)[-1]
    rendered = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", rendered)
    rendered = rendered.replace("_", " ").replace("-", " ")
    rendered = re.sub(
        r"\b(?:careers?|jobs?|job\s*board|jobboard|employment|opportunities)\b$",
        "",
        rendered,
        flags=re.IGNORECASE,
    )
    rendered = re.sub(r"\s+", " ", rendered).strip()
    if not rendered:
        return ""
    if rendered.isupper() and len(rendered) <= 8:
        return rendered
    return " ".join(part if part.isupper() else part.title() for part in rendered.split())

def _resolve_company_candidate(*candidates: Any) -> str:
    """Return the first non-placeholder employer label [company candidate] from mixed sources."""

    ignored = {"unknown", "employer", "company"}
    for candidate in candidates:
        rendered = _render_company_candidate(candidate)
        if rendered and rendered.casefold() not in ignored:
            return rendered
    return ""

def _company_from_ats_payload_fragment(fragment: Any) -> str:
    """Extract employer branding [company] from a normalized ATS payload fragment when it is explicitly present."""

    if not isinstance(fragment, dict):
        return ""
    direct_keys = (
        "company",
        "companyName",
        "companyDisplayName",
        "companyLabel",
        "employer",
        "employerName",
        "organization",
        "organizationName",
        "hiringCompany",
        "hiringCompanyDisplayName",
        "brand",
        "brandName",
    )
    for key in direct_keys:
        rendered = _resolve_company_candidate(fragment.get(key))
        if rendered:
            return rendered
    for nested_key in ("jobPostingInfo", "job", "posting", "organization"):
        nested = fragment.get(nested_key)
        if isinstance(nested, dict):
            rendered = _company_from_ats_payload_fragment(nested)
            if rendered:
                return rendered
    return ""

def _company_from_ats_route(route: AtsRouteResult | None) -> str:
    """Infer employer branding [company] from ATS route context when hosted-domain URLs hide the employer name."""

    if route is None:
        return ""
    ignored = {"workday", "greenhouse", "lever", "ashby", "smartrecruiters"}
    for candidate in (route.portal, route.slug, route.tenant):
        rendered = _resolve_company_candidate(candidate)
        if rendered and rendered.casefold() not in ignored:
            return rendered
    return ""

def _normalize_workday_detail_external_path(job_url: str, route: AtsRouteResult | None) -> str:
    """Reduce Workday external paths to the tenant-local detail path expected by `.../job/{external_path}`."""

    rendered = str(job_url or "").strip().lstrip("/")
    if not rendered:
        return ""
    segments = [segment for segment in rendered.split("/") if segment]
    if not segments:
        return ""
    locale, portal = _workday_frontend_segments(route)
    if locale and segments and segments[0] == locale:
        segments = segments[1:]
    if portal and segments and segments[0] == portal:
        segments = segments[1:]
    if segments and segments[0].casefold() == "job":
        segments = segments[1:]
    return "/".join(segments)

def _normalize_workday_job_url(job_url: str, route: AtsRouteResult | None) -> str:
    """Normalize Workday browser job URLs while preserving portal-scoped short `/job/...` paths."""

    rendered = str(job_url or "").strip()
    if not rendered:
        return ""
    if rendered.startswith("http://") or rendered.startswith("https://"):
        return rendered
    base = str((route.frontend_url if route else "") or (route.target_url if route else "") or "").strip()
    if not base:
        return rendered
    if rendered.startswith("/job/") or rendered.startswith("job/"):
        parsed_base = urlparse(base)
        normalized_path = parsed_base.path.rstrip("/") + "/" + rendered.lstrip("/")
        return urlunparse((parsed_base.scheme, parsed_base.netloc, normalized_path, "", "", ""))
    return urljoin(base, rendered)

def _parse_ats_api_response(data: Any, platform: str, route: AtsRouteResult | None = None) -> List[Dict[str, Any]]:
    """Normalise a raw ATS JSON payload into a flat list of job dicts.

    Each returned dict has keys: title, job_url, location, raw_description,
    external_id, raw_description_source.
    Inline/firehose ATS platforms keep full description HTML deferred until a
    shortlisted candidate is materialized for detail evaluation.
    """
    jobs: List[Dict[str, Any]] = []
    if platform == "Greenhouse":
        for job in data.get("jobs") or []:
            content = job.get("content") or ""
            jobs.append({
                "title": job.get("title", ""),
                "job_url": job.get("absolute_url", ""),
                "location": (job.get("location") or {}).get("name", ""),
                "raw_description": "",
                "external_id": str(job.get("id", "")),
                "raw_description_source": "",
                "_ats_inline_detail_html": str(content),
            })
    elif platform == "Lever":
        for job in (data if isinstance(data, list) else []):
            desc_html = str(job.get("descriptionBody") or job.get("description") or "")
            location, location_source = _lever_job_location(job)
            jobs.append({
                "title": job.get("text", ""),
                "job_url": job.get("hostedUrl", ""),
                "location": location,
                "location_source": location_source,
                "raw_description": "",
                "external_id": str(job.get("id", "")),
                "raw_description_source": "",
                "_ats_inline_detail_html": desc_html,
            })
    elif platform == "Ashby":
        for job in data.get("jobs") or []:
            loc, location_source = _ashby_job_location_details(job)
            jobs.append({
                "title": job.get("title", ""),
                "job_url": job.get("jobUrl", ""),
                "company": _company_from_ats_payload_fragment(job) or _company_from_ats_route(route),
                "location": loc,
                "location_source": location_source,
                "raw_description": "",
                "external_id": str(job.get("id", "")),
                "raw_description_source": "",
                "_ats_detail_id": str(job.get("id", "")),
            })
    elif platform == "SmartRecruiters":
        for job in data.get("content") or []:
            location_parts = [
                str((job.get("location") or {}).get("city") or "").strip(),
                str((job.get("location") or {}).get("region") or "").strip(),
                str((job.get("location") or {}).get("country") or "").strip(),
            ]
            location = ", ".join(part for part in location_parts if part)
            jobs.append({
                "title": job.get("name", ""),
                "job_url": str(job.get("ref") or job.get("jobAdUrl") or ""),
                "location": location,
                "location_source": "smartrecruiters_location",
                "posted_date": str(job.get("releasedDate") or ""),
                "raw_description": "",
                "external_id": str(job.get("id", "")),
                "raw_description_source": "",
                "_raw_api_fragment": dict(job),
                "_ats_detail_id": str(job.get("id", "")),
            })
    elif platform == "Workday":
        for job in data.get("jobPostings") or []:
            path = str(job.get("externalPath") or job.get("externalUrl") or job.get("jobUrl") or job.get("url") or "")
            location = str(job.get("locationsText") or job.get("location") or "").strip()
            if not location:
                bullet_fields = [str(item).strip() for item in list(job.get("bulletFields") or []) if str(item).strip()]
                location = " | ".join(bullet_fields[:2])
            external_id = str(
                job.get("bulletFields", [None])[0]
                if isinstance(job.get("bulletFields"), list) and job.get("bulletFields")
                else job.get("jobReqId")
                or job.get("requisitionId")
                or job.get("id")
                or ""
            )
            jobs.append({
                "title": str(job.get("title") or ""),
                "job_url": _normalize_workday_job_url(path, route),
                "company": _company_from_ats_payload_fragment(job) or _company_from_ats_route(route),
                "location": location,
                "location_source": "workday_locations_text" if str(job.get("locationsText") or "").strip() else "",
                "posted_date": str(job.get("postedOn") or job.get("postedDate") or ""),
                "raw_description": "",
                "external_id": external_id,
                "raw_description_source": "employer_api",
                "_raw_api_fragment": dict(job),
                "_ats_detail_external_path": path.lstrip("/"),
            })
    return [j for j in jobs if j.get("title") and j.get("job_url")]

def _is_browserless_runtime_closed(exc: Exception) -> bool:
    # Matches errors that indicate the cached Browserless runtime context was
    # closed externally, distinguishing them from ordinary navigation failures.
    lowered = str(exc).casefold()
    return any(p in lowered for p in BROWSERLESS_CLOSED_PATTERNS)

def _is_search_packet(packet: Dict[str, Any]) -> bool:
    return str(packet.get("packet_type") or "") in {"linkedin_query", "indeed_query"}

def _is_listing_board_url(url: str) -> bool:
    if _likely_job_detail_url(url):
        return False
    lowered = url.casefold()
    return any(p in lowered for p in BOARD_URL_PATTERNS)

def _normalize_text(value: str | None) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()

def _llm_exception_reason(prefix: str, exc: Exception, *, max_chars: int = 100) -> str:
    normalized_prefix = _normalize_text(prefix) or "llm_error"
    exc_name = exc.__class__.__name__ or "Exception"
    detail = _normalize_text(str(exc))
    if detail:
        return f"{normalized_prefix}:{exc_name}:{detail}"[:max_chars]
    return f"{normalized_prefix}:{exc_name}"[:max_chars]

def _clean_url_target(value: str | None) -> str:
    return str(value or "").strip().strip("`").strip()

def _build_peoplesoft_action_href(source_url: str, control_id: str) -> str:
    normalized_source = _clean_url_target(source_url)
    normalized_control = str(control_id or "").strip()
    if not normalized_source or not normalized_control:
        return ""
    return f"peoplesoft-action://{quote(normalized_control, safe='')}" f"?source_url={quote(normalized_source, safe=':/?&=%')}"

def _parse_peoplesoft_action_href(value: str) -> tuple[str, str]:
    parsed = urlparse(_clean_url_target(value))
    if parsed.scheme != "peoplesoft-action":
        return "", ""
    control_id = unquote(parsed.netloc or parsed.path.lstrip("/"))
    query = parse_qs(parsed.query)
    source_url = str((query.get("source_url") or [""])[0] or "").strip()
    return source_url, control_id

def _parse_json_payload(text: str, *, fallback: Any) -> Any:
    if not text:
        return fallback
    try:
        return json.loads(text)
    except Exception:
        return fallback

def _candidate_score(text: str) -> tuple[int, List[str]]:
    normalized = _normalize_text(text)
    lower = normalized.casefold()
    score = min(len(normalized) // 250, 20)
    reasons: List[str] = []
    positive_patterns = [
        "responsibilities",
        "requirements",
        "qualifications",
        "about the role",
        "what you'll do",
        "what you will do",
        "you will",
        "experience",
        "preferred",
    ]
    boilerplate_patterns = [
        "cookie",
        "privacy policy",
        "terms of use",
        "sign in",
        "join now",
        "recommended for you",
        "people also viewed",
    ]
    for pattern in positive_patterns:
        if pattern in lower:
            score += 4
            reasons.append(f"+{pattern}")
    for pattern in boilerplate_patterns:
        if pattern in lower:
            score -= 6
            reasons.append(f"-{pattern}")
    if "equal opportunity" in lower and len(normalized) < 1600:
        score -= 8
        reasons.append("-eeo-only")
    if len(normalized) < SHORT_DESCRIPTION_CHARS:
        score -= 2
        reasons.append("-short")
    return score, reasons

def build_curator_helper_prompt(packet: Dict[str, Any], page_state_excerpt: str) -> str:
    lines = [
        "You are assisting the Curator with DOM recovery only.",
        "Return JSON only with keys: selectors, notes.",
        "Prefer structural containers over global page wrappers.",
        "Do not ask for planner escalation if the page already has a canonical detail URL, complete title/company, and a valid full description.",
        "If recovery navigates to a better detail page, that recovered page URL becomes the authoritative job_url.",
        "Do not summarize the job description.",
        "",
        "DOM rules:",
        *[f"- {line}" for line in DOM_GUIDANCE_LINES],
    ]
    if packet.get("packet_type") == "linkedin_query" or "linkedin.com" in str(packet.get("target_url", "")):
        lines.extend(["", "LinkedIn rules:", *[f"- {line}" for line in LINKEDIN_GUIDANCE_LINES]])
    lines.extend(
        [
            "",
            "Packet:",
            json.dumps(packet, ensure_ascii=False, separators=(",", ":")),
            "",
            "Page-state excerpt:",
            page_state_excerpt[:12000],
        ]
    )
    return "\n".join(lines)

def _ollama_runtime_options(runtime: Dict[str, Any]) -> Dict[str, Any] | None:
    if str(runtime.get("backend") or "") != "ollama":
        return None
    options: Dict[str, Any] = {}
    for key in ("context_window_tokens", "flash_attention", "kv_cache_type", "top_p", "top_k", "seed"):
        if runtime.get(key) is not None:
            options[key] = runtime.get(key)
    return options or None

def _elapsed_ms(start: float) -> int:
    return max(0, int((time.time() - start) * 1000))

def _trim_description_text(text: str) -> str:
    normalized = _normalize_text(text)
    lower = normalized.casefold()
    for marker in ("job description", "about the role", "responsibilities", "the work:"):
        index = lower.find(marker)
        if 0 < index < 1200:
            normalized = normalized[index + len(marker) :].strip(" -:\n\t")
            lower = normalized.casefold()
            break
    lower = normalized.casefold()
    cut = len(normalized)
    for marker in SECTION_STOP_PATTERNS:
        index = lower.find(marker)
        if index > SHORT_DESCRIPTION_CHARS // 2:
            cut = min(cut, index)
    return normalized[:cut].strip(" -:\n\t")

def _location_text_from_mapping(value: Any) -> str:
    if not isinstance(value, dict):
        return ""
    direct = _normalize_text(
        value.get("locationStr")
        or value.get("locationName")
        or value.get("name")
        or value.get("label")
        or value.get("displayName")
    )
    if direct:
        return direct
    parts = [
        _normalize_text(value.get("city") or value.get("addressLocality")),
        _normalize_text(value.get("region") or value.get("state") or value.get("province") or value.get("addressRegion")),
        _normalize_text(value.get("country") or value.get("countryName") or value.get("addressCountry")),
    ]
    parts = [part for part in parts if part]
    if parts:
        return ", ".join(parts)
    return ""

def _location_text_from_sequence(values: Any) -> str:
    if not isinstance(values, list):
        return ""
    rendered: List[str] = []
    for item in values:
        if isinstance(item, str):
            text = _normalize_text(item)
        else:
            text = _location_text_from_mapping(item)
        if text and text not in rendered:
            rendered.append(text)
    return " | ".join(rendered)

def _remote_work_hint(*values: Any) -> str:
    hints: List[str] = []
    for value in values:
        text = _normalize_text(value)
        if not text:
            continue
        if not re.search(r"\b(remote|hybrid|on-site|onsite)\b", text, flags=re.IGNORECASE):
            continue
        if text not in hints:
            hints.append(text)
    return " | ".join(hints)

def _append_remote_hint(location: str, hint: str) -> str:
    rendered_location = _normalize_text(location)
    rendered_hint = _normalize_text(hint)
    if not rendered_hint:
        return rendered_location
    if not rendered_location:
        return rendered_hint
    lowered_location = rendered_location.casefold()
    lowered_hint = rendered_hint.casefold()
    if lowered_hint in lowered_location:
        return rendered_location
    return f"{rendered_location} ({rendered_hint})"

def _lever_job_location(job: Dict[str, Any]) -> tuple[str, str]:
    top_level = _normalize_text(job.get("location")) if isinstance(job.get("location"), str) else ""
    if top_level:
        return top_level, "top_level_location"
    nested_location = _location_text_from_mapping(job.get("location"))
    if nested_location:
        hint = _remote_work_hint(job.get("workplaceType"), job.get("remoteType"))
        return _append_remote_hint(nested_location, hint), "nested_location"
    categories = job.get("categories") or {}
    category_location = _normalize_text(categories.get("location"))
    if category_location:
        hint = _remote_work_hint(job.get("workplaceType"), job.get("remoteType"), categories.get("commitment"))
        return _append_remote_hint(category_location, hint), "categories_location"
    list_location = _location_text_from_sequence(job.get("locations"))
    if list_location:
        hint = _remote_work_hint(job.get("workplaceType"), job.get("remoteType"))
        return _append_remote_hint(list_location, hint), "locations_array"
    hint = _remote_work_hint(job.get("workplaceType"), job.get("remoteType"), categories.get("commitment"))
    if hint:
        return hint, "remote_hint"
    if bool(job.get("isRemote")):
        return "Remote", "remote_flag"
    return "", ""

def _clean_page_title(title: str) -> str:
    normalized = _normalize_text(title)
    if " | " in normalized:
        normalized = normalized.split(" | ", 1)[0].strip()
    if " - " in normalized:
        normalized = normalized.split(" - ", 1)[0].strip()
    return normalized

def _hostname_for_url(url: str) -> str:
    return urlparse(url).netloc.casefold()

def _normalized_hostname_for_compare(url: str) -> str:
    hostname = _hostname_for_url(url)
    if hostname.startswith("www."):
        return hostname[4:]
    return hostname

def _url_without_fragment_for_compare(value: str) -> str:
    cleaned = _clean_url_target(value)
    if not cleaned:
        return ""
    parsed = urlparse(urldefrag(cleaned)[0])
    path = parsed.path.rstrip("/")
    if parsed.path and not path:
        path = "/"
    return urlunparse((parsed.scheme.casefold(), parsed.netloc.casefold(), path, parsed.params, parsed.query, ""))

def _same_url_without_fragment(left: str, right: str) -> bool:
    return _url_without_fragment_for_compare(left) == _url_without_fragment_for_compare(right)

def _career_surface_url(url: str) -> bool:
    normalized = str(url or "").casefold()
    if not normalized:
        return False
    return any(hint in normalized for hint in CAREER_SURFACE_PATH_HINTS)

def _same_domain_business_route(url: str, text: str) -> bool:
    haystack = f"{str(url or '').casefold()} {_normalize_text(text).casefold()}".strip()
    if not haystack:
        return False
    return any(term in haystack for term in ROUTING_BUSINESS_PENALTY_TERMS)

def _title_has_role_shape(text: str) -> bool:
    normalized = _normalize_rule_text(text)
    if not normalized:
        return False
    tokens = set(_normalized_rule_tokens(normalized))
    return bool(tokens & QUALIFYING_ROLE_NOUNS)

def _normalize_rule_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", str(value or "")).casefold()
    for raw, expanded in RELEVANCE_ABBREVIATION_MAP.items():
        normalized = re.sub(rf"\b{re.escape(raw)}\b", expanded, normalized)
    return re.sub(r"[^a-z0-9]+", " ", normalized).strip()

def _normalized_rule_tokens(value: str) -> List[str]:
    return [token for token in _normalize_rule_text(value).split() if token]

def _matched_phrases(value: str, phrases: Iterable[str]) -> List[str]:
    normalized = f" {_normalize_rule_text(value)} "
    matches: List[str] = []
    for phrase in phrases:
        rendered = str(phrase or "").strip()
        if not rendered:
            continue
        needle = _normalize_rule_text(rendered)
        if needle and f" {needle} " in normalized:
            matches.append(rendered)
    return list(dict.fromkeys(matches))

def _normalized_phrase_map(values: Iterable[str]) -> Dict[str, str]:
    rendered: Dict[str, str] = {}
    for value in values:
        label = str(value or "").strip()
        if not label:
            continue
        normalized = _normalize_rule_text(label)
        if normalized:
            rendered.setdefault(normalized, label)
    return rendered

def _extract_exact_phrase_matches(value: str, phrases: Iterable[str]) -> tuple[List[str], str]:
    normalized_value = _normalize_rule_text(value)
    residual = f" {normalized_value} "
    matches: List[str] = []
    normalized_phrases = sorted(_normalized_phrase_map(phrases).items(), key=lambda item: len(item[0]), reverse=True)
    for normalized_phrase, original in normalized_phrases:
        needle = f" {normalized_phrase} "
        if needle in residual:
            matches.append(original)
            residual = residual.replace(needle, " ", 1)
    return list(dict.fromkeys(matches)), re.sub(r"\s+", " ", residual).strip()

def _token_support_set(values: Iterable[str]) -> set[str]:
    tokens: set[str] = set()
    for value in values:
        for token in _normalized_rule_tokens(str(value or "")):
            if token in GENERIC_ROLE_FAMILY_STOPWORDS:
                continue
            if token in AMBIGUOUS_ROLE_FAMILY_TOKENS:
                continue
            if len(token) <= 1:
                continue
            tokens.add(token)
    return tokens

def _role_family_tokens(values: Iterable[str]) -> set[str]:
    tokens: set[str] = set()
    for value in values:
        for token in _normalized_rule_tokens(str(value or "")):
            if token in GENERIC_ROLE_FAMILY_STOPWORDS:
                continue
            if token in ROLE_FAMILY_SIGNAL_TOKENS:
                tokens.add(token)
    return tokens

def _looks_like_structured_job_tail(value: str) -> bool:
    normalized = str(value or "").strip().casefold()
    if not normalized:
        return False
    if re.fullmatch(r"[0-9]{6,}", normalized):
        return True
    if re.fullmatch(r"[0-9a-f]{8}-[0-9a-f-]{27,}", normalized):
        return True
    if re.search(r"_[0-9a-f]{8}-[0-9a-f-]{27,}$", normalized):
        return True
    if re.search(r"[a-z0-9]+(?:-[a-z0-9]+)+-[0-9]{5,}$", normalized):
        return True
    if re.search(r"[a-z0-9]+(?:-[a-z0-9]+){3,}", normalized):
        return True
    return False

def _detail_like_page(url: str, title: str, company: str, best_text: str, body_text: str) -> bool:
    if _likely_job_detail_url(url):
        return True
    if len(_normalize_text(best_text)) < SHORT_DESCRIPTION_CHARS:
        return False
    if title in {"", "Unknown"} or company in {"", "Unknown"}:
        return False
    if _looks_like_landing_title(title, company):
        return False
    normalized_body = _normalize_text(body_text).casefold()
    return any(pattern in normalized_body for pattern in (*DETAIL_SECTION_PATTERNS, *APPLY_SIGNAL_PATTERNS))

def _ashby_job_location_details(job: Dict[str, Any]) -> tuple[str, str]:
    top_level = _normalize_text(job.get("location")) if isinstance(job.get("location"), str) else ""
    if top_level:
        return top_level, "top_level_location"
    primary_location = _location_text_from_mapping(job.get("primaryLocation"))
    if primary_location:
        return primary_location, "primary_location"
    list_location = _location_text_from_sequence(job.get("locations"))
    if list_location:
        return list_location, "locations_array"
    postal_address = ((job.get("address") or {}).get("postalAddress") or {})
    address_parts = [
        _normalize_text(postal_address.get("addressLocality")),
        _normalize_text(postal_address.get("addressRegion")),
        _normalize_text(postal_address.get("addressCountry")),
    ]
    address_parts = [part for part in address_parts if part]
    if address_parts:
        return ", ".join(address_parts), "postal_address"
    workplace_hint = _remote_work_hint(job.get("workplaceType"), job.get("remoteType"))
    if workplace_hint:
        return workplace_hint, "remote_hint"
    if bool(job.get("isRemote")):
        return "Remote", "remote_flag"
    return "", ""

def _ashby_job_location(job: Dict[str, Any]) -> str:
    return _ashby_job_location_details(job)[0]

def _likely_job_detail_url(url: str) -> bool:
    hostname = _hostname_for_url(url)
    path = urlparse(url).path.casefold()
    if not hostname:
        return False
    detail_patterns = (
        "/jobs/view/",
        "/job/",
        "/jobs/",
        "/positions/",
        "/posting/",
        "/viewjob",
        "/jobdetails",
    )
    if any(pattern in path for pattern in detail_patterns):
        return True
    if any(token in hostname for token in ("myworkdayjobs.com", "workdayjobs.com")) and "job" in path:
        return True
    path_segments = [segment for segment in path.split("/") if segment]
    if "lever.co" in hostname and len(path_segments) >= 2:
        return True
    if "ashbyhq.com" in hostname and len(path_segments) >= 2:
        return True
    if path_segments and _looks_like_structured_job_tail(path_segments[-1]):
        return True
    return False

def _looks_like_landing_title(title: str, company: str) -> bool:
    normalized = _normalize_text(title).casefold()
    if not normalized:
        return True
    if normalized == _normalize_text(company).casefold():
        return True
    return any(pattern in normalized for pattern in LANDING_TITLE_PATTERNS)

def _looks_like_social_host(url: str) -> bool:
    hostname = _normalized_hostname_for_compare(url)
    return any(hostname == token or hostname.endswith(f".{token}") for token in SOCIAL_HOST_PATTERNS)

def _is_known_ats_host(hostname: str) -> bool:
    return any(
        token in hostname
        for token in (
            "greenhouse.io",
            "lever.co",
            "ashbyhq.com",
            "workdayjobs.com",
            "myworkdayjobs.com",
            "smartrecruiters.com",
        )
    )

def _ats_platform_from_url(url: str) -> str:
    return str(classify_ats_route(url).ats_platform or "")

def _domain_root_for_url(url: str) -> str:
    hostname = _normalized_hostname_for_compare(url)
    if not hostname:
        return ""
    parts = [part for part in hostname.split(".") if part]
    if len(parts) >= 2:
        return parts[-2]
    return hostname

def _has_recruiting_surface_signal(value: str) -> bool:
    """Detect recruiting-shaped text [recruiting signal] in URLs or titles without relying on one ATS vendor."""

    normalized = _normalize_text(value).casefold()
    if not normalized:
        return False
    recruiting_tokens = (
        "erecruit",
        "recruit",
        "career",
        "careers",
        "job",
        "jobs",
        "job-listing",
        "open positions",
        "join us",
        "join our team",
        "work with us",
    )
    return any(token in normalized for token in recruiting_tokens)


def _brand_matched_recruiting_host(target_url: str, href: str, title: str = "") -> bool:
    target_host = _normalized_hostname_for_compare(target_url)
    href_host = _normalized_hostname_for_compare(href)
    if not target_host or not href_host:
        return False
    if href_host == target_host or href_host.endswith(f".{target_host}") or target_host.endswith(f".{href_host}"):
        return False
    target_labels = [part for part in target_host.split(".") if part and part not in {"www"}]
    href_labels = [part for part in href_host.split(".") if part and part not in {"www"}]
    shared_brand_labels = {part for part in target_labels if len(part) >= 4} & {part for part in href_labels if len(part) >= 4}
    if not shared_brand_labels:
        return False
    href_path = urlparse(str(href or "")).path
    if _has_recruiting_surface_signal(href_host) or _has_recruiting_surface_signal(href_path):
        return True
    return _has_recruiting_surface_signal(title)

def _hostname_in_employer_scope(target_url: str, href: str) -> bool:
    target_host = _normalized_hostname_for_compare(target_url)
    href_host = _normalized_hostname_for_compare(href)
    if not href_host:
        return False
    if href_host == target_host:
        return True
    if href_host.endswith(f".{target_host}") or target_host.endswith(f".{href_host}"):
        return True
    if _brand_matched_recruiting_host(target_url, href):
        return True
    if _is_known_ats_host(href_host):
        return True
    return False

def _is_career_taxonomy_url(url: str) -> bool:
    path_segments = [segment for segment in urlparse(url).path.casefold().split("/") if segment]
    if not path_segments:
        return False
    return any(segment in CAREER_TAXONOMY_SEGMENTS for segment in path_segments)

def _is_marketing_editorial_url(url: str) -> bool:
    path = urlparse(url).path.casefold()
    if any(token in path for token in ("/jobs/", "/req/", "/postings/", "/job/", "/positions/")):
        return False
    return any(token in path for token in (*MARKETING_EDITORIAL_TOKENS, *NON_JOB_PATH_TOKENS))

def _looks_like_job_link_text(text: str) -> bool:
    normalized = _normalize_text(text).casefold().strip("# ")
    if not normalized:
        return False
    if normalized in DEPARTMENT_LINK_TEXTS:
        return False
    if any(token in normalized for token in MARKETING_EDITORIAL_TOKENS):
        return False
    if any(segment in normalized for segment in ("careers", "join us", "our team")):
        return False
    words = [word for word in re.split(r"[^a-z0-9]+", normalized) if word]
    if len(words) >= 7 and (":" in normalized or not _title_has_role_shape(normalized)):
        return False
    strong_keywords = [keyword for keyword in ROLE_LINK_KEYWORDS if keyword not in AMBIGUOUS_ROLE_FAMILY_TOKENS]
    if any(keyword in words for keyword in strong_keywords):
        return True
    return len(words) >= 4 and _title_has_role_shape(normalized) and not _looks_like_landing_title(normalized, "")

def _detail_signals_for_capture(capture: ScrapedJobCapture | None, body_text: str) -> List[str]:
    if capture is None:
        return []
    signals: List[str] = []
    normalized_body = _normalize_text(body_text).casefold()
    if _likely_job_detail_url(capture.job_url):
        signals.append("detail_url")
    if capture.external_id and _looks_like_structured_job_tail(capture.external_id):
        signals.append("external_id")
    title_role_like = not _looks_like_landing_title(capture.title, capture.company)
    if title_role_like:
        signals.append("role_title")
    if any(pattern in normalized_body for pattern in DETAIL_SECTION_PATTERNS):
        signals.append("job_sections")
    if any(pattern in normalized_body for pattern in APPLY_SIGNAL_PATTERNS):
        signals.append("apply_or_req")
    if '"@type":"jobposting"' in normalized_body or '"@type": "jobposting"' in normalized_body:
        signals.append("jobposting_schema")
    metadata_fields = 0
    if capture.location:
        metadata_fields += 1
    if re.search(r"\b(full[- ]time|part[- ]time|contract|temporary|permanent|internship)\b", normalized_body):
        metadata_fields += 1
    if re.search(r"\b(?:req(?:uisition)?|job)\s*(?:id|#|number)\b", normalized_body):
        metadata_fields += 1
    if re.search(r"\b(team|department|business unit)\b", normalized_body):
        metadata_fields += 1
    if metadata_fields >= 2:
        signals.append("role_metadata_block")
    if title_role_like and capture.company not in {"", "Unknown"} and capture.location:
        signals.append("title_company_location")
    if title_role_like and capture.company not in {"", "Unknown"}:
        signals.append("title_company")
    return list(dict.fromkeys(signals))

def _is_navigation_heavy_packet(packet: Dict[str, Any]) -> bool:
    packet_type = str(packet.get("packet_type") or "")
    if packet_type in {"linkedin_query", "indeed_query"}:
        return True
    target_url = str(packet.get("target_url") or "")
    if packet_type == "manual_url" and not _likely_job_detail_url(target_url):
        return True
    return False

def _contains_location_signal(text: str) -> bool:
    normalized = _normalize_text(text)
    if not normalized:
        return False
    for pattern in ROLE_LOCATION_PATTERNS:
        if pattern.search(normalized):
            return True
    return False

CANADIAN_PROVINCE_TOKENS = (
    "ontario",
    "quebec",
    "british columbia",
    "alberta",
    "manitoba",
    "saskatchewan",
    "nova scotia",
    "new brunswick",
    "newfoundland",
    "newfoundland and labrador",
    "prince edward island",
    "northwest territories",
    "nunavut",
    "yukon",
)

def _coarse_country_from_location_text(text: str) -> str:
    normalized = _normalize_text(text).casefold()
    if not normalized:
        return ""
    if "canada" in normalized or re.search(r",\s*(?:on|qc|bc|ab|mb|sk|ns|nb|nl|pe|nt|nu|yt)\b", normalized):
        return "CA"
    if any(token in normalized for token in CANADIAN_PROVINCE_TOKENS):
        return "CA"
    if "united states" in normalized or "usa" in normalized or re.search(r"\bu\.?s\.?a?\.?\b", normalized):
        return "US"
    if "united kingdom" in normalized or re.search(r"\buk\b", normalized):
        return "UK"
    return ""

def _coarse_work_mode_from_location_text(text: str) -> str:
    normalized = _normalize_text(text).casefold()
    if not normalized:
        return ""
    if "remote" in normalized:
        return "remote"
    if "hybrid" in normalized:
        return "hybrid"
    if "on-site" in normalized or "onsite" in normalized or "on site" in normalized:
        return "onsite"
    return ""

def _sanitize_trace_label(value: str | None) -> str:
    normalized = re.sub(r"[^a-z0-9_-]+", "_", str(value or "").strip().casefold())
    return normalized.strip("_")
