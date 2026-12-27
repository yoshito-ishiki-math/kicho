"""Preflight literal paragraph edits against one immutable source snapshot."""
from __future__ import annotations

from collections import defaultdict
import difflib
import json
from pathlib import Path
import re
import stat
import sys

import paraids
import proofread
from cli_json import Problem
from document import BLANK, HEADINGS, parse
from indexing import digest
from review_ids import issue_ids

STRUCTURAL = HEADINGS | set(proofread.COMMANDS) | {
    "paraid", "paranote", "input", "include", "begin", "end", "par", "verb"
}


def fragment(value):
    if not isinstance(value, str) or not value.strip() or "\0" in value or BLANK.search(value):
        raise Problem("INVALID_EDIT", "Expected one nonempty paragraph fragment.")
    clean = paraids.visible_source(value)
    if clean != value or any(t[1] in STRUCTURAL for t in paraids.TOKEN.finditer(clean)):
        raise Problem("UNSAFE_EDIT", "Comments, literal examples, structural or review commands in an edit.")
    if paraids.group("{" + clean + "}", 0)[1] != len(clean) + 2:
        raise Problem("INVALID_EDIT", "Unbalanced fragment.")
    return value


def read_object(line):
    item = json.loads(line)
    if not isinstance(item, dict):
        raise Problem("INVALID_ARGUMENT", "Expected a JSON object.")
    return item


def requests(args):
    if args.command == "batch":
        text = sys.stdin.read() if args.input == "-" else Path(args.input).read_text(encoding="utf-8")
        result = []
        for n, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            try:
                item = read_object(line)
                if item.get("action") not in ("proofread", "note", "replace"):
                    raise ValueError("action must be proofread, note or replace")
                result.append(item)
            except ValueError as error:
                raise Problem("INVALID_BATCH", f"Line {n}: {error}") from error
        if not result:
            raise Problem("INVALID_BATCH", "Empty batch.")
        return result
    if args.command == "propose":
        item = read_object(sys.stdin.read())
        if item.get("action", "proofread") != "proofread":
            raise Problem("INVALID_EDIT", "propose only inserts pending corrections.")
        item["action"] = "proofread"
    else:
        action = args.operation
        item = dict(action=action, paragraph=args.paragraph)
        if (args.stdin != (action in {"replace", "insert-before", "insert-after"})
                or (args.at is not None) != (action == "split")
                or bool(args.after) != (action == "move")):
            raise Problem("INVALID_ARGUMENT", "Use --stdin for text, --at for split or --after for move.")
        if args.stdin:
            item["new"] = sys.stdin.read().rstrip("\r\n")
        if args.at is not None:
            item["at"] = args.at
        if args.after:
            item["after"] = args.after
    if args.expect_sha256 is not None:
        if item.get("expect_sha256", args.expect_sha256) != args.expect_sha256:
            raise Problem("SOURCE_CHANGED", "Conflicting expected hashes.")
        item["expect_sha256"] = args.expect_sha256
    return [item]


class Plan:
    def __init__(self, doc):
        self.doc = doc
        self.patches = defaultdict(list)
        self.tokens = {"r": [], "p": []}
        self.records = []
        self.checked, self.masked = set(), {}
        self.used = {"r": set(doc.pending), "p": set(doc.by_id)}
        self.used["r"].update(proofread.historical_ids(doc.root))
        for rel, text in doc.texts.items():
            if rel.endswith(".bib"):
                continue
            visible = paraids.visible_source(text, include_comments=True)
            self.used["r"].update(proofread.RESERVED_ID.findall(visible))
            self.used["p"].update(re.findall(r"\\paraid\s*\{(p" + paraids.ID_SUFFIX + r")\}", visible))

    def token(self, prefix, item):
        # Use valid, temporary review IDs. No ledger writes until every file passes.
        number = len(self.tokens[prefix])
        value = f"{prefix}-{number:012x}"
        while value in self.used[prefix]:
            number += 1
            value = f"{prefix}-{number:012x}"
        self.used[prefix].add(value)
        self.tokens[prefix].append(value)
        item["id"] = value
        return value

    def editable(self, pid):
        p = self.doc.resolve(pid)
        if p["id"] not in self.checked:
            text = self.doc.texts[p["file"]]
            if not p["text"] or not p["file"].endswith(".tex"):
                raise Problem("AMBIGUOUS_PARAGRAPH", f"Cannot edit {pid} as a complete TeX paragraph.")
            if p["file"] not in self.masked:
                self.masked[p["file"]] = paraids.visible_source(text)
            clean = self.masked[p["file"]]
            if paraids.group("{" + clean[p["body"]:p["stop"]] + "}", 0)[1] != len(p["text"]) + 2:
                raise Problem("AMBIGUOUS_PARAGRAPH", f"Unbalanced paragraph: {pid}")
            if text[text.rfind("\n", 0, p["start"])+1:p["start"]].strip():
                raise Problem("AMBIGUOUS_PARAGRAPH", f"Put the marker for {pid} at the start of a line.")
            self.checked.add(p["id"])
        return p

    def add(self, item):
        action = item.get("action")
        fields = {"proofread": {"old", "new", "kind"}, "note": {"text"}, "replace": {"new"},
                  "insert-before": {"new"}, "insert-after": {"new"}, "split": {"at"}, "move": {"after"}}
        extra = set(item) - fields[action] - {"paragraph", "expect_sha256", "reason", "action"}
        if extra or not isinstance(item.get("paragraph"), str) or not isinstance(item.get("reason", ""), str):
            raise Problem("INVALID_EDIT", "Expected a paragraph ID and only the fields for this action.")
        p = self.editable(item["paragraph"])
        item["paragraph"] = p["id"]
        if item.get("expect_sha256", p["sha256"]) != p["sha256"]:
            raise Problem("SOURCE_CHANGED", f"Paragraph {p['id']} has changed.")
        rel, body, start, end = p["file"], p["text"], p["body"], p["stop"]
        source = self.doc.texts[rel]
        gap = "\r\n\r\n" if "\r\n" in source else "\n\n"
        if action == "proofread":
            kind = item.setdefault("kind", "replace")
            expected = {"replace": {"old", "new"}, "delete": {"old"}, "add": {"new"}}
            if not isinstance(kind, str) or expected.get(kind) != item.keys() & {"old", "new"}:
                raise Problem("INVALID_EDIT", "Specify the old/new fields for replace, delete or add.")
            contents = "".join("{" + fragment(item[field]) + "}" for field in ("old", "new") if field in item)
            if kind == "add":
                start = end
            else:
                old = item["old"]
                at = body.find(old)
                if at < 0 or body.find(old, at + 1) >= 0:
                    raise Problem("AMBIGUOUS_MATCH", f"Expected exactly one occurrence in {p['id']}.")
                start += at
                end = start + len(old)
                if (paraids.visible_source(body)[at:at+len(old)] != old or
                        any(t.start() < at < t.end() or t.start() < at+len(old) < t.end()
                            for t in paraids.TOKEN.finditer(body))):
                    raise Problem("UNSAFE_EDIT", "The match is masked or divides a control sequence.")
            if any(row["kind"] in {"note", "correction"} and row["start"] < end and row["end"] > start
                   for row in self.doc.by_paragraph[p["id"]]):
                raise Problem("PENDING_CORRECTIONS", "The target overlaps a review mark.")
            replacement = "\\kicho" + kind + "{" + self.token("r", item) + "}" + contents
        elif action == "note":
            start = end
            replacement = "\\paranote{" + p["id"] + "}{" + fragment(item.get("text")) + "}"
        elif action in {"insert-before", "insert-after"}:
            mark = "\\paraid{" + self.token("p", item) + "} " + fragment(item.get("new"))
            start = end = p["start"] if action == "insert-before" else end
            replacement = mark + gap if action == "insert-before" else gap + mark
        else:
            # Whole-body changes must never discard review marks or structural TeX.
            fragment(body)
            if action == "replace":
                replacement = fragment(item.get("new"))
            elif action == "split":
                at = item["at"]
                if not 0 < at < len(body):
                    raise Problem("INVALID_EDIT", "Split position must be inside the paragraph.")
                left, right = fragment(body[:at].rstrip()), fragment(body[at:].lstrip())
                if any(t.start() < at < t.end() for t in paraids.TOKEN.finditer(body)):
                    raise Problem("UNSAFE_EDIT", "Cannot split a control sequence.")
                replacement = left + gap + "\\paraid{" + self.token("p", item) + "} " + right
            else:
                target = self.editable(item["after"])
                if target["id"] == p["id"]:
                    raise Problem("INVALID_EDIT", "Cannot move a paragraph after itself.")
                start, replacement = p["start"], ""
                pos = target["stop"]
                self.patches[target["file"]].append((pos, pos, gap + source[start:end]))
        self.patches[rel].append((start, end, replacement))
        item.update(file=rel, line=p["line"])
        self.records.append(item)

    def render(self, mapping):
        changes = []
        for rel, patches in self.patches.items():
            before, cursor, pieces = self.doc.texts[rel], 0, []
            for start, end, replacement in sorted(patches, key=lambda patch: patch[:2]):
                if start < cursor:
                    raise Problem("OVERLAPPING_EDITS", f"Overlapping edits in {rel}.")
                # Substitute only the generated mark, never a literal ID in user text.
                replacement = re.sub(r"(\\(?:paraid|kichoadd|kichodelete|kichoreplace)\{)([pr]-[a-f0-9]{12})\}",
                                     lambda m: m[1] + mapping.get(m[2], m[2]) + "}", replacement)
                pieces.extend((before[cursor:start], replacement))
                cursor = end
            after = "".join([*pieces, before[cursor:]])
            path = self.doc.root / rel
            if path.is_symlink() or path.resolve() != path or path.read_bytes() != before.encode():
                raise Problem("SOURCE_CHANGED", f"Source changed during preflight: {rel}")
            changes.append((path, before.encode(), after.encode(), stat.S_IMODE(path.stat().st_mode)))
        return changes

    def validate(self, changes):
        pending, paragraphs, notes = set(), set(), 0
        changed = {str(path.relative_to(self.doc.root)): raw.decode() for path, _, raw, _ in changes}
        for rel, events in self.doc.events.items():
            if rel in changed:
                events = parse(changed[rel], Path(rel).suffix)
            for event in events:
                kind, name = event["kind"], event["name"]
                if kind == "invalid":
                    raise Problem("INVALID_EDIT", f"Invalid edited source: {rel}")
                if kind == "note":
                    notes += 1
                if kind == "correction" or (kind == "paraid" and rel.endswith((".tex", ".ltx"))):
                    seen = pending if kind == "correction" else paragraphs
                    if name in seen:
                        raise Problem("INVALID_EDIT", f"Duplicate ID after editing: {name}")
                    seen.add(name)
        if (pending != self.doc.pending | set(self.tokens["r"])
                or paragraphs != set(self.doc.by_id) | set(self.tokens["p"])
                or notes != len(self.doc.notes) + sum(r["action"] == "note" for r in self.records)):
            raise Problem("UNSAFE_EDIT", "The edit would hide, remove or duplicate a review mark.")

    def execute(self, dry_run):
        changes = self.render({})
        self.validate(changes)
        result = dict(dry_run=dry_run, operations=self.records, files=[])
        if not dry_run:
            ids = {}
            for prefix, tokens in self.tokens.items():
                if tokens:
                    ids.update(zip(tokens, issue_ids(self.doc.root, prefix, self.used[prefix],
                                                     len(tokens), self.doc.build)))
            changes = self.render(ids)
            for item in self.records:
                if "id" in item:
                    item["id"] = ids[item["id"]]
            saved = proofread.commit_changes(self.doc.root, changes, self.records)
            result["history"] = str(saved.relative_to(self.doc.root))
        for path, before, after, _ in changes:
            name = str(path.relative_to(self.doc.root))
            row = dict(file=name, before_sha256=digest(before), after_sha256=digest(after))
            if dry_run:
                row["diff"] = "".join(difflib.unified_diff(before.decode().splitlines(True),
                                                          after.decode().splitlines(True), name, name))
            result["files"].append(row)
        return result


def edit(doc, args):
    doc.require_valid()
    plan = Plan(doc)
    for number, item in enumerate(requests(args), 1):
        try:
            plan.add(item)
        except ValueError as error:
            raise Problem(getattr(error, "code", "INVALID_EDIT"), f"Operation {number}: {error}") from error
    return plan.execute(args.dry_run)
