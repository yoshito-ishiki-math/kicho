"""Machine output shared by manuscript tools and existing Kicho commands."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys

CLI = Path(__file__).resolve().parents[2] / "bin/kicho"


class Problem(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def diagnostic(code, message, severity="error", file=None, line=None):
    return dict(code=code, severity=severity, message=message, file=file, line=line)


def response(command, diagnostics=(), **data):
    errors = sum(item["severity"] == "error" for item in diagnostics)
    return dict(schema_version=1, command=command, success=not errors, errors=errors,
                warnings=len(diagnostics) - errors, diagnostics=list(diagnostics), **data)


def invoke(args, **env):
    return subprocess.run([os.environ.get("KICHO_SHELL", "/bin/bash"), str(CLI), *args],
                          env=dict(os.environ, **env), capture_output=True, text=True,
                          errors="replace")


def code_for(message, default):
    # Compatibility mapping for commands that still have a text-only CLI.
    text = message.lower()
    for phrase, code in (
        ("pending proofreading correction", "PENDING_CORRECTIONS"),
        ("duplicate proofreading", "DUPLICATE_CORRECTION_ID"),
        ("duplicate paragraph", "DUPLICATE_PARAGRAPH_ID"),
        ("unknown proofreading", "UNKNOWN_CORRECTION_ID"),
        ("changed during", "SOURCE_CHANGED"), ("changed before", "SOURCE_CHANGED"),
        ("already exists", "OUTPUT_EXISTS"), ("refusing to overwrite", "OUTPUT_EXISTS"),
        ("symbolic link", "UNSAFE_PATH"), ("symbolic-link", "UNSAFE_PATH"),
        ("may be stale", "STALE_PDF"), ("not installed", "MISSING_TOOL"),
        ("kicho.conf", "INVALID_CONFIG"), ("'.latexmkrc' not found", "MISSING_PROJECT"),
        ("unknown command", "UNKNOWN_COMMAND"), ("does not accept", "INVALID_ARGUMENT"),
        ("unrecognized arguments", "INVALID_ARGUMENT"), ("usage:", "INVALID_ARGUMENT"),
    ):
        if phrase in text:
            return code
    return default


def build_fields(proc, options):
    settings = {"main": "main.tex", "build_dir": "build"}
    config = Path("kicho.conf")
    if config.is_file() and not config.is_symlink():
        for row in config.read_text(encoding="utf-8", errors="replace").splitlines():
            key, sep, value = row.partition("=")
            if sep and key.strip() in settings:
                settings[key.strip()] = value.strip()
    for key in settings:
        settings[key] = os.environ.get("KICHO_" + key.upper(), settings[key])
    for opt in options:
        key, _, value = opt[2:].partition("=")
        settings[key.replace("-", "_")] = value
    directory = Path(settings["build_dir"])
    job = Path(settings["main"]).stem
    log, pdf = directory / (job + ".log"), directory / (job + ".pdf")
    safe = (not directory.is_absolute() and ".." not in directory.parts
            and not any(p.is_symlink() for p in (directory, *directory.parents)))
    output = (log.read_text(errors="replace") if safe and not log.is_symlink() and log.is_file() else "")
    counts = {"undefined_citations": 0, "undefined_references": 0}
    issues = []
    for line in proc.stdout.splitlines():
        match = re.match(r"  WARN  (.+?):(\d+): (.*)", line)
        if not match:
            continue
        message = match[3]
        key = re.sub(r"\s+", "", message.lower())
        if "undefined" in key:
            field = "undefined_citations" if "citation" in key else "undefined_references"
            counts[field] += 1
            code = field[:-1].upper()
        elif "maybestale" in key:
            code = "STALE_LOG"
        else:
            code = "LOG_WARNING"
        issues.append(diagnostic(code, message, "warning", match[1], int(match[2])))
    return dict(log=str(log), pdf_exists=safe and not pdf.is_symlink() and pdf.is_file(),
                overfull_boxes=len(re.findall(r"^Overfull \\[hv]box", output, re.M)), **counts), issues


def legacy(argv):
    options = []
    while argv and argv[0].startswith(("--main=", "--build-dir=")):
        options.append(argv.pop(0))
    command = argv[0]
    if argv.count("--json") != 1:
        raise Problem("INVALID_ARGUMENT", "Specify --json once.")
    argv.remove("--json")
    summary = command == "build" and "--summary" in argv
    if summary:
        argv.remove("--summary")
    if command == "build" and (any(arg not in ("--strict", "--help", "-h") for arg in argv[1:])
                               or argv.count("--strict") > 1):
        raise Problem("INVALID_ARGUMENT", "Invalid build options.")
    proc = invoke([*options, *argv])
    issues, data = [], {}
    if command == "build":
        data, issues = build_fields(proc, options)
    if not summary:
        data["output"] = proc.stdout.rstrip("\n")
    if command in ("paraids", "proofread"):
        records = []
        for line in proc.stdout.splitlines():
            hit = re.match(r"^(.*):(\d+): ([pr][\da-f-]+)(?: (add|delete|replace) pending)?$", line)
            if hit:
                records.append(dict(file=hit[1], line=int(hit[2]), id=hit[3], kind=hit[4]))
            if command == "paraids" and line.startswith(("INVALID ", "DUPLICATE ")):
                issues.append(diagnostic(line.split()[0] + "_PARAGRAPH_ID", line))
        data["results"] = records
    for line in proc.stderr.splitlines():
        if line.lower().startswith("warning:"):
            issues.append(diagnostic(code_for(line, "COMMAND_WARNING"), line, "warning"))
    if proc.returncode and not any(d["severity"] == "error" for d in issues):
        message = proc.stderr.strip() or proc.stdout.strip() or "Requested ID was not found."
        default = ("UNKNOWN_PARAGRAPH_ID" if argv[:2] == ["paraids", "find"]
                   else "BUILD_FAILED" if command == "build" else "COMMAND_FAILED")
        issues.append(diagnostic(code_for(message, default), message[-2048:]))
    return response(command, issues, **data), proc.returncode


if __name__ == "__main__":
    args = sys.argv[1:]
    try:
        report, status = legacy(args)
    except (OSError, ValueError) as error:
        report = response(args[0] if args else "kicho",
                          [diagnostic(getattr(error, "code", "IO_ERROR"), str(error))])
        status = 1
    print(json.dumps(report, ensure_ascii=False))
    sys.exit(status)
