"""Read, compare and edit marked manuscripts from the Kicho shell."""
from __future__ import annotations

import argparse
from difflib import SequenceMatcher
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

from cli_json import Problem, diagnostic, invoke, response
from document import Document, public
from indexing import DATABASE, database, digest, prepare_events, save_snapshot, snapshot
from review_ids import safe_root


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Problem("INVALID_ARGUMENT", message)


def arguments(argv):
    action = argv[0]
    parser = Parser(prog="kicho " + action, allow_abbrev=False)
    parser.set_defaults(command=action)
    if action == "outline":
        for flag in ("theorems", "definitions", "questions", "proofs", "labels"):
            parser.add_argument("--" + flag, action="store_true")
    elif action in {"refs", "cites", "macros"}:
        parser.add_argument("names", nargs="*")
    elif action == "context":
        parser.add_argument("ids", nargs="+")
        for flag in ("before", "after"):
            parser.add_argument("--" + flag, type=int, default=0)
        parser.add_argument("--definitions", action="store_true")
        parser.add_argument("--references", action="store_true")
        parser.add_argument("--max-bytes", type=int)
    elif action == "log":
        parser.add_argument("--context", type=int, default=0)
        parser.add_argument("--errors", action="store_true")
        parser.add_argument("--overfull", action="store_true")
    elif action == "concordance":
        parser.add_argument("other", type=Path)
        parser.add_argument("--record", action="store_true")
    elif action == "diff":
        parser.add_argument("--paragraphs", action="store_true", required=True)
        parser.add_argument("other", type=Path, nargs="?")
        parser.add_argument("--since", choices=("index", "last-build"))
    elif action == "index":
        parser.add_argument("--last-build", action="store_true", help=argparse.SUPPRESS)
    elif action == "batch":
        parser.add_argument("--input", required=True)
        mode = parser.add_mutually_exclusive_group(required=True)
        mode.add_argument("--apply", action="store_true")
        mode.add_argument("--dry-run", action="store_true")
    elif action in {"edit", "propose"}:
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--expect-sha256")
        parser.add_argument("--stdin", action="store_true", required=action == "propose")
        if action == "edit":
            parser.add_argument("operation", choices=("replace", "insert-before", "insert-after", "move", "split"))
            parser.add_argument("paragraph")
            parser.add_argument("--after")
            parser.add_argument("--at", type=int)
    elif action != "status":
        parser.error("unknown command")
    if argv.count("--json") > 1:
        parser.error("Specify --json once.")
    return parser.parse_args([a for a in argv[1:] if a != "--json"])


def report_status(doc):
    args = ["check", "--json"]
    if (doc.root / DATABASE).is_file():
        args.append("--changed")
    proc = invoke(args, KICHO_STATUS_PDF="1")
    if not proc.stdout:
        raise Problem("CHECK_FAILED", proc.stderr)
    report = json.loads(proc.stdout)
    issues = report["diagnostics"] + doc.issues
    pdf = report.get("pdf_status", "unknown")
    log = doc.root / doc.build / (Path(doc.main).stem + ".log")
    pages = None
    engine = doc.engine
    if log.is_file() and not log.is_symlink():
        text = log.read_text(errors="replace")
        match = re.search(r"Output written on .*?\((\d+) pages?[,)]", text, re.S)
        pages = int(match[1]) if match else None
        for key, name in (("Lua", "lualatex"), ("XeTeX", "xelatex"), ("pdfTeX", "pdflatex")):
            if text.startswith("This is " + key):
                engine = name
    approved = 0
    history = doc.root / "archives/proofread"
    if not history.is_symlink() and not history.parent.is_symlink():
        for path in history.glob("*/manifest.json"):
            if not path.parent.is_symlink() and not path.is_symlink() and path.is_file():
                saved = json.loads(path.read_bytes())
                if saved.get("status") == "approved":
                    approved += len(saved["corrections"])
    blockers = list(dict.fromkeys(item["code"] for item in issues if item["severity"] == "error"))
    if doc.pending:
        blockers.append("PENDING_CORRECTIONS")
    if pdf == "stale":
        issues.append(diagnostic("STALE_PDF", "Known inputs are newer than the PDF.", "warning"))
    return response("status", issues, main=doc.main, language=doc.language, engine=engine,
                    sections=sum(row["kind"] == "section" for row in doc.outline),
                    paragraph_ids=len(doc.paragraphs),
                    build=dict(pdf_exists=pdf != "missing", freshness=pdf, pages=pages),
                    proofreading=dict(pending=len(doc.corrections), approved=approved),
                    submission=dict(state="blocked" if blockers else "not_verified", reasons=blockers,
                                    unchecked=["compilation", "package_verification"]))


def context(doc, args):
    doc.require_valid()
    if min(args.before, args.after) < 0 or args.max_bytes is not None and args.max_bytes < 256:
        raise Problem("INVALID_ARGUMENT", "Use nonnegative neighbors and at least 256 bytes.")
    requested = [doc.resolve(identifier)["id"] for identifier in args.ids]
    rows, seen = [], set()
    for target in requested:
        pos = doc.positions[target]
        for paragraph in doc.paragraphs[max(0, pos-args.before):pos+args.after+1]:
            pid = paragraph["id"]
            if pid in seen:
                continue
            seen.add(pid)
            items = doc.by_paragraph[pid]
            row = public(paragraph)
            row.pop("name")
            row.pop("kind")
            row["requested"] = pid in requested
            row["labels"] = [s["name"] for s in items if s["kind"] == "refs" and s["role"] == "definition"]
            row["citations"] = [s["name"] for s in items if s["kind"] == "cites"]
            row["corrections"] = [public(s) for s in items if s["kind"] == "correction"]
            row["notes"] = [public(s) for s in items if s["kind"] == "note"]
            if args.references:
                row["references"] = [public(s) for s in items if s["kind"] == "refs" and s["role"] == "use"]
            if args.definitions:
                keys = dict.fromkeys((s["kind"], s["name"]) for s in items if s.get("role") == "use")
                row["definitions"] = [public(s) for key in keys for s in doc.definitions.get(key, [])]
            rows.append(row)
    return response("context", paragraphs=rows, truncated=False)


def query(doc, args):
    command = args.command
    if command == "outline":
        filters = {flag for flag in ("theorems", "definitions", "questions", "proofs") if getattr(args, flag)}
        items = [r for r in doc.outline if r["kind"] in filters or not filters and not args.labels]
        if args.labels:
            items.extend(public(row) for row in doc.symbols["refs"] if row["role"] == "definition")
    else:
        keys = {name.lstrip("\\") if command == "macros" else name for name in args.names}
        if command == "macros" and not keys:
            keys = {key for kind, key in doc.definitions if kind == "macros"}
        items = [public(row) for row in doc.symbols[command]
                 if row["name"] in keys or not keys and command != "macros"]
    return response(command, doc.issues, items=items)


def compare(doc, args):
    doc.require_valid()
    current = doc.snapshot()
    if args.other is not None:
        if getattr(args, "since", None):
            raise Problem("INVALID_ARGUMENT", "Select one directory or --since.")
        other = safe_root(args.other)
        # The other manuscript has its own configuration and generated tree.
        settings = {"main": "main.tex", "build_dir": "build"}
        config = other / "kicho.conf"
        if config.is_file() and not config.is_symlink():
            for line in config.read_text(encoding="utf-8").splitlines():
                name, _, value = line.partition("=")
                if name.strip() in settings:
                    settings[name.strip()] = value.strip()
        for value in settings.values():
            path = Path(value)
            if (not path.parts or path.is_absolute() or ".." in path.parts or
                    any((other / parent).is_symlink() for parent in (path, *path.parents))):
                raise Problem("UNSAFE_PATH", "Invalid comparison project settings.")
        previous = Document(other, settings["main"], settings["build_dir"])
        previous.require_valid()
        old = previous.snapshot()
    else:
        baseline = args.since or "index"
        old = None
        if (doc.root / DATABASE).is_file():
            with database(doc.root) as conn:
                old = snapshot(conn, baseline)
        if old is None:
            raise Problem("MISSING_BASELINE", f"No {baseline} baseline. Run kicho index first.")
    if args.command == "diff":
        items = []
        common = current.keys() & old.keys()
        before = [pid for pid in old if pid in common]
        after = [pid for pid in current if pid in common]
        unchanged_order = set()
        for start, _, length in SequenceMatcher(None, before, after, autojunk=False).get_matching_blocks():
            unchanged_order.update(before[start:start+length])
        for pid in dict.fromkeys([*current, *old]):
            left, right = old.get(pid), current.get(pid)
            if not left:
                change = "added"
            elif not right:
                change = "removed"
            elif left["sha256"] != right["sha256"]:
                change = "changed"
            elif left["file"] != right["file"] or pid not in unchanged_order:
                change = "moved"
            else:
                continue
            items.append(dict(id=pid, change=change, before=left, after=right))
        return response("diff", items=items)
    key = "pair-" + digest(str(other).encode())
    pairs = {pid: [current.get(pid, {}).get("sha256"), old.get(pid, {}).get("sha256")]
             for pid in sorted(current.keys() | old.keys())}
    prior = None
    if args.record or (doc.root / DATABASE).is_file():
        with database(doc.root) as conn:
            prior = snapshot(conn, key)
            if args.record:
                save_snapshot(conn, key, pairs)
    changed = None if prior is None else sorted(pid for pid in pairs.keys() | prior.keys()
                                                  if pairs.get(pid) != prior.get(pid))
    return response("concordance", matched=sorted(current.keys() & old.keys()),
                    left_only=sorted(current.keys() - old.keys()), right_only=sorted(old.keys() - current.keys()),
                    changed_since_sync=changed, recorded=args.record)


def log_report(root, main, build, args):
    log = root / build / (Path(main).stem + ".log")
    if log.is_symlink() or not log.is_file():
        raise Problem("MISSING_LOG", "Run kicho build first.")
    if args.context < 0:
        raise Problem("INVALID_ARGUMENT", "Context must be nonnegative.")
    lines = log.read_text(errors="replace").splitlines()
    items = []
    for i, line in enumerate(lines):
        error = line.startswith("!") or re.match(r"^.+:\d+: ", line)
        overfull = line.startswith(("Overfull \\hbox", "Overfull \\vbox"))
        if ((args.errors and error) or (args.overfull and overfull)
                or not args.errors and not args.overfull and (error or overfull or "Warning:" in line)):
            items.append(dict(line=i+1, message=line, context=lines[max(0, i-args.context):i+args.context+1]))
    return response("log", file=str(log.relative_to(root)), items=items)


def run(args):
    root = Path.cwd()
    main, build = os.environ["KICHO_MAIN"], os.environ["KICHO_BUILD_DIR"]
    action = args.command
    if action == "log":
        return log_report(root, main, build, args)
    if action == "index":
        with database(root) as conn:
            doc = Document(root, main, build, conn)
            doc.require_valid()
            stats = prepare_events(root, build, conn)
            baseline = "last-build" if args.last_build else "index"
            save_snapshot(conn, baseline, doc.snapshot())
        return response(action, baseline=baseline, files=doc.stats, events=stats, paragraphs=len(doc.by_id))
    if action in {"edit", "batch", "propose"}:
        from editing import edit
        doc = Document(root, main, build, editing=True)
        return response("proofread" if action == "propose" else action, **edit(doc, args))
    if (root / DATABASE).is_file() and action not in {"diff", "concordance"}:
        try:
            with database(root) as conn:
                doc = Document(root, main, build, conn)
        except (OSError, ValueError, sqlite3.Error, KeyError, TypeError):
            # A damaged or read-only cache must not prevent inspection.
            doc = Document(root, main, build)
    else:
        doc = Document(root, main, build)
    if action == "status":
        return report_status(doc)
    if action == "context":
        return context(doc, args)
    if action in {"diff", "concordance"}:
        return compare(doc, args)
    return query(doc, args)


def human(report):
    for item in report["diagnostics"]:
        print(f"{item['severity']} [{item['code']}] {item['message']}", file=sys.stderr)
    if "paragraphs" in report and report["command"] == "context":
        for row in report["paragraphs"]:
            yield f"{row['id']}  {row['file']}:{row['line']}  {' / '.join(row['sections'])}\n{row['text']}"
            for key in ("definitions", "references", "notes", "corrections"):
                for item in row.get(key, []):
                    yield f"  {key}  {item['name']}  {item['file']}:{item['line']}  {item.get('definition', '')}"
    elif "items" in report:
        for row in report["items"]:
            if "change" in row:
                yield f"{row['change']} {row['id']}\n- {(row['before'] or {}).get('text', '')}\n+ {(row['after'] or {}).get('text', '')}"
            elif "context" in row:
                yield f"{row['line']}  " + "\n".join(row["context"])
            else:
                fields = ["{}:{}".format(row["file"], row["line"])]
                fields.extend(str(row[k]) for k in ("level", "title", "environment", "number", "role",
                                                      "name", "paragraph", "first", "last") if row.get(k))
                yield "  ".join(fields)
    elif "operations" in report:
        if report["dry_run"]:
            yield "Preview only. New IDs are temporary."
            for row in report["files"]:
                yield row["diff"]
        else:
            yield f"Applied {len(report['operations'])} edit(s). History: {report['history']}"
            for op in report["operations"]:
                yield f"{op['paragraph']}  {op['action']}  {op.get('id', '')}"
    else:
        for key, value in report.items():
            if key not in {"schema_version", "diagnostics", "success", "command"}:
                yield f"{key}  {json.dumps(value, ensure_ascii=False)}"


def render(report, machine, limit=None):
    def encode():
        return (json.dumps(report, ensure_ascii=False, separators=(",", ":")) if machine
                else "\n".join(human(report))) + "\n"

    text = encode()
    if limit is None or len(text.encode()) <= limit:
        return text
    rows = report["paragraphs"]
    report["truncated"] = True
    # Retain the requested ID and hash even when its body needs shortening.
    first = next(row for row in rows if row["requested"])
    rows[:] = [{k: first[k] for k in ("id", "sha256", "file", "line", "sections", "text")}]
    lo, hi = 0, len(first["text"])
    while lo < hi:
        mid = (lo + hi + 1) // 2
        rows[0]["text"] = first["text"][:mid] + "…"
        if len(encode().encode()) <= limit:
            lo = mid
        else:
            hi = mid - 1
    rows[0]["text"] = first["text"][:lo] + "…"
    if len(encode().encode()) > limit:
        rows.clear()
        if not machine:
            return "…\n"
    return encode()


if __name__ == "__main__":
    machine = "--json" in sys.argv
    try:
        args = arguments(sys.argv[1:])
        result = run(args)
        output = render(result, machine, getattr(args, "max_bytes", None))
    except (OSError, ValueError, sqlite3.Error, subprocess.CalledProcessError) as error:
        code = getattr(error, "code", "INVALID_SOURCE")
        if isinstance(error, sqlite3.Error):
            code = "INDEX_ERROR"
        result = response("proofread" if sys.argv[1] == "propose" else sys.argv[1], [diagnostic(code, str(error))])
        output = render(result, machine)
    if output.strip():
        sys.stdout.write(output)
    sys.exit(0 if result["success"] else 1)
