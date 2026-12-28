#!/usr/bin/env python3
import json
import os
import subprocess
import sys
from pathlib import Path

from common import detect_source_type, ensure_project_dirs, log, state_exists, touch_state
from faster_whisper import WhisperModel

SUPPORTED_VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".webm", ".avi", ".m4v"}
SUPPORTED_AUDIO_EXTS = {".mp3", ".m4a", ".wav", ".flac", ".aac", ".ogg", ".opus"}

WHISPER_MODEL_NAME = os.getenv("WHISPER_MODEL_NAME") or "large-v3"
WHISPER_DEVICE = os.getenv("WHISPER_DEVICE") or "cuda"
DEFAULT_COMPUTE_TYPE = "int8" if WHISPER_DEVICE == "cpu" else "int8_float16"
WHISPER_COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE") or DEFAULT_COMPUTE_TYPE

whisper_model = WhisperModel(
    WHISPER_MODEL_NAME,
    device=WHISPER_DEVICE,
    compute_type=WHISPER_COMPUTE_TYPE,
)


def extract_audio(input_path: Path, audio_path: Path, kind: str):
    audio_path.parent.mkdir(parents=True, exist_ok=True)

    if kind == "video":
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(input_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(audio_path),
        ]
    elif kind == "audio":
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(input_path),
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(audio_path),
        ]
    else:
        raise RuntimeError(f"Unsupported media kind: {kind}")

    subprocess.run(cmd, check=True)


def transcribe_audio(audio_path: Path) -> dict:
    segments, info = whisper_model.transcribe(
        str(audio_path),
        beam_size=3,
        vad_filter=True,
    )

    results = []
    full_text = []

    for seg in segments:
        text = seg.text.strip()
        if not text:
            continue
        results.append(
            {
                "start": round(seg.start, 2),
                "end": round(seg.end, 2),
                "text": text,
            }
        )
        full_text.append(text)

    return {
        "language": info.language,
        "duration": info.duration,
        "model": WHISPER_MODEL_NAME,
        "segments": results,
        "text": "\n".join(full_text).strip(),
    }


def find_prepared_media(project_dir: Path) -> tuple[Path | None, str | None]:
    """
    Prefer the prepared canonical media in work/.
    Return (path, kind) where kind is "video" or "audio".
    """
    work_dir = project_dir / "work"
    if work_dir.exists():
        video_candidates = []
        audio_candidates = []

        for p in sorted(work_dir.iterdir()):
            if not p.is_file():
                continue
            suffix = p.suffix.lower()
            if p.name.startswith("source_video") and suffix in SUPPORTED_VIDEO_EXTS:
                video_candidates.append(p)
            elif p.name.startswith("source_audio") and suffix in SUPPORTED_AUDIO_EXTS:
                audio_candidates.append(p)

        if len(video_candidates) == 1:
            return video_candidates[0], "video"
        if len(video_candidates) > 1:
            return video_candidates[0], "video"

        if len(audio_candidates) == 1:
            return audio_candidates[0], "audio"
        if len(audio_candidates) > 1:
            return audio_candidates[0], "audio"

    source_dir = project_dir / "source"
    if source_dir.exists():
        candidates = sorted([p for p in source_dir.iterdir() if p.is_file()])
        videos = [p for p in candidates if p.suffix.lower() in SUPPORTED_VIDEO_EXTS]
        audios = [p for p in candidates if p.suffix.lower() in SUPPORTED_AUDIO_EXTS]

        if len(videos) == 1:
            return videos[0], "video"
        if len(audios) == 1:
            return audios[0], "audio"

    return None, None


def process_project(project_dir: Path):
    ensure_project_dirs(project_dir)

    if state_exists(project_dir, "transcription_done"):
        log("Transcription already done; skipping.")
        return

    source_type = detect_source_type(project_dir)
    media_path, media_kind = find_prepared_media(project_dir)

    if media_path is None or media_kind is None:
        log(f"No media found for {project_dir.name}; marking transcription as skipped.")
        touch_state(project_dir, "transcription_skipped")
        touch_state(project_dir, "transcription_done")
        return

    tmp_dir = project_dir / "work" / "tmp"
    transcripts_dir = project_dir / "transcripts"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    transcripts_dir.mkdir(parents=True, exist_ok=True)

    stem = media_path.stem
    audio_path = tmp_dir / f"{stem}.wav"
    txt_path = transcripts_dir / f"{stem}.txt"
    json_path = transcripts_dir / f"{stem}.json"

    log(f"Project: {project_dir.name}")
    log(f"Source type: {source_type}")
    log(f"Media: {media_path.name}")
    log(f"Media type: {media_kind}")

    try:
        log("Preparing audio...")
        extract_audio(media_path, audio_path, media_kind)

        log("Transcribing...")
        result = transcribe_audio(audio_path)

        txt_path.write_text(result["text"], encoding="utf-8")
        json_path.write_text(
            json.dumps(result, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        touch_state(project_dir, "transcription_done")
        log("State written: transcription_done")

    finally:
        if audio_path.exists():
            try:
                audio_path.unlink()
            except FileNotFoundError:
                pass


def main():
    if len(sys.argv) != 2:
        print("Usage: transcribe_source.py <project_dir>")
        sys.exit(1)

    project_dir = Path(sys.argv[1]).resolve()
    if not project_dir.exists():
        raise FileNotFoundError(project_dir)

    process_project(project_dir)


if __name__ == "__main__":
    main()
