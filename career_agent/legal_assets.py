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

"""Centralize exact legal text and header helpers for shipped repo surfaces."""

from pathlib import Path

PRIVATE_OWNER_FULL_NAME = "Truman" + " Chi Yau Leung"
PRIVATE_OWNER_EMAIL = "truman" + ".leung@" + "gmail.com"
COPYRIGHT_NOTICE_LINE = f"**Copyright © 2026 {PRIVATE_OWNER_FULL_NAME}. All rights reserved.**"
SOURCE_HEADER_COPYRIGHT_LINE = f"Copyright (c) 2026 {PRIVATE_OWNER_FULL_NAME}. All rights reserved."
PROPRIETARY_IP_NOTICE = (
    "The raw syntax in this repository was generated via AI assistance. However, the system "
    "architecture, API integration, requirements, logic compilation, and agentic orchestration "
    f"are the proprietary intellectual property of {PRIVATE_OWNER_FULL_NAME}."
)


DOC_NOTICE_MARKDOWN = (
    "### License & Intellectual Property Notice\n"
    f"{COPYRIGHT_NOTICE_LINE}\n\n"
    f"{PROPRIETARY_IP_NOTICE}\n\n"
    "The structural arrangement and access to the backend service are licensed under the "
    "**PolyForm Noncommercial 1.0.0 License** and are subject to the project's Terms of Service.\n\n"
    "* **Personal Use:** Free of charge. Requires a valid API key.\n"
    "* **Commercial Use:** Strictly prohibited without a paid commercial license agreement.\n\n"
    "By cloning this repository or utilizing the API, you agree to the `TERMS_OF_SERVICE.md`.\n"
)


HASH_SOURCE_HEADER = f"""# ==============================================================================
# {SOURCE_HEADER_COPYRIGHT_LINE}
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
"""


XML_SOURCE_HEADER = f"""<!--
==============================================================================
{SOURCE_HEADER_COPYRIGHT_LINE}
PROPRIETARY COMPILATION & ARCHITECTURE NOTICE

This file is part of a system governed by the PolyForm Noncommercial 1.0.0
License and the project Terms of Service.

While the raw syntax may be AI-generated, the architectural compilation,
API integrations, and systems design are proprietary.

Execution requires an active, authenticated API connection to the backend
service. Commercial use (including enterprise integration, revenue
generation, or SaaS deployment) is strictly prohibited without a paid
commercial agreement.

See TERMS_OF_SERVICE.md and LICENSE.md for details.
==============================================================================
-->
"""


TERMS_OF_SERVICE_TEXT = (
    "# Terms of Service & API Access Agreement\n\n"
    f"By accessing, configuring, or executing the client software within this repository, you agree to the following terms set forth by {PRIVATE_OWNER_FULL_NAME}:\n\n"
    "## 1. API Authorization\n"
    "Execution of this software requires an active API key connected to an authorized backend account. Attempting to bypass, reverse-engineer, or circumvent the API authentication framework constitutes a breach of these terms.\n\n"
    "## 2. Non-Commercial Use (Free Tier)\n"
    "Access to the API and the underlying logic is provided free of charge strictly for personal, non-commercial use.\n\n"
    "## 3. Commercial Use Restriction\n"
    'Any commercial use is strictly prohibited without a separate, negotiated commercial license agreement. "Commercial use" is defined as, but not limited to:\n\n'
    "* Internal operations within a for-profit or non-profit enterprise.\n"
    "* Integration into a commercial Software-as-a-Service (SaaS) platform.\n"
    "* Utilizing the tool to generate direct or indirect revenue.\n"
    "* Providing the software's output as a service or deliverable to third-party clients.\n\n"
    "## 4. Commercial Inquiries\n"
    f"For commercial licensing and enterprise API access, please contact: **{PRIVATE_OWNER_EMAIL}**.\n\n"
    "## 5. Enforcement and Revocation\n"
    f"{PRIVATE_OWNER_FULL_NAME} reserves the right to immediately revoke API access and terminate this agreement without notice if a breach of the non-commercial terms is detected.\n\n"
    "## 6. Liability\n"
    'The software and API access are provided "as-is", without warranty of any kind, express or implied.\n'
)


ENV_EXAMPLE_TEXT = """# ==============================================================================
# CLIENT CONFIGURATION
# ==============================================================================

# TODO: Update this value once the backend service is deployed to a live domain or VPS.
# For local testing, this can temporarily point to your local development server.
API_BASE_URL="[PLACEHOLDER_API_URL]"

# TODO: Insert your assigned API key here once the key generation portal is live.
API_KEY="[PLACEHOLDER_API_KEY]"
"""


POLYFORM_NONCOMMERCIAL_LICENSE_TEXT = """# PolyForm Noncommercial License 1.0.0

## Acceptance
In order to get any license under these terms, you must agree to them as both strict obligations and conditions to all your licenses.

## Copyright License
The licensor grants you a copyright license for the software to do everything you might do with the software that would otherwise infringe the licensor's copyright in it for any permitted purpose. However, you may only distribute the software according to [Distribution License](#distribution-license) and make changes or new works based on the software according to [Changes and New Works License](#changes-and-new-works-license).

## Distribution License
The licensor grants you an additional copyright license to distribute copies of the software. Your license to distribute covers distributing the software with changes and new works permitted by [Changes and New Works License](#changes-and-new-works-license).

## Notices
You must ensure that anyone who gets a copy of any part of the software from you also gets a copy of these terms or the URL for them above, as well as copies of any plain-text lines beginning with `Required Notice:` that the licensor provided with the software. For example:

> Required Notice: Copyright Yoyodyne, Inc. (http://example.com)

## Changes and New Works License
The licensor grants you an additional copyright license to make changes and new works based on the software for any permitted purpose.

## Patent License
The licensor grants you a patent license for the software that covers patent claims the licensor can license, or becomes able to license, that you would infringe by using the software.

## Noncommercial Purposes
Any noncommercial purpose is a permitted purpose.

## Personal Uses
Personal use for research, experiment, and testing for the benefit of public knowledge, personal study, private entertainment, hobby projects, amateur pursuits, or religious observance, without any anticipated commercial application, is use for a permitted purpose.

## Noncommercial Organizations
Use by any charitable organization, educational institution, public research organization, public safety or health organization, environmental protection organization, or government institution is use for a permitted purpose regardless of the source of funding or obligations resulting from the funding.

## Fair Use
You may have "fair use" rights for the software under the law. These terms do not limit them.

## No Other Rights
These terms do not allow you to sublicense or transfer any of your licenses to anyone else, or prevent the licensor from granting licenses to anyone else. These terms do not imply any other licenses.

## Patent Defense
If you make any written claim that the software infringes or contributes to infringement of any patent, your patent license for the software granted under these terms ends immediately. If your company makes such a claim, your patent license ends immediately for work on behalf of your company.

## Violations
The first time you are notified in writing that you have violated any of these terms, or done anything with the software not covered by your licenses, your licenses can nonetheless continue if you come into full compliance with these terms, and take practical steps to correct past violations, within 32 days of receiving notice. Otherwise, all your licenses end immediately.

## No Liability
As far as the law allows, the software comes as is, without any warranty or condition, and the licensor will not be liable to you for any damages arising out of these terms or the use or nature of the software, under any kind of legal claim.

## Definitions
The licensor is the individual or entity offering these terms, and the software is the software the licensor makes available under these terms.

You refers to the individual or entity agreeing to these terms.

Your company is any legal entity, sole proprietorship, or other kind of organization that you work for, plus all organizations that have control over, are under the control of, or are under common control with that organization. Control means ownership of substantially all the assets of an entity, or the power to direct its management and policies by vote, contract, or otherwise. Control can be direct or indirect.

Your licenses are all the licenses granted to you for the software under these terms.

Use means anything you do with the software requiring one of your licenses.
"""


LEGAL_ROOT_FILES = {"LICENSE.md", "TERMS_OF_SERVICE.md", ".env.example"}


APPROVED_LEGAL_BLOCKS = (
    DOC_NOTICE_MARKDOWN,
    HASH_SOURCE_HEADER,
    XML_SOURCE_HEADER,
)


def render_source_header(path: str | Path) -> str:
    """Return the exact legal header block for a shipped source/config file."""
    file_path = Path(path)
    if file_path.suffix.lower() == ".plist":
        return XML_SOURCE_HEADER
    return HASH_SOURCE_HEADER


def has_source_header(text: str, path: str | Path) -> bool:
    """Check whether a shipped file already carries the exact legal header."""
    header = render_source_header(path)
    file_path = Path(path)
    if file_path.suffix.lower() == ".plist":
        if text.startswith("<?xml"):
            return header in text.split("<plist", 1)[0]
        return text.startswith(header)
    if text.startswith("#!"):
        return text.split("\n", 1)[1].startswith(header)
    return text.startswith(header)


def insert_source_header(text: str, path: str | Path) -> str:
    """Insert the exact legal header while preserving required preambles."""
    if has_source_header(text, path):
        return text

    file_path = Path(path)
    header = render_source_header(path)
    if file_path.suffix.lower() == ".plist":
        remainder = text
        prefix = ""
        if remainder.startswith("<?xml"):
            declaration, _, remainder = remainder.partition("\n")
            prefix = declaration + "\n"
        if remainder.startswith("<!DOCTYPE"):
            lines = remainder.splitlines(keepends=True)
            doctype_lines: list[str] = []
            while lines:
                line = lines.pop(0)
                doctype_lines.append(line)
                if ">" in line:
                    break
            prefix += "".join(doctype_lines)
            remainder = "".join(lines)
        return f"{prefix}{header}{remainder}"

    if text.startswith("#!"):
        shebang, _, remainder = text.partition("\n")
        return f"{shebang}\n{header}{remainder}"
    return f"{header}{text}"


def protect_approved_legal_blocks(text: str) -> tuple[str, dict[str, str]]:
    """Temporarily replace approved legal blocks so sanitizers do not rewrite them."""
    replacements: dict[str, str] = {}
    protected_text = text
    for index, block in enumerate(APPROVED_LEGAL_BLOCKS):
        if block not in protected_text:
            continue
        token = f"__CAREER_AGENT_LEGAL_BLOCK_{index}__"
        replacements[token] = block
        protected_text = protected_text.replace(block, token)
    return protected_text, replacements


def restore_approved_legal_blocks(text: str, replacements: dict[str, str]) -> str:
    """Put back approved legal blocks after sanitization."""
    restored = text
    for token, block in replacements.items():
        restored = restored.replace(token, block)
    return restored


def strip_approved_legal_blocks(text: str, relative_path: str | None = None) -> str:
    """Remove approved legal text before scanning an export for banned strings."""
    if relative_path in LEGAL_ROOT_FILES:
        return ""

    stripped = text
    for block in APPROVED_LEGAL_BLOCKS:
        stripped = stripped.replace(block, "")
    return stripped
