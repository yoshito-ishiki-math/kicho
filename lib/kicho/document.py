"""Literal, offset-preserving manuscript inventory for inspection and edits."""
from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
import json
from pathlib import Path
import re

import paraids
import proofread
from cli_json import Problem, diagnostic
from indexing import Cache, digest
from review_ids import manuscript_tree, pasted_id

HEADINGS = {"part", "chapter", "section", "subsection", "subsubsection", "paragraph", "subparagraph"}
ENVIRONMENTS = {
    "theorem": "theorems", "thm": "theorems", "lemma": "theorems", "lem": "theorems",
    "proposition": "theorems", "prop": "theorems", "corollary": "theorems", "cor": "theorems",
    "definition": "definitions", "defn": "definitions", "dfn": "definitions",
    "question": "questions", "problem": "questions", "conjecture": "questions",
    "proof": "proofs", "example": "examples", "remark": "remarks",
}
DEFINERS = {"newcommand", "renewcommand", "providecommand", "DeclareMathOperator",
            "DeclareRobustCommand", "def", "gdef", "edef", "xdef", "NewDocumentCommand",
            "RenewDocumentCommand", "ProvideDocumentCommand"}
REF = {"ref", "eqref", "pageref", "autoref", "cref", "Cref", "vref", "nameref", "cpageref"}
CITE = {"cite", "citep", "citet", "citeauthor", "textcite", "parencite", "autocite", "nocite",
        "footcite", "smartcite", "citeyear", "Cite", "Textcite", "Parencite", "fullcite"}
ARGUMENTS = HEADINGS | REF | CITE | {"begin", "end", "label", "bibitem", "paraid", "paranote",
                                    "input", "include", "documentclass", "usepackage"}
BLANK = re.compile(r"\r?\n[ \t]*\r?\n")
BIB = re.compile(r"(?im)^[ \t]*@(?!comment\b|string\b|preamble\b)\w+\s*[{(]\s*([^,\s]+)\s*,")


def argument(text, position):
    if text[position:position+1] == "*":
        position += 1
    for _ in range(2):
        _, position = paraids.optional_group(text, position)
    start, end = paraids.group(text, position)
    return text[start+1:end-1].strip(), end


def macro(text, command, position):
    if text[position:position+1] == "*":
        position += 1
    start = paraids.skip_space(text, position)
    if text[start:start+1] == "{":
        _, end = paraids.group(text, start)
        name = text[start+1:end-1].strip()
    else:
        match = paraids.TOKEN.match(text, start)
        if not match:
            raise ValueError("missing macro name")
        name, end = match[0], match.end()
    if not paraids.TOKEN.fullmatch(name):
        raise ValueError("computed macro name")
    if command.endswith("def"):
        params = re.compile(r"(?:\s*#\d)*").match(text, end)
        end = params.end()
    _, stop = argument(text, end)
    if command.endswith("DocumentCommand"):
        _, stop = argument(text, stop)
    return name[1:], end, stop


def parse(text, suffix):
    lines = [i for i, char in enumerate(text) if char == "\n"]
    events = []

    def emit(kind, name, start, end, **extra):
        events.append(dict(kind=kind, name=name, start=start, end=end,
                           line=bisect_right(lines, start) + 1, **extra))

    if suffix == ".bib":
        for hit in BIB.finditer(text):
            emit("cites", hit[1], hit.start(), hit.end(), role="definition")
        return events
    clean = paraids.visible_source(text)
    skip = 0
    for token in paraids.TOKEN.finditer(clean):
        start, command = token.start(), token[1]
        if start < skip or len(command) == 1 and not command.isalpha():
            continue
        try:
            if command in DEFINERS:
                name, skip, end = macro(clean, command, token.end())
                emit("macros", name, start, end, role="definition", definition=text[start:end])
            elif command in ARGUMENTS:
                value, end = argument(clean, token.end())
                if command in REF or command in CITE or command in {"label", "bibitem"}:
                    kind = "refs" if command in REF or command == "label" else "cites"
                    for key in value.split(","):
                        if key.strip() and "\\" not in key:
                            emit(kind, key.strip(), start, end, command=command,
                                 role="definition" if command in {"label", "bibitem"} else "use")
                elif command == "paranote":
                    a, b = paraids.group(clean, end)
                    emit("note", value, start, b, text=text[a+1:b-1])
                    skip = b
                elif command in HEADINGS:
                    emit("heading", value, start, end, level=command)
                else:
                    emit(command, value, start, end)
            elif command not in proofread.COMMANDS:
                emit("macros", command, start, token.end(), role="use")
        except ValueError:
            if command in {"paraid", "paranote"}:
                emit("invalid", command, start, token.end())
    if any(word in text for word in proofread.COMMANDS):
        try:
            for item in proofread.corrections(text):
                emit("correction", item.id, item.start, item.end, operation=item.kind,
                     old=item.old, new=item.new)
        except ValueError as error:
            emit("invalid", str(error), 0, 0)
    events.sort(key=lambda row: row["start"])
    # Find the next structural boundary in a single backwards pass.
    boundary = len(text)
    for row in reversed(events):
        kind = row["kind"]
        if kind == "paraid":
            start = row["end"]
            blank = BLANK.search(text, start, boundary)
            end = blank.start() if blank else boundary
            body = text[start:end]
            row["body"] = start + len(body) - len(body.lstrip())
            row["stop"] = max(row["body"], start + len(body.rstrip()))
        if (kind in {"heading", "paraid", "input", "include"}
                or kind in {"begin", "end"} and row["name"].rstrip("*") in {*ENVIRONMENTS, "document"}):
            boundary = row["start"]
    return events


def aux_numbers(root, main, build):
    directory = root / build
    aux = directory / (Path(main).stem + ".aux")
    if not aux.is_file() or aux.is_symlink():
        return {}
    numbers = {}
    for line in aux.read_text(encoding="utf-8", errors="replace").splitlines():
        match = re.match(r"\\newlabel\{([^{}]+)\}\{\{([^{}]+)\}", line)
        if match:
            numbers[match[1]] = match[2]
    return numbers


def public(item):
    return {key: value for key, value in item.items() if key not in {"start", "end", "body", "stop"}}


class Document:
    def __init__(self, root, main, build, conn=None, editing=False):
        self.root, self.main, self.build = root, main, build
        self.texts, self.events, self.by_id = {}, {}, {}
        self.paragraphs, self.outline, self.issues, self.corrections, self.notes = [], [], [], [], []
        self.symbols = {"refs": [], "cites": [], "macros": []}
        self.by_paragraph = defaultdict(list)
        self.numbers = aux_numbers(root, main, build)
        cache = Cache(conn, "structure", ("document.py", "paraids.py", "proofread.py")) if conn else None
        for base, files in manuscript_tree(root, build):
            for name in files:
                path = base / name
                if path.suffix not in proofread.SUFFIXES | {".bib"} or name in {"kichoproof.sty", "paragraphids.sty"}:
                    continue
                if path.is_symlink() or not path.is_file():
                    if editing:
                        raise Problem("UNSAFE_PATH", f"Unsafe source: {path}")
                    continue
                rel = str(path.relative_to(root))
                raw = path.read_bytes()
                try:
                    text = raw.decode("utf-8")
                except UnicodeError:
                    if path.suffix in {".bib", ".sty", ".cls"} and not any(
                            item.encode() in raw for item in proofread.COMMANDS):
                        continue
                    raise Problem("INVALID_SOURCE", f"Expected UTF-8 source: {rel}")
                self.texts[rel] = text
                if cache is None:
                    self.events[rel] = parse(text, path.suffix)
                else:
                    self.events[rel] = json.loads(cache.get(rel, raw, lambda:
                        json.dumps(parse(text, path.suffix), ensure_ascii=False).encode()))
        self.stats = cache.finish() if cache else {}
        self.visited, self.pending = set(), set()
        self.language, self.engine = None, None
        self.sections, self.stack = [], []
        self.visit(main)
        for rel in self.events:
            if rel not in self.visited:
                self.sections, self.stack = [], []
                self.visit(rel)
        self.positions = {row["id"]: i for i, row in enumerate(self.paragraphs)}
        self.definitions = defaultdict(list)
        for kind, rows in self.symbols.items():
            for row in rows:
                if row["role"] == "definition":
                    self.definitions[kind, row["name"]].append(row)

    def visit(self, rel):
        if rel in self.visited or rel not in self.events:
            return
        self.visited.add(rel)
        text, paragraph = self.texts[rel], None
        for event in self.events[rel]:
            row = dict(event, file=rel)
            kind, name = row["kind"], row["name"]
            if paragraph and row["start"] >= paragraph["stop"]:
                paragraph = None
            pid = paragraph["id"] if paragraph else None
            if kind in {"input", "include"} and "\\" not in name:
                path = Path(name)
                if not path.is_absolute() and ".." not in path.parts and path.name:
                    self.visit(str(path if "." in path.name else Path(name + ".tex")))
            elif kind == "documentclass" and rel == self.main:
                self.language = "ja" if name in {"jlreq", "ltjsarticle", "jsarticle", "ltjsbook"} else None
            elif kind == "usepackage" and "luatexja" in name:
                self.language, self.engine = "ja", "lualatex"
            elif kind == "heading":
                ranks = ["part", "chapter", "section", "subsection", "subsubsection", "paragraph", "subparagraph"]
                self.sections = [item for item in self.sections if ranks.index(item["level"]) < ranks.index(row["level"])]
                node = dict(file=rel, line=row["line"], kind="section", level=row["level"], title=name)
                self.sections.append(node)
                self.outline.append(node)
            elif kind == "begin":
                category = ENVIRONMENTS.get(name.rstrip("*"))
                node = dict(file=rel, line=row["line"], kind=category, environment=name)
                if category:
                    self.outline.append(node)
                self.stack.append(node)
            elif kind == "end":
                if self.stack and self.stack[-1]["environment"] == name:
                    self.stack.pop()
            elif kind == "paraid" and rel.endswith((".tex", ".ltx")):
                if not paraids.ID.fullmatch(name) or name in self.by_id:
                    code = "INVALID_PARAGRAPH_ID" if not paraids.ID.fullmatch(name) else "DUPLICATE_PARAGRAPH_ID"
                    self.issues.append(diagnostic(code, f"Invalid or repeated paragraph {name}", file=rel, line=row["line"]))
                    continue
                body = text[row["body"]:row["stop"]]
                paragraph = dict(row, id=name, text=body, sha256=digest(body.encode()),
                                 sections=[s["title"] for s in self.sections],
                                 environments=[s["environment"] for s in self.stack if s["environment"] != "document"])
                for node in self.sections + self.stack:
                    node.setdefault("first", name)
                    node["last"] = name
                self.by_id[name] = paragraph
                self.paragraphs.append(paragraph)
            elif kind in self.symbols:
                row["paragraph"] = pid
                if kind == "refs" and row["role"] == "definition":
                    row["number"] = self.numbers.get(name)
                    target = next((node for node in reversed(self.stack) if node["kind"]), None)
                    if not target and self.sections and not pid and (not self.stack or self.stack[-1]["environment"] == "document"):
                        target = self.sections[-1]
                    if target is not None and "label" not in target:
                        target.update(label=name, number=row["number"])
                self.symbols[kind].append(row)
                if pid:
                    self.by_paragraph[pid].append(row)
            elif kind in {"correction", "note"}:
                row["paragraph"] = name if kind == "note" else pid
                if kind == "correction":
                    if name in self.pending:
                        self.issues.append(diagnostic("DUPLICATE_CORRECTION_ID", name, file=rel, line=row["line"]))
                    self.pending.add(name)
                    self.corrections.append(row)
                else:
                    self.notes.append(row)
                self.by_paragraph[row["paragraph"]].append(row)
            elif kind == "invalid":
                self.issues.append(diagnostic("INVALID_SOURCE", name, file=rel, line=row["line"]))

    def require_valid(self):
        if self.issues:
            issue = self.issues[0]
            raise Problem(issue["code"], f"{issue['file']}:{issue['line']}: {issue['message']}")

    def resolve(self, request):
        identifier = request if request in self.by_id else pasted_id("p", request, set(self.by_id))
        if identifier not in self.by_id:
            raise Problem("UNKNOWN_PARAGRAPH_ID", f"Unknown paragraph ID: {request}")
        return self.by_id[identifier]

    def snapshot(self):
        return {p["id"]: dict(file=p["file"], line=p["line"], sha256=p["sha256"], text=p["text"])
                for p in self.paragraphs}
