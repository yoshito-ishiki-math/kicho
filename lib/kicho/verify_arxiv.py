"""Compile a finished Kicho arXiv ZIP in a fresh working directory."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile


def verify(archive: Path, directory: Path, engine: str) -> None:
    mode = {"lualatex": "-lualatex", "pdflatex": "-pdf", "xelatex": "-xelatex"}[engine]
    directory.mkdir()
    with zipfile.ZipFile(archive) as package:
        package.extractall(directory)
    env = os.environ.copy()
    # Project search paths and a personal texmf tree can hide a missing input.
    for key in ("TEXINPUTS", "BIBINPUTS", "BSTINPUTS", "LUAINPUTS", "TEXMFOUTPUT"):
        env.pop(key, None)
    env["TEXMFHOME"] = str(directory.parent / "empty-texmf")
    command = ["latexmk", "-norc", mode, "-g", "-bibtex-", "-Werror", "-recorder",
               "-no-shell-escape", "-halt-on-error", "-interaction=nonstopmode",
               "-file-line-error", "main.tex"]
    with tempfile.TemporaryFile() as log:
        result = subprocess.run(command, cwd=directory, env=env, stdout=log, stderr=subprocess.STDOUT)
        if result.returncode:
            log.seek(0)
            shutil.copyfileobj(log, sys.stderr.buffer)
            raise ValueError(f"arxiv-source.zip failed verification with {engine}")
    pdf = directory / "main.pdf"
    if not pdf.is_file() or not pdf.stat().st_size:
        raise ValueError("verification did not produce main.pdf from arxiv-source.zip")

    # Even an absolute \input hidden inside a macro can still compile by reading
    # the original manuscript. The recorder identifies the actual files used.
    manuscript = Path.cwd().resolve()
    cache = env.get("TEXMFVAR")
    cache_root = (directory / cache).resolve() if cache and engine == "lualatex" else None
    recorder = directory / "main.fls"
    for line in set(recorder.read_bytes().splitlines()):
        if line.startswith(b"INPUT "):
            path = (directory / os.fsdecode(line[6:])).resolve()
            if path.is_relative_to(directory):
                continue
            if cache_root:
                if path.is_relative_to(cache_root / "luatex-cache"):
                    continue
                # LuaTeX-ja stores font metadata and character tables alongside
                # luatex-cache. Do not exempt arbitrary files in that directory.
                if (path.parent == cache_root / "luatexja"
                        and path.name.startswith(("extra_", "ltj-"))
                        and path.name.endswith((".luc", ".lua.gz"))):
                    continue
            if path.is_relative_to(manuscript) or path.is_relative_to(directory.parent):
                raise ValueError(f"arxiv-source.zip used a file outside its extracted sources: {path}")
    print(f"Verified arxiv-source.zip with {engine}.")


if __name__ == "__main__":
    try:
        verify(Path(sys.argv[1]), Path(sys.argv[2]).resolve(), sys.argv[3])
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        sys.exit(f"Error: {error}")
