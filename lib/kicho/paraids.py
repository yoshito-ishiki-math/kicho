#!/usr/bin/env python3
"""Manage Kicho's paragraph-ID package and prepare editorial marks for release."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
from review_ids import (ID_SUFFIX, RESERVATIONS, install_style, issue_ids, manuscript_root,
                        manuscript_tree, pasted_id, safe_root)

ID = re.compile("p" + ID_SUFFIX)
LITERAL = {"verbatim", "verbatim*", "Verbatim", "Verbatim*", "BVerbatim", "LVerbatim", "lstlisting", "minted", "comment"}
TOKEN = re.compile(r"\\([A-Za-z@]+|.)", re.S)
BEGIN = re.compile(r"\\begin(?:\s|%[^\n]*\n)*\{([^}]+)\}")
END = {env: re.compile(r"\\end(?:\s|%[^\n]*\n)*\{" + re.escape(env) + r"\}") for env in LITERAL}
VERB = re.compile(r"\\verb\*?(?![A-Za-z])")
MARKER_ARGUMENT = re.compile(r"\s*\{([^{}]*)\}")
SETTINGS = {"paragraphidfont", "paragraphidwidth", "paragraphnotefont", "paragraphnotewidth"}
MARKS = {"paraid", "paranote", "ParagraphIDsOn", "ParagraphIDsOff"}
PACKAGES = {"paragraphids", "showkeys", "kichoproof"}


def inactive_spans(text: str, *, note_bodies: bool = False):
    """Yield the offsets of real comments and literal examples."""
    i = 0
    while i < len(text):
        end = i
        if text[i] == "%":
            end = text.find("\n", i)
            if end < 0:
                end = len(text)
        elif text[i] == "\\":
            env = BEGIN.match(text, i)
            verb = VERB.match(text, i)
            if env and env[1] in LITERAL:
                close = END[env[1]].search(text, env.end())
                end = len(text) if close is None else close.end()
                if note_bodies and env[1] == "comment":
                    # Only the note scrubber looks inside excluded text. Keep
                    # the delimiters and preserve ordinary verbatim examples.
                    yield env.end(), close.start() if close else end, True
                    i = end
                    continue
            elif verb and verb.end() < len(text):
                start = verb.end()
                close = text.find(text[start], start + 1)
                end = len(text) if close < 0 else close + 1
            else:
                # Consume escaped % and other control symbols as a unit.
                token = TOKEN.match(text, i)
                i = token.end() if token else i + 1
                continue
        if end > i:
            yield i, end, text[i] == "%"
            i = end
        else:
            i += 1


def visible_source(text: str, include_comments: bool = False) -> str:
    """Blank comments and common literal environments, preserving offsets."""
    chars = list(text)
    for start, end, comment in inactive_spans(text):
        if not (include_comments and comment):
            for j in range(start, end):
                if chars[j] != "\n":
                    chars[j] = " "
    return "".join(chars)


def occurrences(root: Path, include_comments: bool = False, build_dir: str | None = None):
    paths = [root] if root.is_file() else sorted(
        base / name for base, files in manuscript_tree(root, build_dir) for name in files
        if name.endswith(".tex"))
    for path in paths:
        if path.is_symlink():
            continue
        text = path.read_text(encoding="utf-8")
        clean = visible_source(text, include_comments)
        previous, line = 0, 1
        for token in TOKEN.finditer(clean):
            if token[1] != "paraid":
                continue
            match = MARKER_ARGUMENT.match(clean, token.end())
            if match:
                line += text.count("\n", previous, token.start())
                previous = token.start()
                yield match[1], path, line


def skip_space(text: str, position: int) -> int:
    while position < len(text) and text[position].isspace():
        position += 1
    return position


def group(text: str, position: int, opening: str = "{"):
    """Read one literal balanced argument from masked source, retaining offsets."""
    position = skip_space(text, position)
    if position >= len(text) or text[position] != opening:
        raise ValueError("expected a literal balanced argument")
    closing = "}" if opening == "{" else "]"
    start = position
    depth = 1
    braces = 0
    position += 1
    while position < len(text):
        if text[position] == "\\":
            token = TOKEN.match(text, position)
            position = token.end() if token else position + 1
            continue
        char = text[position]
        if opening == "[" and char == "{":
            braces += 1
        elif opening == "[" and char == "}":
            braces -= 1
        elif braces == 0 and char == opening:
            depth += 1
        elif braces == 0 and char == closing:
            depth -= 1
            if depth == 0:
                return start, position + 1
        position += 1
    raise ValueError("unclosed editorial command argument")


def optional_group(text: str, position: int):
    start = skip_space(text, position)
    return group(text, start, "[") if text[start:start + 1] == "[" else (position, position)


def paranote_end(clean: str, position: int) -> int:
    _, end = optional_group(clean, position)
    _, end = group(clean, end)
    _, end = group(clean, end)
    return end


def target_command(text: str, position: int):
    position = skip_space(text, position)
    if text[position:position + 1] == "{":
        start, end = group(text, position)
        token = TOKEN.fullmatch(text[start + 1:end - 1].strip())
        return (token[1] if token else ""), end
    token = TOKEN.match(text, position)
    return (token[1], token.end()) if token else ("", position)


def editorial_spans(text: str, strip_notes: bool = False):
    """Yield whole commands to comment, and any unrelated package replacement."""
    clean = visible_source(text)
    covered = 0
    for token in TOKEN.finditer(clean):
        if token.start() < covered:
            continue
        name = token[1]
        end = token.end()
        replacement = ""
        if name == "paranote":
            end = paranote_end(clean, end)
            if strip_notes:
                replacement = None
        elif name == "paraid":
            _, end = group(clean, end)
        elif name in {"ParagraphIDsOn", "ParagraphIDsOff"}:
            pass
        elif name in {"usepackage", "RequirePackage", "RequirePackageWithOptions", "PassOptionsToPackage"}:
            if name == "PassOptionsToPackage":
                _, option_end = group(clean, end)
            else:
                _, option_end = optional_group(clean, end)
            start, package_end = group(clean, option_end)
            packages = clean[start + 1:package_end - 1].split(",")
            if not any(Path(p.strip()).stem in PACKAGES for p in packages):
                continue
            kept = [p.strip() for p in packages if p.strip() and Path(p.strip()).stem not in PACKAGES]
            _, end = optional_group(clean, package_end)
            if kept:
                replacement = (clean[token.start():start] + "{" + ",".join(kept) + "}"
                               + clean[package_end:end])
        elif name in {"setlength", "addtolength", "newlength"}:
            target, end = target_command(clean, end)
            if target not in SETTINGS:
                continue
            if name != "newlength":
                _, end = group(clean, end)
        elif name in {"renewcommand", "newcommand", "providecommand", "DeclareRobustCommand"}:
            if clean[end:end + 1] == "*":
                end += 1
            target, end = target_command(clean, end)
            if target not in SETTINGS:
                continue
            _, end = optional_group(clean, end)
            _, end = optional_group(clean, end)
            _, end = group(clean, end)
        elif name in {"def", "gdef", "edef", "xdef"}:
            target, end = target_command(clean, end)
            if target not in SETTINGS:
                continue
            _, end = group(clean, end)
        elif name in SETTINGS or name.startswith("paragraphids@"):
            raise ValueError(f"unsupported setting \\{name}; use a separate setlength/renewcommand command")
        else:
            continue
        start = token.start()
        prefix = re.search(r"(?:\\(?:global|long|protected|outer)\s*)+$", clean[covered:start])
        if prefix:
            start = covered + prefix.start()
        covered = end
        yield start, end, replacement


def comment_blocks(text: str):
    """Group adjacent TeX comments so a commented note can span several lines."""
    first = last = None
    for start, end, comment in inactive_spans(text, note_bodies=True):
        if not comment:
            continue
        if first is not None and text[last:start].strip():
            yield first, last
            first = None
        if first is None:
            first = start
        last = end
    if first is not None:
        yield first, last


def strip_commented_notes(text: str) -> str:
    output = []
    cursor = 0
    for first, last in comment_blocks(text):
        raw = text[first:last]
        if r"\paranote" not in raw:
            continue
        # Unwrap the comment layer for parsing only. Source offsets stay intact.
        unwrapped = re.sub(r"(?m)^[ \t]*%+", lambda m: " " * len(m[0]), raw)
        clean = visible_source(unwrapped)
        for token in TOKEN.finditer(visible_source(unwrapped, include_comments=True)):
            if token[1] != "paranote" or first + token.start() < cursor:
                continue
            args = token.end()
            # A bare mention of the command in an ordinary comment is prose.
            # A preceding percent sign in that prose need not start another layer.
            if clean[token.start()] == " ":
                tail = visible_source(unwrapped[args:])
                if not tail.lstrip().startswith(("[", "{")):
                    continue
                end = args + paranote_end(tail, 0)
            else:
                if not clean[args:].lstrip().startswith(("[", "{")):
                    continue
                end = paranote_end(clean, args)
            output.append(text[cursor:first + token.start()])
            cursor = first + end
    output.append(text[cursor:])
    return "".join(output)


def release_source(text: str, strip_notes: bool = False) -> str:
    """Comment literal editorial commands without introducing blank paragraphs."""
    spans = list(editorial_spans(text, strip_notes))
    output = []
    cursor = 0
    for start, end, replacement in spans:
        # Reuse the existing line ending when only whitespace/comment follows.
        # Adding a second newline here would create a new TeX paragraph.
        eol = text.find("\n", end)
        if eol < 0:
            eol = len(text)
        ends_line = re.fullmatch(r"[ \t\r]*(?:%[^\n]*)?", text[end:eol])
        output.append(text[cursor:start])
        if replacement is None:
            # Preserve a comment-only line or the token boundary of an inline note.
            line_start = text.rfind("\n", 0, start) + 1
            output.append("%" if ends_line and not text[line_start:start].strip() else "{}")
            cursor = end
            continue
        if ends_line:
            end = eol
        raw = text[start:end]
        commented = "\n".join(line if line.lstrip().startswith("%") else "% " + line
                              for line in raw.split("\n"))
        output.append(commented)
        if replacement:
            output.append("\n" + replacement)
        if end < len(text) and text[end] != "\n":
            output.append("\n")
        cursor = end
    output.append(text[cursor:])
    result = "".join(output)
    if list(editorial_spans(result)):
        raise ValueError("active editorial command remains after release preparation")
    return strip_commented_notes(result) if strip_notes else result


def has_review_material(text: str) -> bool:
    # Commented markers may have been disabled after the working PDF was built.
    clean = visible_source(text, include_comments=True)
    return (any(t[1] in MARKS | SETTINGS for t in TOKEN.finditer(clean))
            or bool(re.search(r"\b(?:paragraphids|showkeys|kichoproof)\b", clean)))


def prepare_release(root: Path, strip_notes: bool = False, original_main: Path | None = None) -> bool:
    """Internal submit operation, applied only to an already-created staging copy."""
    if not root.is_dir() or not (root / "main.tex").is_file():
        raise ValueError("release preparation requires a staging directory with main.tex")
    # Never turn proposed author corrections into accepted text during export.
    from proofread import ensure_approved
    ensure_approved(root, original_main)
    changes = []
    remove = []
    review = False
    suffixes = {".tex", ".sty", ".cls", ".ltx"}
    if strip_notes:
        suffixes.update({".bbl", ".clo", ".def", ".cfg", ".tikz"})
    for path in sorted(root.rglob("*")):
        if path.suffix.lower() not in suffixes and path.name != RESERVATIONS:
            continue
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            raise ValueError(f"refusing a symlink release source: {path}")
        if path.name in {"paragraphids.sty", "showkeys.sty", "kichoproof.sty", RESERVATIONS}:
            if not path.is_file():
                raise ValueError(f"expected a regular release file: {path}")
            remove.append(path)
            continue
        raw = path.read_bytes()
        if not re.search(rb"paragraphid|paragraphnote|ParagraphIDs|\\paraid|\\paranote|showkeys|kichoproof", raw):
            continue
        text = raw.decode("utf-8")
        review = review or has_review_material(text)
        try:
            result = release_source(text, strip_notes)
        except ValueError as error:
            raise ValueError(f"{path.relative_to(root)}: {error}") from error
        if result != text:
            changes.append((path, result.encode("utf-8")))
    # Validate every file before changing even the staging copy.
    for path, data in changes:
        path.write_bytes(data)
    for path in remove:
        path.unlink()
    return review


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "new", "check", "find", "prepare-release"])
    parser.add_argument("identifiers", nargs="*")
    parser.add_argument("--root", type=Path)
    parser.add_argument("--original-main", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--build-dir", help=argparse.SUPPRESS)
    parser.add_argument("--strip-notes", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--upgrade", action="store_true",
                        help="update an unmodified older package with install")
    parser.add_argument("--count", type=int, default=1)
    parser.add_argument("--include-comments", action="store_true",
                        help="include commented tags in find/check; new always reserves them")
    args = parser.parse_args(argv)
    if args.action != "find" and args.identifiers:
        parser.error("only find accepts a positional ID; use --root for the manuscript path")
    if args.upgrade and args.action != "install":
        parser.error("--upgrade applies only to install")
    if args.strip_notes and args.action != "prepare-release":
        parser.error("--strip-notes applies only to arXiv release preparation")
    if args.action == "prepare-release" and args.root is None:
        parser.error("internal release preparation requires an explicit staging --root")
    if args.root is None:
        args.root = manuscript_root(Path.cwd())
    if not args.root.exists():
        parser.error("--root does not exist")
    if args.action == "install":
        install_style(args.root, "p", args.upgrade)
        return 0
    if args.action == "prepare-release":
        print("review" if prepare_release(args.root, args.strip_notes, args.original_main) else "plain")
        return 0
    if args.action == "find" and not args.identifiers:
        parser.error("find requires an ID")
    if args.count < 1:
        parser.error("--count must be positive")
    if args.action == "new":
        scope = safe_root(args.root) if args.root.is_dir() else manuscript_root(args.root)
        used = {row[0] for row in occurrences(scope, include_comments=True, build_dir=args.build_dir)}
        for value in issue_ids(scope, "p", used, args.count, args.build_dir):
            print("\\paraid{" + value + "}")
        return 0
    rows = list(occurrences(args.root, args.include_comments, args.build_dir))
    if args.action == "find":
        locations = {}
        for value, path, line in rows:
            locations.setdefault(value, []).append((path, line))
        known = set(locations)
        missing = False
        for request in args.identifiers:
            identifier = pasted_id("p", request, known)
            if identifier not in known:
                missing = True
            for path, line in locations.get(identifier, []):
                print(f"{path}:{line}: {identifier}")
        return int(missing)
    seen = {}
    errors = 0
    for value, path, line in rows:
        if not ID.fullmatch(value):
            print(f"INVALID {path}:{line}: {value}")
            errors += 1
        elif value in seen:
            print(f"DUPLICATE {path}:{line}: {value}; first at {seen[value]}")
            errors += 1
        else:
            seen[value] = f"{path}:{line}"
    print(f"{len(rows)} marker(s), {errors} error(s).")
    return int(errors > 0)


if __name__ == "__main__":
    try:
        if sys.version_info < (3, 9):
            raise ValueError("paragraph-ID operations require Python 3.9 or later")
        raise SystemExit(main())
    except (OSError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        raise SystemExit(1)
