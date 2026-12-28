#!/usr/bin/env python3
import re
from pathlib import Path


def log(msg: str):
    print(msg, flush=True)


def detect_source_type(project_dir: Path) -> str:
    """
    Expected layout:
      projects/<type>/<project>
    """
    source_type = project_dir.parent.name
    if not source_type or source_type in {".", ".."} or "/" in source_type:
        raise RuntimeError(f"Invalid project bucket '{source_type}'")
    return source_type


def ensure_project_dirs(project_dir: Path, subdirs: list[str] | None = None):
    if subdirs is None:
        subdirs = [
            "source",
            "work",
            "work/input",
            "work/presentation",
            "work/presentation/text",
            "work/tmp",
            "export",
            "export/notes",
            "export/package",
            "state",
            "transcripts",
        ]
    for sub in subdirs:
        (project_dir / sub).mkdir(parents=True, exist_ok=True)


def touch_state(project_dir: Path, name: str):
    state_file = project_dir / "state" / name
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text("", encoding="utf-8")


def state_exists(project_dir: Path, name: str) -> bool:
    return (project_dir / "state" / name).exists()


def read_text_files(folder: Path, suffix: str = ".txt") -> list[str]:
    if not folder.exists():
        return []
    parts = []
    for p in sorted(folder.glob(f"*{suffix}")):
        if p.is_file():
            text = p.read_text(encoding="utf-8").strip()
            if text:
                parts.append(text)
    return parts


def yaml_list(values: list[str]) -> str:
    cleaned = [v.strip() for v in values if v and v.strip()]
    if not cleaned:
        return "[]"
    escaped = [v.replace('"', '\\"') for v in cleaned]
    return "[\"" + "\", \"".join(escaped) + "\"]"


def strip_leading_title(body: str) -> str:
    lines = body.splitlines()
    i = 0
    while i < len(lines) and not lines[i].strip():
        i += 1
    if i < len(lines) and re.match(r"^#{1,6}\s+\S+", lines[i].strip()):
        lines = lines[i + 1 :]
    return "\n".join(lines).strip()
