#!/usr/bin/env python3
import shutil
import subprocess
import sys
from pathlib import Path

from common import detect_source_type, ensure_project_dirs, log, state_exists, touch_state

import pdfplumber
import pytesseract
from PIL import Image

SUPPORTED_PRESENTATION_EXTS = {".pptx", ".ppt", ".odp", ".pdf"}
SUPPORTED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"}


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


def is_presentation_file(path: Path) -> bool:
    suffix = path.suffix.lower()
    return suffix in SUPPORTED_PRESENTATION_EXTS or suffix in SUPPORTED_IMAGE_EXTS


def convert_to_pdf(input_path: Path, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "libreoffice",
            "--headless",
            "--convert-to",
            "pdf",
            "--outdir",
            str(out_dir),
            str(input_path),
        ],
        check=True,
    )
    expected_pdf = out_dir / f"{input_path.stem}.pdf"
    if expected_pdf.exists():
        return expected_pdf
    pdfs = sorted(out_dir.glob("*.pdf"))
    if len(pdfs) == 1:
        return pdfs[0]
    raise FileNotFoundError(
        f"LibreOffice conversion did not produce expected PDF. Found: {[p.name for p in pdfs]}"
    )


def extract_text_from_pdf(file_path: Path) -> str:
    texts = []
    with pdfplumber.open(str(file_path)) as pdf:
        for page in pdf.pages:
            txt = page.extract_text() or ""
            if txt.strip():
                texts.append(txt.strip())
    return "\n\n".join(texts)


def ocr_pdf(file_path: Path) -> str:
    texts = []
    with pdfplumber.open(str(file_path)) as pdf:
        for page in pdf.pages:
            try:
                im = page.to_image(resolution=200).original
                if im:
                    texts.append(pytesseract.image_to_string(im))
            except Exception as e:
                log(f"  OCR page failed: {e}")
                continue
    return "\n\n".join(texts)


def ocr_image(file_path: Path) -> str:
    img = Image.open(file_path)
    return pytesseract.image_to_string(img)


def process_presentation(file_path: Path, project_dir: Path) -> str:
    log(f"Processing presentation: {file_path.name}")
    tmp_pres_dir = project_dir / "work" / "tmp" / "_presentations"
    tmp_pres_dir.mkdir(parents=True, exist_ok=True)

    extracted_text = ""
    ocr_text = ""
    suffix = file_path.suffix.lower()

    try:
        if suffix in {".pptx", ".ppt", ".odp"}:
            pdf_path = convert_to_pdf(file_path, tmp_pres_dir)
            try:
                extracted_text = extract_text_from_pdf(pdf_path)
            except Exception as e:
                log(f"  PDF text extraction failed: {e}")
            if len(extracted_text.strip()) < 50:
                try:
                    ocr_text = ocr_pdf(pdf_path)
                except Exception as e:
                    log(f"  PDF OCR failed: {e}")

        elif suffix == ".pdf":
            try:
                extracted_text = extract_text_from_pdf(file_path)
            except Exception as e:
                log(f"  PDF text extraction failed: {e}")
            if len(extracted_text.strip()) < 50:
                try:
                    ocr_text = ocr_pdf(file_path)
                except Exception as e:
                    log(f"  PDF OCR failed: {e}")

        elif suffix in SUPPORTED_IMAGE_EXTS:
            try:
                ocr_text = ocr_image(file_path)
            except Exception as e:
                log(f"  Image OCR failed: {e}")

        else:
            log(f"  Unsupported presentation type: {file_path.name}")
            return ""

    except Exception as e:
        log(f"  Presentation processing failed: {e}")
        return ""

    return extracted_text.strip() if extracted_text.strip() else ocr_text.strip()


def collect_presentations(project_dir: Path) -> list[Path]:
    candidates = []
    for folder in [
        project_dir / "work" / "presentation",
        project_dir / "work" / "input",
    ]:
        if not folder.exists():
            continue
        for p in sorted(folder.rglob("*")):
            if p.is_file() and is_presentation_file(p):
                candidates.append(p)

    seen = set()
    unique = []
    for p in candidates:
        key = p.resolve()
        if key in seen:
            continue
        seen.add(key)
        unique.append(p)

    return sorted(unique, key=lambda p: p.name.lower())


def process_project(project_dir: Path):
    ensure_project_dirs(project_dir)

    if state_exists(project_dir, "presentation_done"):
        log("Presentation extraction already done; skipping.")
        return

    source_type = detect_source_type(project_dir)
    presentations = collect_presentations(project_dir)

    if not presentations:
        log("No presentation files found; marking presentation_done.")
        touch_state(project_dir, "presentation_done")
        return

    extracted_dir = project_dir / "work" / "presentation" / "text"
    extracted_dir.mkdir(parents=True, exist_ok=True)

    log(f"Project: {project_dir.name}")
    log(f"Source type: {source_type}")
    log(f"Found {len(presentations)} presentation file(s).")

    for p in presentations:
        text = process_presentation(p, project_dir)
        if text.strip():
            out_path = extracted_dir / f"{p.stem}.txt"
            out_path.write_text(text.strip() + "\n", encoding="utf-8")
            log(f"  Wrote extracted text for: {p.name}")
        else:
            log(f"  No text extracted for: {p.name}")

    touch_state(project_dir, "presentation_done")
    log("State written: presentation_done")


def main():
    if len(sys.argv) != 2:
        print("Usage: extract_presentation.py <project_dir>")
        sys.exit(1)

    project_dir = Path(sys.argv[1]).resolve()
    if not project_dir.exists():
        raise FileNotFoundError(project_dir)

    process_project(project_dir)


if __name__ == "__main__":
    main()
