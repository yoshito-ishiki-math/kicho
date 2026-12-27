#!/usr/bin/env python3
"""Literal proofreading corrections with explicit, backed-up author approval."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import stat
import sys
import uuid

sys.dont_write_bytecode = True
from paraids import TOKEN, group, visible_source
from review_ids import (ID_SUFFIX, SHORT_NUMBER, atomic_write, install_style, issue_ids,
                        manuscript_root, manuscript_tree, pasted_id, safe_root)

ID = re.compile("r" + ID_SUFFIX)
RESERVED_ID = re.compile(r"\br" + ID_SUFFIX + r"\b", re.ASCII)
COMMANDS = {"kichoadd": "add", "kichodelete": "delete", "kichoreplace": "replace"}
SUFFIXES = {".tex", ".sty", ".cls", ".ltx"}


@dataclass
class Correction:
    id: str
    kind: str
    start: int
    end: int
    line: int
    old: str
    new: str


def corrections(text: str) -> list[Correction]:
    """Read literal commands using masked offsets, retaining original arguments."""
    clean = visible_source(text)
    found = []
    for token in TOKEN.finditer(clean):
        if token[1] not in COMMANDS:
            continue
        if found and token.start() < found[-1].end:
            raise ValueError("nested proofreading corrections are unsupported")
        kind = COMMANDS[token[1]]
        position = token.end()
        arguments = []
        for _ in range(3 if kind == "replace" else 2):
            start, position = group(clean, position)
            arguments.append((start, position))
        first, end = arguments[0]
        identifier = clean[first + 1:end - 1]
        if not ID.fullmatch(identifier):
            raise ValueError(f"invalid proofreading ID {identifier!r}")
        contents = [text[start + 1:end - 1] for start, end in arguments[1:]]
        old = contents[0] if kind in {"delete", "replace"} else ""
        new = contents[-1] if kind in {"add", "replace"} else ""
        found.append(Correction(identifier, kind, token.start(), position,
                                text.count("\n", 0, token.start()) + 1, old, new))
    return found


def sources(root: Path, *, staged: bool = False, build_dir: str | None = None):
    # Staging already contains only selected dependencies: even a source under
    # build/ or a manifest-identified directory must be validated there.
    for base, files in manuscript_tree(root, build_dir, staged=staged):
        for name in files:
            path = base / name
            if path.suffix not in SUFFIXES or name == "kichoproof.sty":
                continue
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"refusing symbolic-link or nonregular source: {path}")
            yield path


def scan_files(files):
    """Validate one set of logical sources, retaining their display names."""
    result = []
    seen = {}
    for path, name in files.items():
        raw = path.read_bytes()
        # Ordinary non-UTF-8 styles without proofreading commands need no parser.
        if not any(name.encode() in raw for name in COMMANDS):
            continue
        try:
            text = raw.decode("utf-8")
            entries = corrections(text)
            for entry in entries:
                if entry.id in seen:
                    raise ValueError(f"duplicate proofreading ID {entry.id}; first seen in {seen[entry.id]}")
                seen[entry.id] = name
        except (UnicodeError, ValueError) as error:
            raise ValueError(f"{name}: {error}") from error
        result.append((path, raw, text, entries))
    return result


def scan(root: Path, *, build_dir: str | None = None):
    return scan_files({path: path.relative_to(root) for path in sources(root, build_dir=build_dir)})


def ensure_approved(root: Path, original_main: Path | None = None) -> None:
    """Check the original main and selected inputs, then the generated main separately."""
    files = {path: path.relative_to(root) for path in sources(root, staged=True)}
    groups = [files]
    if original_main is not None:
        # An expanded section also remains in staging for inline/dynamic inputs.
        # Count each source once, without conflating an actual reused ID with its copy.
        flattened = root / "main.tex"
        groups.append({flattened: files.pop(flattened)})
        files[original_main] = original_main
    for group in groups:
        for path, _, _, entries in scan_files(group):
            if entries:
                entry = entries[0]
                raise ValueError(f"pending proofreading correction {entry.id} in {group[path]}:{entry.line}; "
                                 "record author approval with kicho proofread approve, then rebuild")


def historical_ids(root: Path):
    history = root / "archives/proofread"
    if history.parent.is_symlink() or history.is_symlink():
        raise ValueError(f"refusing symbolic-link history: {history}")
    for manifest in history.glob("*/manifest.json"):
        if manifest.parent.is_symlink() or manifest.is_symlink() or not manifest.is_file():
            raise ValueError(f"refusing nonregular approval history: {manifest}")
        try:
            records = json.loads(manifest.read_bytes())["corrections"]
            if not isinstance(records, list):
                raise ValueError("expected a list of corrections")
            for record in records:
                identifier = record["id"]
                if not isinstance(identifier, str) or not ID.fullmatch(identifier):
                    raise ValueError("invalid correction ID")
                yield identifier
        except (ValueError, KeyError, TypeError) as error:
            raise ValueError(f"invalid approval history: {manifest}") from error


def new(root: Path, kind: str, old: str | None, new_text: str | None,
        build_dir: str | None = None) -> None:
    if (kind in {"delete", "replace"}) != (old is not None):
        raise ValueError("--old is required only for delete and replace")
    if (kind in {"add", "replace"}) != (new_text is not None):
        raise ValueError("--new is required only for add and replace")
    contents = "".join("{" + arg + "}" for arg in (old, new_text) if arg is not None)

    def snippet(identifier: str) -> str:
        return "\\kicho" + kind + "{" + identifier + "}" + contents

    preview = snippet("r0001")
    parsed = corrections(preview)
    if len(parsed) != 1 or parsed[0].end != len(preview):
        raise ValueError("correction text must have balanced literal LaTeX arguments")
    reserved = set()
    for path in sources(root, build_dir=build_dir):
        text = path.read_text(encoding="utf-8")
        reserved.update(RESERVED_ID.findall(visible_source(text, include_comments=True)))
    reserved.update(historical_ids(root))
    print(snippet(next(issue_ids(root, "r", reserved, build_dir=build_dir))))


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def select_pending(root: Path, scanned, identifiers: list[str] | None) -> set[str]:
    available = {entry.id for _, _, _, entries in scanned for entry in entries}
    if identifiers is None:
        return available
    known = available.copy()
    if any(re.fullmatch(SHORT_NUMBER, value) for value in identifiers):
        known.update(historical_ids(root))
        for _, _, text, _ in scanned:
            known.update(RESERVED_ID.findall(visible_source(text, include_comments=True)))
    identifiers = [pasted_id("r", value, known) for value in identifiers]
    if len(set(identifiers)) != len(identifiers):
        raise ValueError("duplicate requested approval ID")
    selected = set(identifiers)
    unknown = selected - available
    if unknown:
        raise ValueError("unknown proofreading ID: " + ", ".join(sorted(unknown)))
    return selected


def show(root: Path, identifiers: list[str], build_dir: str | None) -> None:
    scanned = scan(root, build_dir=build_dir)
    selected = select_pending(root, scanned, identifiers)
    by_id = {e.id: (path, e) for path, _, _, entries in scanned for e in entries}
    for request in identifiers:
        path, entry = by_id[pasted_id("r", request, selected)]
        print(f"{path.relative_to(root)}:{entry.line}: {entry.id} {entry.kind} pending")
        print(f"Old:\n{entry.old}\nNew:\n{entry.new}")


def approve(root: Path, identifiers: list[str], all_ids: bool, author: str,
            build_dir: str | None = None, dry_run: bool = False) -> None:
    if not author.strip():
        raise ValueError("--author must be nonempty")
    if bool(identifiers) == all_ids:
        raise ValueError("approve requires either IDs or --all")
    scanned = scan(root, build_dir=build_dir)
    selected = select_pending(root, scanned, None if all_ids else identifiers)
    if not selected:
        raise ValueError("no pending proofreading corrections to approve")
    changes, records = [], []
    for path, before, text, entries in scanned:
        approved = [entry for entry in entries if entry.id in selected]
        if not approved:
            continue
        after = text
        for entry in reversed(approved):
            # Keep the argument's TeX scope and lexical boundaries. Even an
            # empty deletion group prevents \\LaTeX + book becoming \\LaTeXbook.
            accepted = "{" + entry.new + "}"
            after = after[:entry.start] + accepted + after[entry.end:]
        changes.append((path, before, after.encode("utf-8"), stat.S_IMODE(path.stat().st_mode)))
        for entry in approved:
            records.append({"id": entry.id, "kind": entry.kind, "path": path.relative_to(root).as_posix(),
                            "line": entry.line, "old": entry.old, "new": entry.new})
    if dry_run:
        for record in records:
            print(f"Would approve {record['id']} in {record['path']}:{record['line']}")
        return
    saved = commit_changes(root, changes, records, author)
    print(f"Approved {len(selected)} correction(s) by {author}.")
    print(f"History: {saved.relative_to(root)}")
    print("Run kicho build to refresh the PDF.")


def commit_changes(root, changes, records, author=None):
    """Back up and replace a preflighted set. Only approve supplies an author."""
    history = root / "archives" / ("proofread" if author is not None else "edits")
    for directory in (root / "archives", history):
        if directory.is_symlink():
            raise ValueError(f"refusing symbolic-link history: {directory}")
        directory.mkdir(exist_ok=True)
    lock = root / "archives/proofread/.approve-lock"
    if lock.parent.is_symlink():
        raise ValueError("refusing symbolic-link approval history")
    lock.parent.mkdir(exist_ok=True)
    try:
        lock.mkdir()
    except FileExistsError as error:
        raise ValueError("another approval is in progress; inspect archives/proofread/.approve-lock") from error
    saved = None
    applied = []
    manifest = None
    try:
        now = datetime.now(timezone.utc)
        saved = history / (now.strftime("%Y%m%dT%H%M%SZ-") + uuid.uuid4().hex[:12])
        saved.mkdir()
        manifest = {"schema_version": 1, "created_at": now.isoformat(), "status": "prepared", "files": []}
        if author is not None:
            manifest.update(author=author, corrections=records)
        else:
            manifest.update(operations=records)
        for path, before, after, _ in changes:
            relative = path.relative_to(root)
            backup = saved / "before" / relative
            backup.parent.mkdir(parents=True, exist_ok=True)
            with backup.open("xb") as output:
                output.write(before)
            manifest["files"].append({"path": relative.as_posix(), "before_sha256": sha256(before),
                                      "after_sha256": sha256(after)})
        manifest_path = saved / "manifest.json"
        atomic_write(manifest_path, (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode(), 0o644)
        # All originals are preserved before changing any manuscript file.
        for path, before, after, mode in changes:
            if path.is_symlink() or path.resolve() != path or path.read_bytes() != before:
                raise ValueError(f"source changed during approval or editing: {path}")
            atomic_write(path, after, mode, expected=before)
            applied.append((path, before, after, mode))
        manifest["status"] = "approved" if author is not None else "applied"
        atomic_write(manifest_path, (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode(), 0o644)
    except (OSError, ValueError):
        for path, before, after, mode in reversed(applied):
            if not path.is_symlink() and path.resolve() == path and path.read_bytes() == after:
                atomic_write(path, before, mode, expected=after)
        if manifest is not None and saved is not None:
            manifest["status"] = "rolled-back"
            atomic_write(saved / "manifest.json",
                         (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode(), 0o644)
        raise
    finally:
        lock.rmdir()
    return saved


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("install", "new", "list", "show", "check", "approve", "prepare-release"):
        command = sub.add_parser(action)
        command.add_argument("--root", type=Path)
        command.add_argument("--build-dir", help=argparse.SUPPRESS)
        if action == "install":
            command.add_argument("--upgrade", action="store_true",
                                 help="update an unmodified older package")
        elif action == "new":
            command.add_argument("--kind", choices=["add", "delete", "replace"], required=True)
            command.add_argument("--old")
            command.add_argument("--new")
        elif action == "show":
            command.add_argument("identifiers", nargs="+")
        elif action == "approve":
            command.add_argument("identifiers", nargs="*")
            command.add_argument("--all", action="store_true")
            command.add_argument("--author", required=True)
            command.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        root = safe_root(args.root) if args.root is not None else manuscript_root(Path.cwd())
        if args.action == "install":
            install_style(root, "r", args.upgrade)
        elif args.action == "new":
            new(root, args.kind, args.old, args.new, args.build_dir)
        elif args.action == "show":
            show(root, args.identifiers, args.build_dir)
        elif args.action == "approve":
            approve(root, args.identifiers, args.all, args.author, args.build_dir, args.dry_run)
        elif args.action == "prepare-release":
            ensure_approved(root)
        else:
            entries = [(path, entry) for path, _, _, found in scan(root, build_dir=args.build_dir) for entry in found]
            for path, entry in entries:
                print(f"{path.relative_to(root)}:{entry.line}: {entry.id} {entry.kind} pending")
            if args.action == "check":
                print(f"Proofreading checks passed; {len(entries)} pending correction(s).")
        return 0
    except (OSError, ValueError, UnicodeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
