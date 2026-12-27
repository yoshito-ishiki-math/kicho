# Kicho

English | [日本語](README.ja.md)

Kicho is a command-line workflow manager for LaTeX research projects.

It aims to support the entire lifecycle of mathematical writing, from project creation to journal submission, while remaining compatible with standard LaTeX workflows.

The current version provides project initialization, building, cleaning,
environment diagnostics, project validation, source transformations, snapshots,
and local submission packages.

---

## Features

### Current

- Create a new LaTeX research project
- Choose an English or Japanese built-in paper template
- Build the project using `latexmk`
- Clean generated build files
- Check the local environment with `doctor`
- Validate project files and references with `check`
- Create source, PDF, and metadata snapshots with `archive`
- Split explicitly marked source blocks with `split`
- Flatten full-line `\input` and `\include` commands with `flatten`
- Create a local submission package with `submit`
- Create an arXiv source ZIP and metadata worksheet with `submit --arxiv`
- Mark corrections in red and accept author-approved changes with `proofread`
- Show command-specific help with `help COMMAND`
- Show command-specific help with `COMMAND --help`
- Built-in help (`--help`)
- Version information (`--version`)

### Planned

- More complete TeX-aware transformations
- Submission profiles
- Project management utilities

---

## Installation

```bash
git clone https://github.com/yoshito-ishiki-math/kicho.git
cd kicho

chmod +x bin/kicho
```

---

## Quick Start

Create a new project.

```bash
./bin/kicho init MyPaper
```

Create a Japanese LuaLaTeX project using `jlreq`, LuaLaTeX-ja, and the
Harano Aji fonts included with TeX Live.

```bash
./bin/kicho init --template japanese MyJapanesePaper
```

Move into the project directory.

```bash
cd MyPaper
```

Build the project.

```bash
../bin/kicho build
```

Clean generated files.

```bash
../bin/kicho clean
```

Diagnose the installed toolchain, then validate the project without building.

```bash
../bin/kicho doctor
../bin/kicho check
```

Diagnostics include source filenames and line numbers. Use `../bin/kicho check --json` for structured output. Literal graphic paths and input cycles are checked.

Create a snapshot of the source, compiled PDF, and project metadata.

```bash
../bin/kicho archive
```

If a known input is newer than the PDF, `archive` warns and keeps the current
PDF. See `pdf_status` and `newer_input` in `metadata/archive.json`.

Prepare an arXiv upload ZIP. `--build` refreshes the PDF, bibliography, and dependency record before packaging.
Kicho selects local styles and figures from literal references and the TeX
recorder (`.fls`). Files no longer enter the ZIP just by being in `figures/`.
Use `--build --verify` for manuscripts that construct filenames with macros.

```bash
../bin/kicho submit --arxiv --build
```

The command keeps `.bib` files out of the upload ZIP and includes `main.bbl`.
It also creates a project-root `arxiv-metadata.txt` draft for review and reuse.
Kicho does not upload the package.

To omit active and commented `\paranote` text and compile the finished ZIP
locally before saving it, run `kicho submit --arxiv --strip-notes --verify`.
The two options can also be used independently.

Choose a different project-local output directory when keeping an earlier
package or preparing a revision:

```bash
../bin/kicho submit --arxiv --build --output submissions/revision-2
```

Kicho refuses existing output directories and does not provide a destructive
force-overwrite option.

Show available commands.

```bash
../bin/kicho --help
```

---

## Testing

Install the development-time shell linter on macOS.

```bash
brew install shellcheck
```

Then run the complete lint, syntax, and integration test suite from the
repository root.

```bash
bash tests/run.sh
```

Pushes and pull requests run the same suite on macOS 14 with the system
`/bin/bash` to preserve Bash 3.2 compatibility.

---

## VS Code and iCloud Drive

The generated workspace settings make LaTeX Workshop use `latexmk` for both
manual and save-triggered builds. They disable TeX-program magic comments and
pass the relative filename `%DOCFILE_EXT%`, which avoids sending an absolute
iCloud Drive path containing spaces or `~` directly to LuaLaTeX.

The PDF viewer is configured to open `build/main.pdf`. Kicho intentionally does
not generate `main.pdf` in the project root.

Kicho also keeps LuaTeX's font cache under `build/texmf-var/` when `TEXMFVAR`
has not been set explicitly. This avoids font-cache permission failures in
restricted shells and agent environments. The setting is shared by `kicho
build`, direct `latexmk` runs, and the generated LaTeX Workshop configuration.
Run `kicho doctor` to inspect cache writability. Existing explicit `TEXMFVAR`
settings are preserved.

Keep engine selection in `.latexmkrc`. Do not add a line such as this to
`main.tex`:

```tex
% !TEX program = lualatex
```

If an older project exhibits this problem, remove the magic comment and use the
workspace settings from a newly generated Kicho project.

---

## Generated Project Structure

```
MyPaper/
├── main.tex
├── preamble/
├── sections/
├── bib/
├── figures/
├── build/
└── .latexmkrc
```

---

## Workflow

Kicho is designed around the following workflow.

```
init
 ↓
write
 ↓
build
 ↓
split
 ↓
flatten
 ↓
archive
 ↓
submit
```

Current releases implement the basic project commands, archive snapshots,
marker-based splitting, safe flattening, and local submission packages.

---

## Manuscript automation in v0.4.0-alpha.1

Use Python 3.9+ and run these examples from a manuscript root. The new
commands read literal LaTeX and accept `--json`. Start with a working copy.

```bash
kicho status --json
kicho outline --theorems --json
kicho context p0001 p0002 --before 1 --after 1 --definitions --references --json
kicho refs thm:main --json
kicho cites --json
kicho macros --json
kicho build --strict --summary --json
kicho log --overfull --context 2
```

Preview a correction before inserting it. The old text must occur exactly
once in the marked paragraph. Install and load `kichoproof` to typeset marks.

```bash
printf '%s\n' '{"paragraph":"p0001","kind":"replace","old":"claim","new":"lemma"}' |
    kicho proofread propose --stdin --dry-run --json
kicho batch --input changes.jsonl --dry-run --json
```

Remove `--dry-run` for a single proposal or use `--apply` for a batch.
Neither action grants author approval. For direct edits, pass the `sha256`
from `context` to `edit replace ID --stdin --expect-sha256 HASH`. Preview IDs
are temporary. Originals and reasons are saved in `archives/edits/`.

Run `kicho index` to record a comparison baseline, then `kicho check --changed`
to reuse unchanged lexical scans and `kicho diff --paragraphs` to see revisions.
`kicho concordance ../translation --record` records the current ID mapping.
Omit `--record` to inspect later changes. Keep `.kicho/` private because it can
contain source text. Use the full `kicho check --log` before submission.
See [the command specification](SPEC.md#manuscript-tools-in-040-alpha1).

## Philosophy

Kicho is not simply a LaTeX template.

Its goal is to provide a reproducible and lightweight workflow for mathematical writing while remaining close to standard LaTeX tools such as `latexmk`, LuaLaTeX, and Biber.

Rather than replacing existing tools, Kicho integrates them into a consistent project workflow.

---

## Project paths

Project paths can be configured in a literal `kicho.conf`:

```text
main = paper.tex
build_dir = output
```

Global `--main` / `--build-dir` options override environment settings and the
project file. `kicho check --log --json` includes TeX-log diagnostics, and
`kicho build --strict` fails on unresolved citations/references. Export
manifests include file hashes and TeX tool versions. Kicho reuses version
probes for unchanged executables for up to 24 hours. Set `KICHO_NO_CACHE=1`
to probe afresh or `KICHO_CACHE_DIR` to choose a cache outside the project.
See [SPEC.md](SPEC.md) for precedence, safety rules, and the provenance schema.

## License

MIT License

## Paragraph IDs and editorial notes

Kicho distributes the paragraph-ID package and helper. Existing manuscripts retain their IDs and local package versions.

```bash
kicho paraids install --root MyPaper
kicho paraids new --root MyPaper --count 3
kicho paraids check --root MyPaper
```

`submit` and `submit --arxiv` disable IDs and red notes in their release copy; standard submission with review marks rebuilds the clean PDF. `submit --build` refreshes working outputs for either submission mode. These operations require Python 3.9 or later. See [usage](docs/paragraphids.md) and [the command specification](SPEC.md#paraids).

## Proofreading corrections and author approval

Install the package, add `\usepackage{kichoproof}` to the manuscript preamble,
and generate a correction to paste into the source:

```bash
kicho proofread install --root MyPaper
kicho proofread new --root MyPaper --kind replace --old 'Old text' --new 'New text'
kicho proofread list --root MyPaper
kicho proofread show 0001 --root MyPaper
kicho proofread check --root MyPaper
```

Paste the digits from the PDF into `show` to read the old and new text.
Commands run from a section directory use the enclosing manuscript. To record author approval,
use the ID printed by `new` or `list`:

```bash
kicho proofread approve r0001 --author 'Author Name' --root MyPaper
cd MyPaper
kicho build
```

Approval replaces the selected annotation with accepted text and preserves the
original source and an attributed audit record under `archives/proofread/`.
Other corrections stay red. Both submission modes refuse pending corrections.
The commands inspect literal source, do not expand TeX macros, and do not
authenticate the approving author's name. Requires Python 3.9+.
See [the workflow and supported syntax](docs/proofread.md) and
[the command specification](SPEC.md#proofread).
