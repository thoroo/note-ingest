#!/usr/bin/env python3
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from common import detect_source_type, ensure_project_dirs, log, state_exists, touch_state

SUPPORTED_AUDIO_EXTS = {".mp3", ".m4a", ".wav", ".flac", ".aac", ".ogg", ".opus"}
SUPPORTED_VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".webm", ".avi", ".m4v"}
SUPPORTED_PRESENTATION_EXTS = {".pptx", ".ppt", ".odp", ".pdf"}
SUPPORTED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"}
SUPPORTED_ARCHIVE_EXTS = {".zip", ".7z"}


def clear_dir_contents(directory: Path):
    if not directory.exists():
        return
    for item in directory.iterdir():
        if item.is_dir():
            shutil.rmtree(item, ignore_errors=True)
        else:
            try:
                item.unlink()
            except FileNotFoundError:
                pass


def is_audio_file(path: Path) -> bool:
    return path.is_file() and path.suffix.lower().strip() in SUPPORTED_AUDIO_EXTS


def is_video_file(path: Path) -> bool:
    return path.is_file() and path.suffix.lower().strip() in SUPPORTED_VIDEO_EXTS


def is_presentation_file(path: Path) -> bool:
    suffix = path.suffix.lower().strip()
    return suffix in SUPPORTED_PRESENTATION_EXTS or suffix in SUPPORTED_IMAGE_EXTS


def is_archive_file(path: Path) -> bool:
    return path.is_file() and path.suffix.lower().strip() in SUPPORTED_ARCHIVE_EXTS


def scan_source_dir(project_dir: Path):
    source_dir = project_dir / "source"
    if not source_dir.exists():
        raise FileNotFoundError(f"Source directory not found: {source_dir}")

    files = sorted([p for p in source_dir.iterdir() if p.is_file()])
    log(f"Scanning source directory: {source_dir}")
    if files:
        for f in files:
            log(f"  found: {repr(f.name)} suffix={repr(f.suffix)} is_file={f.is_file()}")
    else:
        log("  no top-level files found")

    archives = [p for p in files if is_archive_file(p)]
    videos = [p for p in files if is_video_file(p)]
    audios = [p for p in files if is_audio_file(p)]
    presentations = [p for p in files if is_presentation_file(p)]

    log(f"  classified archives: {[p.name for p in archives]}")
    log(f"  classified videos: {[p.name for p in videos]}")
    log(f"  classified audios: {[p.name for p in audios]}")
    log(f"  classified presentations: {[p.name for p in presentations]}")

    if len(archives) > 1:
        raise RuntimeError("Multiple archives found in source/. Please upload only one archive.")
    if len(videos) > 1:
        raise RuntimeError("Multiple videos found directly in source/. Please upload only one video or one archive.")
    if len(audios) > 1:
        raise RuntimeError("Multiple audio files found directly in source/. Please upload only one audio file or one archive.")

    return archives, videos, audios, presentations


def extract_archive(archive_path: Path, dest_dir: Path):
    dest_dir.mkdir(parents=True, exist_ok=True)
    suffix = archive_path.suffix.lower().strip()

    if suffix == ".zip":
        with zipfile.ZipFile(archive_path, "r") as zf:
            zf.extractall(dest_dir)
    elif suffix == ".7z":
        subprocess.run(
            ["7z", "x", "-y", f"-o{dest_dir}", str(archive_path)],
            check=True,
        )
    else:
        raise ValueError(f"Unsupported archive type: {archive_path.suffix}")


def combine_videos(video_paths: list[Path], output_path: Path) -> Path:
    if not video_paths:
        raise ValueError("No video files provided for combination")

    output_path.parent.mkdir(parents=True, exist_ok=True)

    if len(video_paths) == 1:
        shutil.copy2(video_paths[0], output_path)
        return output_path

    concat_list = output_path.parent / "concat_list.txt"
    lines = []
    for p in video_paths:
        escaped = str(p).replace("'", "'\\''")
        lines.append(f"file '{escaped}'")
    concat_list.write_text("\n".join(lines) + "\n", encoding="utf-8")

    try:
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_list),
                "-c",
                "copy",
                str(output_path),
            ],
            check=True,
        )
    finally:
        if concat_list.exists():
            try:
                concat_list.unlink()
            except FileNotFoundError:
                pass

    return output_path


def copy_files(files: list[Path], dest_dir: Path):
    dest_dir.mkdir(parents=True, exist_ok=True)
    for p in files:
        shutil.copy2(p, dest_dir / p.name)


def unique_paths(paths: list[Path]) -> list[Path]:
    seen = set()
    unique = []
    for p in sorted(paths, key=lambda x: x.name.lower()):
        key = p.resolve()
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique


def select_video_output_path(work_dir: Path, video_path: Path) -> Path:
    return work_dir / f"source_video{video_path.suffix.lower().strip()}"


def select_audio_output_path(work_dir: Path, audio_path: Path) -> Path:
    return work_dir / f"source_audio{audio_path.suffix.lower().strip()}"


def process_project(project_dir: Path):
    ensure_project_dirs(project_dir)

    if state_exists(project_dir, "input_ready"):
        log("Input already prepared; skipping.")
        return

    source_type = detect_source_type(project_dir)
    log(f"Project: {project_dir.name}")
    log(f"Source type: {source_type}")

    source_dir = project_dir / "source"
    work_input_dir = project_dir / "work" / "input"
    work_presentation_dir = project_dir / "work" / "presentation"
    work_tmp_dir = project_dir / "work" / "tmp"

    clear_dir_contents(work_input_dir)
    clear_dir_contents(work_presentation_dir)
    clear_dir_contents(work_tmp_dir)

    archives, videos, audios, presentations = scan_source_dir(project_dir)

    if not (archives or videos or audios or presentations):
        raise RuntimeError(f"No supported content found in {source_dir}")

    archive_expected = False

    # Case 1: Archive input
    if archives:
        source_item = archives[0]
        log(f"Archive source detected: {source_item.name}")
        log("Extracting archive...")
        extract_archive(source_item, work_input_dir)

        extracted_files = sorted([p for p in work_input_dir.rglob("*") if p.is_file()])
        extracted_videos = []
        extracted_audios = []
        extracted_presentations = []

        for p in extracted_files:
            if is_video_file(p):
                extracted_videos.append(p)
            elif is_audio_file(p):
                extracted_audios.append(p)
            elif is_presentation_file(p):
                extracted_presentations.append(p)
            else:
                log(f"Skipping unsupported file: {p.name}")

        videos = unique_paths(videos + extracted_videos)
        audios = unique_paths(audios + extracted_audios)
        presentations = unique_paths(presentations + extracted_presentations)

        if videos or audios:
            archive_expected = True

    # Case 2: Direct video input
    elif videos:
        source_item = videos[0]
        log(f"Direct video source detected: {source_item.name}")
        archive_expected = True
        videos = [source_item]

    # Case 3: Direct audio input
    elif audios:
        source_item = audios[0]
        log(f"Direct audio source detected: {source_item.name}")
        archive_expected = False
        audios = [source_item]

    # Case 4: Presentation-only input
    elif presentations:
        log(f"Presentation-only input detected ({len(presentations)} file(s)).")
        archive_expected = False

    else:
        raise RuntimeError(f"No supported content found in {source_dir}")

    if presentations:
        log(f"Preparing {len(presentations)} presentation file(s)...")
        copy_files(presentations, work_presentation_dir)
        touch_state(project_dir, "presentation_found")

    if videos:
        videos = sorted(videos, key=lambda p: p.name.lower())
        if len(videos) == 1:
            selected_video_output = select_video_output_path(project_dir / "work", videos[0])
            log(f"Copying single video file to: {selected_video_output.name}")
            shutil.copy2(videos[0], selected_video_output)
        else:
            selected_video_output = select_video_output_path(project_dir / "work", videos[0])
            log(f"Preparing {len(videos)} video file(s)...")
            combined_video = combine_videos(videos, selected_video_output)
            log(f"Combined video ready: {combined_video.name}")
        touch_state(project_dir, "video_found")

    if audios:
        audios = sorted(audios, key=lambda p: p.name.lower())
        if len(audios) == 1:
            selected_audio_output = select_audio_output_path(project_dir / "work", audios[0])
            log(f"Copying single audio file to: {selected_audio_output.name}")
            shutil.copy2(audios[0], selected_audio_output)
        else:
            raise RuntimeError("Multiple audio files found directly in source/. Please upload only one audio file or one archive.")
        touch_state(project_dir, "audio_found")

    if archive_expected:
        touch_state(project_dir, "archive_expected")

    touch_state(project_dir, "input_ready")
    log("State written: input_ready")


def main():
    if len(sys.argv) != 2:
        print("Usage: prepare_input.py <project_dir>")
        sys.exit(1)

    project_dir = Path(sys.argv[1]).resolve()
    if not project_dir.exists():
        raise FileNotFoundError(project_dir)

    process_project(project_dir)


if __name__ == "__main__":
    main()
