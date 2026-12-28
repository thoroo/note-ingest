#!/usr/bin/env python3
import json
import re
import sys
from datetime import datetime
from pathlib import Path

from openai import OpenAI

from common import (
    detect_source_type,
    ensure_project_dirs,
    log,
    read_text_files,
    state_exists,
    strip_leading_title,
    touch_state,
    yaml_list,
)

OPENAI_MODEL = "gpt-5.4"
INSTRUCTIONS_DIR = Path(__file__).resolve().parents[1] / "instructions"

SYSTEM_PROMPT = """
You are writing an Obsidian summary note.
Shared requirements:
- Write in English.
- Do not include a title heading; the filename is the title.
- Do not repeat metadata in the body.
- Start the note body with "## Summary".
- Output Markdown only.
- Keep the note concise but useful.
- Do not invent facts.
- If transcript and slides overlap, deduplicate overlapping content.
- Do not mention that the note was generated from transcript or slides.
- Follow the user-provided prompt closely.
- Do not ignore source-type-specific instructions.
""".strip()

DEFAULT_INSTRUCTIONS = {
    "footer_tag": "#source/lecture",
    "metadata_prompt": """
Infer conservative metadata from the transcript and/or presentation text.
Return JSON only.
Do not guess.
Only include fields you are reasonably confident about.
""".strip(),
    "summary_prompt": """
Summarize the source faithfully and concisely in Markdown.
Do not invent facts.
Prioritize fidelity over polish.
Return Markdown only.
""".strip(),
    "metadata_fields": {
        "title": "string",
        "presenter": "list",
        "course": "list",
        "respondent": "list",
        "opponent": "list",
        "grading_committee": "list",
        "hasTopic": "list",
        "organization": "list",
        "date": "string",
        "part": "string",
        "aliases": "list",
    },
}

client = OpenAI()


def collect_transcript_text(project_dir: Path) -> str:
    return "\n\n".join(read_text_files(project_dir / "transcripts", ".txt"))


def collect_presentation_text(project_dir: Path) -> str:
    parts = []
    for folder in [
        project_dir / "work" / "presentation" / "text",
        project_dir / "work" / "presentation",
    ]:
        parts.extend(read_text_files(folder, ".txt"))
    seen = set()
    unique = []
    for part in parts:
        if part in seen:
            continue
        seen.add(part)
        unique.append(part)
    return "\n\n".join(unique)


def parse_source_hint(project_dir: Path) -> dict:
    meta = {
        "title_hint": project_dir.name,
        "date": "",
    }
    source_dir = project_dir / "source"
    if source_dir.exists():
        files = sorted([p for p in source_dir.iterdir() if p.is_file()])
        if files:
            meta["title_hint"] = files[0].stem
    m_date = re.search(r"(\d{4}-\d{2}-\d{2})", meta["title_hint"])
    if m_date:
        meta["date"] = m_date.group(1)
    return meta


def ensure_list(value):
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def load_bucket_instructions(source_type: str) -> dict:
    path = INSTRUCTIONS_DIR / f"{source_type}.json"
    if not path.exists():
        return DEFAULT_INSTRUCTIONS

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return DEFAULT_INSTRUCTIONS

        return {
            "footer_tag": str(data.get("footer_tag", DEFAULT_INSTRUCTIONS["footer_tag"])).strip()
            or DEFAULT_INSTRUCTIONS["footer_tag"],
            "metadata_prompt": str(data.get("metadata_prompt", DEFAULT_INSTRUCTIONS["metadata_prompt"])).strip()
            or DEFAULT_INSTRUCTIONS["metadata_prompt"],
            "summary_prompt": str(data.get("summary_prompt", DEFAULT_INSTRUCTIONS["summary_prompt"])).strip()
            or DEFAULT_INSTRUCTIONS["summary_prompt"],
            "metadata_fields": data.get("metadata_fields", DEFAULT_INSTRUCTIONS["metadata_fields"]),
        }
    except Exception:
        return DEFAULT_INSTRUCTIONS


def footer_tag_for(instructions: dict) -> str:
    return str(instructions.get("footer_tag", DEFAULT_INSTRUCTIONS["footer_tag"])).strip() or DEFAULT_INSTRUCTIONS["footer_tag"]


def metadata_fields_for(instructions: dict) -> dict:
    fields = instructions.get("metadata_fields", DEFAULT_INSTRUCTIONS["metadata_fields"])
    if not isinstance(fields, dict) or not fields:
        return DEFAULT_INSTRUCTIONS["metadata_fields"]
    return fields


def build_metadata_schema_prompt(source_type: str, instructions: dict) -> str:
    fields = metadata_fields_for(instructions)

    lines = [
        f"Source type: {source_type}",
        "Return JSON only with these keys:",
    ]
    for key in fields.keys():
        lines.append(f"- {key}")

    lines.append("")
    lines.append("Field rules:")

    for key, kind in fields.items():
        if kind == "list":
            lines.append(f"- {key}: return a list if confidently identifiable; otherwise []")
        elif kind == "string":
            lines.append(f"- {key}: return a string; otherwise \"\"")
        else:
            lines.append(f"- {key}: follow the instruction carefully")

    return "\n".join(lines).strip()


def infer_metadata_from_content(
    transcript_text: str,
    presentation_text: str,
    source_type: str,
    instructions: dict,
) -> dict:
    metadata_prompt = instructions["metadata_prompt"]
    schema_prompt = build_metadata_schema_prompt(source_type, instructions)

    prompt = f"""
{metadata_prompt}

{schema_prompt}

Rules:
- The title must be in English.
- If the source title is Swedish or mixed-language, translate it naturally into English.
- Only include values you are reasonably confident about.
- If unknown, use [] for list fields and "" for scalar fields.
- Do not guess.
- Prefer exact names if explicitly stated.
- If no clear date is stated, leave date empty.
- If the event is not part of a sequence, leave part empty when applicable.

Transcript:
{transcript_text[:12000]}

Presentation text:
{presentation_text[:12000]}
""".strip()

    response = client.chat.completions.create(
        model=OPENAI_MODEL,
        messages=[
            {"role": "system", "content": "You extract conservative metadata from the provided content. Output JSON only."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.0,
    )

    text = response.choices[0].message.content.strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        data = {}

    normalized = {
        "title": data.get("title", "") or "",
        "presenter": ensure_list(data.get("presenter", [])),
        "course": ensure_list(data.get("course", [])),
        "respondent": ensure_list(data.get("respondent", [])),
        "opponent": ensure_list(data.get("opponent", [])),
        "grading_committee": ensure_list(data.get("grading_committee", [])),
        "hasTopic": ensure_list(data.get("hasTopic", [])),
        "organization": ensure_list(data.get("organization", [])),
        "date": data.get("date", "") or "",
        "part": data.get("part", "") or "",
        "aliases": ensure_list(data.get("aliases", [])),
    }

    allowed = set(metadata_fields_for(instructions).keys()) | {"title"}
    return {k: v for k, v in normalized.items() if k in allowed}


def derive_note_title(meta: dict, fallback: str) -> str:
    title = (meta.get("title") or "").strip()
    if title:
        return title
    return fallback.strip() or "Lecture"


def build_frontmatter(meta: dict, created: str, instructions: dict) -> str:
    fields = metadata_fields_for(instructions)
    lines = ["---"]

    for key, kind in fields.items():
        value = meta.get(key)
        if kind == "list":
            if isinstance(value, list) and value:
                lines.append(f"{key}: {yaml_list(value)}")
        elif kind == "string":
            if isinstance(value, str) and value.strip():
                lines.append(f"{key}: {value.strip()}")
        else:
            if isinstance(value, list) and value:
                lines.append(f"{key}: {yaml_list(value)}")
            elif isinstance(value, str) and value.strip():
                lines.append(f"{key}: {value.strip()}")

    lines.append(f"created: {created}")
    lines.extend(["---", ""])
    return "\n".join(lines)


def build_nonempty_metadata_context(meta: dict) -> str:
    lines = []
    for key in [
        "title",
        "presenter",
        "course",
        "respondent",
        "opponent",
        "grading_committee",
        "hasTopic",
        "organization",
        "date",
        "part",
        "aliases",
    ]:
        value = meta.get(key)
        if isinstance(value, list) and value:
            lines.append(f"- {key}: {value}")
        elif isinstance(value, str) and value.strip():
            lines.append(f"- {key}: {value.strip()}")
    return "\n".join(lines).strip()


def shared_prompt(meta: dict, instructions: dict) -> str:
    footer = footer_tag_for(instructions)
    metadata_context = build_nonempty_metadata_context(meta)

    return f"""
Known metadata (for context only; do not repeat it in the note body):
{metadata_context if metadata_context else "- (none)"}

The note will end with:
{footer}
Do not include the footer tag in the body itself.
""".strip()


def type_addendum(combined_text: str, instructions: dict) -> str:
    summary_prompt = instructions["summary_prompt"]
    return f"""
{summary_prompt}

Source material:
{combined_text}
""".strip()


def call_llm_summary(combined_text: str, meta: dict, instructions: dict) -> str:
    user_prompt = f"""
{shared_prompt(meta, instructions)}
{type_addendum(combined_text, instructions)}
General requirements:
- Write in English.
- Do not include a title heading; the filename is the title.
- Do not repeat metadata in the body.
- Output Markdown only.
- Keep the note concise but useful.
- Do not invent facts.
- If transcript and slides overlap, deduplicate overlapping content.
- Do not mention that the note was generated from transcript or slides.
""".strip()

    response = client.chat.completions.create(
        model=OPENAI_MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.2,
    )
    return response.choices[0].message.content.strip()


def write_note(project_dir: Path, note_title: str, note_body: str, frontmatter: str, instructions: dict) -> Path:
    notes_dir = project_dir / "export" / "notes"
    notes_dir.mkdir(parents=True, exist_ok=True)
    note_path = notes_dir / f"{note_title}.md"
    clean_body = strip_leading_title(note_body)
    content = (
        frontmatter
        + clean_body
        + "\n\n---\n\n"
        + footer_tag_for(instructions)
        + "\n#create-backlinks\n"
    )
    note_path.write_text(content, encoding="utf-8")
    return note_path


def process_project(project_dir: Path):
    ensure_project_dirs(project_dir)

    if state_exists(project_dir, "summary_done"):
        log("Summary already done; skipping.")
        return

    source_type = detect_source_type(project_dir)
    instructions = load_bucket_instructions(source_type)

    transcript_text = collect_transcript_text(project_dir)
    presentation_text = collect_presentation_text(project_dir)

    if not transcript_text and not presentation_text:
        raise RuntimeError("No transcript or presentation text available for summarization")

    source_hint = parse_source_hint(project_dir)
    content_meta = infer_metadata_from_content(
        transcript_text,
        presentation_text,
        source_type,
        instructions,
    )

    content_meta["title"] = content_meta.get("title") or source_hint.get("title_hint", "")
    if not content_meta.get("date"):
        content_meta["date"] = source_hint.get("date", "")

    note_title = derive_note_title(content_meta, source_hint.get("title_hint", "Lecture"))
    created = datetime.now().strftime("%Y-%m-%d")

    combined_parts = []
    if transcript_text:
        combined_parts.append("## Transcript\n" + transcript_text)
    if presentation_text:
        combined_parts.append("## Presentation text\n" + presentation_text)
    combined_text = "\n\n".join(combined_parts)

    log("Generating summary...")
    summary_md = call_llm_summary(combined_text, content_meta, instructions)

    if "aliases" in metadata_fields_for(instructions):
        aliases = list(dict.fromkeys([a for a in content_meta.get("aliases", []) if a.strip() and a != note_title]))
        if note_title not in aliases:
            aliases.insert(0, note_title)
        content_meta["aliases"] = aliases

    frontmatter = build_frontmatter(content_meta, created, instructions)
    note_path = write_note(project_dir, note_title, summary_md, frontmatter, instructions)

    touch_state(project_dir, "summary_done")
    log(f"Summary written: {note_path}")
    log("State written: summary_done")


def main():
    if len(sys.argv) != 2:
        print("Usage: summarize_source.py <project_dir>")
        sys.exit(1)

    project_dir = Path(sys.argv[1]).resolve()
    if not project_dir.exists():
        raise FileNotFoundError(project_dir)

    process_project(project_dir)


if __name__ == "__main__":
    main()
