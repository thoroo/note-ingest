"""Exercise the presentation stages with a generated PNG and local OCR."""

import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw, ImageFont


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
TEXT = "NOTE INGEST"


def main() -> None:
    with TemporaryDirectory() as tmp:
        project = Path(tmp) / "projects" / "lecture" / "smoke"
        source = project / "source"
        source.mkdir(parents=True)
        with Image.new("RGB", (640, 160), "white") as image:
            font = ImageFont.load_default(size=64)
            ImageDraw.Draw(image).text((40, 35), TEXT, font=font, fill="black")
            image.save(source / "slide.png")

        for script in ("prepare_input.py", "extract_presentation.py"):
            subprocess.run([sys.executable, "-B", str(SCRIPTS / script), str(project)], check=True)

        for marker in ("input_ready", "presentation_done"):
            if not (project / "state" / marker).is_file():
                raise RuntimeError(f"Missing state marker: {marker}")
        output = project / "work" / "presentation" / "text" / "slide.txt"
        if TEXT not in output.read_text(encoding="utf-8"):
            raise RuntimeError(f"OCR output is missing expected text: {TEXT}")


if __name__ == "__main__":
    main()
