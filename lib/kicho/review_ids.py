"""Issue copyable manuscript IDs and keep older project-local styles usable."""
from __future__ import annotations

import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import tempfile


SHORT_NUMBER = r"[0-9]{4,}"
LEGACY_NUMBER = r"[0-9a-f]{12}"
ID_SUFFIX = rf"(?:{SHORT_NUMBER}|-{LEGACY_NUMBER})"
RESERVATIONS = ".kicho-review-ids"
SKIP = {".git", ".kicho", "build", "dist", "output", "archives", "submission", "submissions",
        ".venv", ".uv-cache", "__pycache__"}
STYLE_MARKER = b"% Kicho: compact review IDs"
# Only these byte-identical earlier distributions qualify for install --upgrade.
STYLES = {
    "p": ("paraids", "paragraphids.sty", "71b5b827e1a533407ad426536c09d34afee6e3925a50462d4fbedcbb968936cc"),
    "r": ("proofread", "kichoproof.sty", "dd4317ef1f687e212e2f94b66b65c90fa325a580fbc210948e6432e4085fe343"),
}


def safe_root(root: Path) -> Path:
    root = root.absolute()
    # macOS exposes /tmp and /var through system-owned aliases.
    for part in (root, *root.parents):
        if part.is_symlink() and part not in {Path("/tmp"), Path("/var")}:
            raise ValueError(f"refusing symbolic-link root: {part}")
    if not root.is_dir():
        raise ValueError("root must be an existing manuscript directory")
    return root.resolve()


def manuscript_root(start: Path) -> Path:
    """Locate an implicit manuscript or the manuscript containing a section file."""
    if start.is_symlink():
        raise ValueError(f"refusing symbolic-link root: {start}")
    directory = safe_root(start if start.is_dir() else start.parent)
    main_root = style_root = ledger_root = None
    for parent in (directory, *directory.parents):
        if parent == Path.home() or parent == parent.parent:
            break
        if any((parent / name).is_file() for name in ("kicho.conf", ".latexmkrc")):
            return parent
        if main_root is None and (parent / "main.tex").is_file():
            main_root = parent
        if style_root is None and any((parent / name).is_file() for _, name, _ in STYLES.values()):
            style_root = parent
        if ledger_root is None and (parent / RESERVATIONS).is_file():
            ledger_root = parent
        if (parent / ".git").exists():
            break
    return main_root or style_root or ledger_root or (directory if start.is_dir() else start)


def is_kicho_export(directory: Path) -> bool:
    manifest = directory / "manifest.json"
    if manifest.is_symlink():
        return False
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return (isinstance(data, dict) and isinstance(data.get("kicho_version"), str)
            and isinstance(data.get("project"), str))


def manuscript_tree(root: Path, build_dir: str | None = None, *, staged: bool = False):
    """Walk working sources, or every directory of an already selected export."""
    excluded = None
    if not staged:
        config = root / "kicho.conf"
        if build_dir is None and config.is_file() and not config.is_symlink():
            for line in config.read_text(encoding="utf-8").splitlines():
                key, sep, value = line.partition("=")
                if sep and key.strip() == "build_dir":
                    build_dir = value.strip()
        if build_dir is not None:
            path = Path(build_dir)
            if not build_dir.strip() or path.is_absolute() or ".." in path.parts or path == Path("."):
                raise ValueError("build directory must be a nonempty relative path without '..'")
            excluded = root / path
    for directory, names, files in os.walk(root, followlinks=False):
        base = Path(directory)
        names[:] = sorted(name for name in names if not (base / name).is_symlink()
                          and (staged or (name not in SKIP and base / name != excluded
                                          and not is_kicho_export(base / name))))
        yield base, sorted(files)


def pasted_id(prefix: str, value: str, known: set[str]) -> str:
    """Resolve complete IDs or the digits a PDF viewer selects as one word."""
    if re.fullmatch(SHORT_NUMBER, value) and prefix + value in known:
        # PDFKit can also select a run of digits inside an old hexadecimal ID.
        # Require the prefix if the same clipboard text could identify either.
        matches = [tag for tag in known if tag.startswith(prefix + "-")
                   and value in re.findall(r"[0-9]+", tag[2:])]
        if matches:
            choices = ", ".join([prefix + value, *sorted(matches)])
            raise ValueError(f"copied digits {value} are ambiguous. Use a complete ID ({choices}).")
        return prefix + value
    return prefix + "-" + value if re.fullmatch(LEGACY_NUMBER, value) else value


def atomic_write(path: Path, data: bytes, mode: int, *, expected: bytes | None = None) -> None:
    descriptor, temporary = tempfile.mkstemp(prefix=".kicho-review-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as output:
            output.write(data)
            output.flush()
            os.fchmod(output.fileno(), mode)
            os.fsync(output.fileno())
        if path.is_symlink():
            raise ValueError(f"file became a symbolic link: {path}")
        if expected is not None and path.read_bytes() != expected:
            raise ValueError(f"file changed before replacement: {path}")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def install_style(root: Path, prefix: str, upgrade: bool) -> None:
    root = safe_root(root)
    command, name, previous_hash = STYLES[prefix]
    data = (Path(__file__).resolve().parent / "latex" / name).read_bytes()
    target = root / name
    if target.is_symlink():
        raise ValueError(f"refusing a symbolic-link package destination: {target}")
    if target.exists():
        if not target.is_file():
            raise ValueError(f"package destination is not a regular file: {target}")
        existing = target.read_bytes()
        if existing == data:
            print(f"Already current: {target}")
            return
        if hashlib.sha256(existing).hexdigest() != previous_hash:
            raise ValueError(f"{name} differs from the bundled versions. Preserve local changes before updating.")
        if not upgrade:
            raise ValueError(f"found an older bundled {name}. Update it with kicho {command} install --upgrade.")
        atomic_write(target, data, stat.S_IMODE(target.stat().st_mode), expected=existing)
        print(f"Updated: {target}")
        return
    with target.open("xb") as output:
        output.write(data)
    print(f"Installed: {target}")


def ledger_high_water(ledger, path: Path, prefix: str) -> int:
    info = os.fstat(ledger.fileno())
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError(f"expected a regular reservation file with one link: {path}")
    last = 0
    for line in ledger:
        if not re.fullmatch(rf"[pr]{SHORT_NUMBER}\n", line):
            raise ValueError(f"invalid reservation in {path}: {line!r}")
        if line.startswith(prefix):
            last = max(last, int(line[1:]))
    return last


def reserve_numbers(root: Path, prefix: str, used: set[str], count: int, build_dir: str | None) -> range:
    """Append a batch's high-water mark while holding a lock on the same inode."""
    compact = re.compile(prefix + SHORT_NUMBER)
    last = max((int(value[1:]) for value in used if compact.fullmatch(value)), default=0)
    directory = root.parent if root.is_file() else root
    # Pre-0.3 commands could reserve unpasted numbers in section directories.
    if root.is_dir():
        for base, files in manuscript_tree(root, build_dir):
            if base != root and RESERVATIONS in files:
                old = base / RESERVATIONS
                fd = os.open(old, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                with os.fdopen(fd, encoding="ascii") as ledger:
                    last = max(last, ledger_high_water(ledger, old, prefix))
    path = directory / RESERVATIONS
    flags = os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags, 0o666), "a+", encoding="ascii") as ledger:
        fcntl.flock(ledger, fcntl.LOCK_EX)
        ledger.seek(0)
        last = max(last, ledger_high_water(ledger, path, prefix))
        ledger.write(f"{prefix}{last + count:04d}\n")
        ledger.flush()
        os.fsync(ledger.fileno())
    return range(last + 1, last + count + 1)


def issue_ids(root: Path, prefix: str, used: set[str], count: int = 1, build_dir: str | None = None):
    directory = root.parent if root.is_file() else root
    command, name, _ = STYLES[prefix]
    package = directory / name
    if package.is_symlink() or (package.exists() and not package.is_file()):
        raise ValueError(f"refusing symbolic-link or nonregular package: {package}")
    if package.is_file() and STYLE_MARKER not in package.read_bytes().splitlines():
        print(f"Using legacy IDs for {name}. Update a bundled copy with kicho {command} install --upgrade.",
              file=sys.stderr)
    else:
        try:
            numbers = reserve_numbers(root, prefix, used, count, build_dir)
        except OSError as error:
            if error.errno not in {errno.EACCES, errno.EPERM, errno.EROFS}:
                raise
            print(f"Using legacy IDs because reservations are read-only in {directory}.", file=sys.stderr)
        else:
            for number in numbers:
                yield f"{prefix}{number:04d}"
            return
    for _ in range(count):
        while (value := prefix + "-" + secrets.token_hex(6)) in used:
            pass
        used.add(value)
        yield value
