#!/usr/bin/env python3
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from common import detect_source_type, ensure_project_dirs, log, state_exists, touch_state

SUPPORTED_AUDIO_EXTS = {".mp3", ".m4a", ".wav", ".flac", ".aac", ".ogg", ".opus"}
SUPPORTED_VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".webm", ".avi", ".m4v"}


def find_canonical_media(project_dir: Path) -> Path | None:
    """
    Prefer the prepared canonical media in work/source_video.* or work/source_audio.*.
    Do not include raw source media in the final package.
    """
    work_dir = project_dir / "work"
    if not work_dir.exists():
        return None

    candidates = []
    for p in sorted(work_dir.iterdir()):
        if not p.is_file():
            continue
        suffix = p.suffix.lower()
        if p.name.startswith("source_video") and suffix in SUPPORTED_VIDEO_EXTS:
            candidates.append(p)
        elif p.name.startswith("source_audio") and suffix in SUPPORTED_AUDIO_EXTS:
            candidates.append(p)

    if not candidates:
        return None

    return candidates[0]


def get_slide_text_files(project_dir: Path) -> list[Path]:
    candidates = []
    for folder in [
        project_dir / "work" / "presentation" / "text",
    ]:
        if not folder.exists():
            continue
        for p in sorted(folder.rglob("*.txt")):
            if p.is_file():
                candidates.append(p)

    seen = set()
    unique = []
    for p in candidates:
        key = p.resolve()
        if key in seen:
            continue
        seen.add(key)
        unique.append(p)
    return unique


def get_note_file(project_dir: Path) -> Path | None:
    notes_dir = project_dir / "export" / "notes"
    if not notes_dir.exists():
        return None
    notes = sorted(notes_dir.glob("*.md"))
    return notes[0] if notes else None


def build_manifest(project_dir: Path) -> dict:
    note = get_note_file(project_dir)
    video = find_canonical_media(project_dir)
    slides = get_slide_text_files(project_dir)

    return {
        "project": project_dir.name,
        "source_type": detect_source_type(project_dir),
        "packaged_at": datetime.now(timezone.utc).isoformat(),
        "note": note.name if note else None,
        "video": video.name if video else None,
        "slide_text": [p.name for p in slides],
    }


def build_package_dir(project_dir: Path) -> Path:
    package_dir = project_dir / "export" / "package"
    if package_dir.exists():
        shutil.rmtree(package_dir, ignore_errors=True)
    package_dir.mkdir(parents=True, exist_ok=True)
    return package_dir


def copy_contents(project_dir: Path, package_dir: Path):
    video = find_canonical_media(project_dir)
    slides = get_slide_text_files(project_dir)
    note = get_note_file(project_dir)

    if video:
        vids_dir = package_dir / "videos"
        vids_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(video, vids_dir / video.name)

    if slides:
        slides_dir = package_dir / "slide_text"
        slides_dir.mkdir(parents=True, exist_ok=True)
        for p in slides:
            shutil.copy2(p, slides_dir / p.name)

    if note:
        notes_dir = package_dir / "notes"
        notes_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(note, notes_dir / note.name)

    manifest = build_manifest(project_dir)
    (package_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def create_7z_archive(package_dir: Path, output_path: Path):
    if output_path.exists():
        output_path.unlink()
    subprocess.run(
        [
            "7z",
            "a",
            "-t7z",
            str(output_path),
            ".",
        ],
        cwd=str(package_dir),
        check=True,
    )


def process_project(project_dir: Path):
    ensure_project_dirs(project_dir)

    if state_exists(project_dir, "finalized"):
        log("Already finalized; skipping.")
        return

    if not state_exists(project_dir, "summary_done"):
        raise RuntimeError("Cannot package before summary_done")

    source_type = detect_source_type(project_dir)

    package_dir = build_package_dir(project_dir)
    copy_contents(project_dir, package_dir)

    output_name = f"{project_dir.name}.7z"
    output_path = project_dir / "export" / output_name

    log(f"Project: {project_dir.name}")
    log(f"Source type: {source_type}")
    log(f"Creating package: {output_name}")

    create_7z_archive(package_dir, output_path)

    touch_state(project_dir, "finalized")
    log("State written: finalized")


def main():
    if len(sys.argv) != 2:
        print("Usage: package_project.py <project_dir>")
        sys.exit(1)

    project_dir = Path(sys.argv[1]).resolve()
    if not project_dir.exists():
        raise FileNotFoundError(project_dir)

    process_project(project_dir)


if __name__ == "__main__":
    main()
