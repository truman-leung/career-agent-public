from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List


def _score_text(value: Any) -> str:
    return "N/A" if value is None else f"{float(value):.2f}".rstrip("0").rstrip(".")


def _sorted_assessments(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    recommendation_order = {"APPLY": 0, "CONDITIONAL": 1, "HOLD": 2, "SKIP": 3}
    return sorted(
        records,
        key=lambda record: (
            recommendation_order.get(str(record.get("recommendation")), 99),
            -(float(record.get("strategic_score") or 0.0)),
            -(float(record.get("match_score") or 0.0)),
            str(record.get("company") or ""),
            str(record.get("title") or ""),
        ),
    )


def render_markdown(payload: Dict[str, Any]) -> str:
    records = _sorted_assessments(list(payload.get("records", [])))
    counts = Counter(record.get("recommendation") for record in records)

    lines = [f"# GPT-5.4 Strategic Second Pass — {payload.get('run', {}).get('date')}", ""]
    lines.append("## Scope")
    lines.append(f"- Source queue: {payload.get('run', {}).get('source_queue')}")
    lines.append(f"- Roles analyzed: {len(records)}")
    lines.append(f"- APPLY: {counts.get('APPLY', 0)}")
    lines.append(f"- CONDITIONAL: {counts.get('CONDITIONAL', 0)}")
    lines.append(f"- HOLD: {counts.get('HOLD', 0)}")
    lines.append(f"- SKIP: {counts.get('SKIP', 0)}")
    lines.append("")

    lines.append("## Ranked Summary")
    for index, record in enumerate(records, start=1):
        lines.append(
            f"- [{index}] {record.get('company')} — {record.get('title')} "
            f"({record.get('recommendation')}, Strategic {_score_text(record.get('strategic_score'))}, "
            f"Match {_score_text(record.get('match_score'))})"
        )
    lines.append("")

    lines.append("## Detailed Analysis")
    for index, record in enumerate(records, start=1):
        lines.append(f"### [{index}] {record.get('company')} — {record.get('title')}")
        lines.append(f"- Recommendation: {record.get('recommendation')}")
        lines.append(f"- Strategic Score: {_score_text(record.get('strategic_score'))}")
        lines.append(f"- Match Score: {_score_text(record.get('match_score'))}")
        lines.append(f"- Career Alignment: {record.get('career_alignment')}")
        lines.append(f"- Location: {record.get('location')}")
        lines.append(f"- L0 Flags: {', '.join(record.get('l0_flags') or []) or 'None'}")
        lines.append("")
        lines.append("#### Summary")
        lines.append(str(record.get("summary") or "No summary provided."))
        lines.append("")
        lines.append("#### Fit Analysis")
        for item in record.get("fit_analysis") or ["No explicit fit points recorded."]:
            lines.append(f"- {item}")
        lines.append("")
        lines.append("#### Gap Analysis")
        for item in record.get("gap_analysis") or ["No explicit gaps recorded."]:
            lines.append(f"- {item}")
        lines.append("")
        lines.append("#### Action")
        lines.append(str(record.get("action_item") or "No action recorded."))
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    input_path = repo_root / "data" / "staging" / "2026-04-02_gpt54_second_pass_assessments.json"
    queue_path = repo_root / "data" / "staging" / "2026-04-02_strategist" / "queue.json"
    output_dir = repo_root / "data" / "reports" / "gpt54_second_pass"
    output_dir.mkdir(parents=True, exist_ok=True)

    payload = json.loads(input_path.read_text(encoding="utf-8"))
    queue_payload = json.loads(queue_path.read_text(encoding="utf-8"))
    queue_index = {
        record["canonical_record_id"]: json.loads(Path(record["input_path"]).read_text(encoding="utf-8"))
        for record in queue_payload.get("records", [])
    }
    enriched_records: List[Dict[str, Any]] = []
    for record in payload.get("records", []):
        input_record = queue_index.get(record.get("record_id"), {})
        merged = dict(record)
        merged.setdefault("company", input_record.get("company"))
        merged.setdefault("title", input_record.get("title"))
        merged.setdefault("location", input_record.get("location"))
        merged.setdefault("l0_flags", list(input_record.get("l0", {}).get("flags", [])))
        enriched_records.append(merged)
    payload["records"] = enriched_records
    markdown = render_markdown(payload)
    markdown_path = output_dir / "2026-04-02_GPT54_Second_Pass.md"
    json_path = output_dir / "2026-04-02_GPT54_Second_Pass.json"

    markdown_path.write_text(markdown, encoding="utf-8")
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(markdown_path)
    print(json_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
