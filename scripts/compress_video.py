#!/usr/bin/env python3
import subprocess
import sys
from pathlib import Path

from common import detect_source_type, ensure_project_dirs, log, state_exists, touch_state

SUPPORTED_VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".webm", ".avi", ".m4v"}

FFMPEG_VIDEOCODEC = "libx264"
FFMPEG_PRESET = "medium"
FFMPEG_CRF = "23"
FFMPEG_AUDIOCODEC = "aac"
FFMPEG_AUDIOBITRATE = "128k"


def find_lecture_video(project_dir: Path) -> Path | None:
    lecture_video = project_dir / "work" / "lecture_source.mp4"
    if lecture_video.exists():
        return lecture_video

    source_dir = project_dir / "source"
    if source_dir.exists():
        candidates = sorted([p for p in source_dir.iterdir() if p.is_file()])
        videos = [p for p in candidates if p.suffix.lower() in SUPPORTED_VIDEO_EXTS]
        if len(videos) == 1:
            return videos[0]

    return None


def compress_video_file(video_path: Path, output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    out_path = output_dir / f"{video_path.stem}_compressed.mp4"
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(video_path),
        "-c:v",
        FFMPEG_VIDEOCODEC,
        "-preset",
        FFMPEG_PRESET,
        "-crf",
        FFMPEG_CRF,
        "-c:a",
        FFMPEG_AUDIOCODEC,
        "-b:a",
        FFMPEG_AUDIOBITRATE,
        str(out_path),
    ]
    subprocess.run(cmd, check=True)
    return out_path


def process_project(project_dir: Path):
    ensure_project_dirs(project_dir)

    if state_exists(project_dir, "compression_done"):
        log("Compression already done; skipping.")
        return

    if not state_exists(project_dir, "summary_done"):
        raise RuntimeError("Cannot compress before summary_done")

    source_type = detect_source_type(project_dir)
    video_path = find_lecture_video(project_dir)

    if video_path is None:
        log(f"No video found for {project_dir.name}; skipping compression.")
        touch_state(project_dir, "compression_skipped")
        return

    final_dir = project_dir / "final" / "videos"
    final_dir.mkdir(parents=True, exist_ok=True)

    log(f"Project: {project_dir.name}")
    log(f"Source type: {source_type}")
    log(f"Compressing: {video_path.name}")

    out_path = compress_video_file(video_path, final_dir)
    log(f"Wrote: {out_path.name}")

    touch_state(project_dir, "compression_done")
    log("State written: compression_done")


def main():
    if len(sys.argv) != 2:
        print("Usage: compress_video.py <project_dir>")
        sys.exit(1)

    project_dir = Path(sys.argv[1]).resolve()
    if not project_dir.exists():
        raise FileNotFoundError(project_dir)

    process_project(project_dir)


if __name__ == "__main__":
    main()
