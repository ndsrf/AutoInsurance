"""OCR local de páginas escaneadas con Tesseract. El documento no sale de la máquina."""

import csv
import io
import os
import subprocess
from dataclasses import dataclass

from PIL import Image

SECONDS = 30


class OcrError(RuntimeError):
    pass


@dataclass(frozen=True)
class Word:
    text: str
    box: tuple[int, int, int, int]  # izquierda, arriba, derecha, abajo, en píxeles de la imagen


def read_lines(img: Image.Image) -> list[list[Word]]:
    """Palabras con su posición, agrupadas por renglón."""
    data = io.BytesIO()
    img.save(data, "PNG")
    try:
        done = subprocess.run(
            ["tesseract", "stdin", "stdout", "-l", "spa", "--psm", "4", "tsv"],
            input=data.getvalue(),
            capture_output=True,
            timeout=SECONDS,
            check=True,
            env={**os.environ, "OMP_THREAD_LIMIT": "1"},
        )
    except (OSError, subprocess.SubprocessError) as e:
        raise OcrError(f"El OCR ha fallado: {type(e).__name__}") from e
    lines: dict[tuple[str, ...], list[Word]] = {}
    for row in csv.DictReader(io.StringIO(done.stdout.decode()), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row["level"] != "5" or not (text := (row["text"] or "").strip()):
            continue
        x, y, w, h = (int(row[k]) for k in ("left", "top", "width", "height"))
        key = (row["block_num"], row["par_num"], row["line_num"])
        lines.setdefault(key, []).append(Word(text, (x, y, x + w, y + h)))
    return list(lines.values())


def text_of(lines: list[list[Word]]) -> str:
    return "\n".join(" ".join(w.text for w in line) for line in lines)
