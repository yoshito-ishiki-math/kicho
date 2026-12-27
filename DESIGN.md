# Kicho Design

This document describes the internal design, architecture, and development principles of Kicho.

The README introduces Kicho to users.

The specification defines the command-line interface and user-visible behavior.

This document explains how Kicho is structured internally and why those design choices are used.

---

## Design Goals

Kicho is designed as a lightweight workflow manager for LaTeX research projects.

Its primary goals are:

- support the lifecycle of a mathematical paper
- remain compatible with standard LaTeX tools
- keep simple projects simple
- avoid unnecessary project-specific machinery
- provide reproducible commands for common workflows
- remain understandable enough to maintain without a large framework

Kicho should coordinate existing tools rather than replace them.

---

## Workflow Model

Kicho is organized around the lifecycle of a research paper.

```text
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

Not every project must use every stage.

In particular, Kicho should not force a multi-file document structure on small papers.

A user may write a complete paper in `main.tex` and only split the document when it becomes useful.

---

## Command Architecture

Kicho uses a subcommand-oriented command-line interface.

```text
kicho <command> [arguments] [options]
```

Examples:

```bash
kicho init MyPaper
kicho build
kicho clean
```

Each major user operation should normally correspond to one subcommand.

Global options should be limited to Kicho-wide behavior such as:

```bash
kicho --help
kicho --version
```

This design is intended to remain stable as new commands are introduced.

### Command Metadata Protocol

Each command is represented by a required implementation function and a set of
optional metadata functions. For a command named `build`, the protocol is:

```text
kicho_command_build                    required implementation
kicho_command_build_summary            optional summary
kicho_command_build_usage              optional usage text
kicho_command_build_examples           optional examples
kicho_command_build_aliases            optional aliases
kicho_command_build_accepts_arguments  optional argument opt-in
kicho_command_build_requires_project   optional project requirement
kicho_command_build_requires_latexmk   optional latexmk requirement
```

The loader queries these functions through their naming convention. This keeps
command files independent while allowing common behavior such as help and
precondition checks to remain in the loader.

The entry point handles version requests before loading command modules. For
all other requests the loader collects names during its single directory scan,
validates implementations and aliases, and reuses the resulting arrays for
dispatch, help and doctor. The registry lasts for one CLI invocation.

Metadata functions are optional. Missing descriptive metadata produces either
no output or a minimal default. Missing requirement metadata means that the
requirement does not apply. Commands accept no arguments by default; a command
that parses arguments or options opts in with `accepts_arguments`.

Requirement functions use shell status conventions:

```text
return 0   requirement applies
return 1   requirement does not apply
```

Aliases are whitespace-separated command names printed by the aliases function.
They must use the same naming rules as commands and must not conflict with a
command, another alias, or a reserved command name.

The loader performs command execution in this order:

```text
resolve command or alias
        ↓
query command metadata
        ↓
handle command-specific help
        ↓
reject unsupported arguments
        ↓
check shared requirements
        ↓
run the command implementation
```

Commands remain responsible for their unique work. The loader is responsible
for discovery, metadata access, shared validation, and dispatch.

Command-specific help is handled before shared requirements, so commands such
as `kicho build --help` work outside a project and without `latexmk`.

---

## Current Repository Structure

The Kicho repository currently uses a simple structure similar to:

```text
kicho/
├── .github/workflows/ci.yml
├── bin/
│   └── kicho
├── lib/kicho/
│   ├── common.sh
│   ├── metadata.sh
│   ├── path.sh
│   ├── loader.sh
│   └── commands/
├── templates/
├── tests/
├── README.md
├── SPEC.md
├── DESIGN.md
├── TODO.md
├── REVIEW.md
├── AI.md
└── CHANGELOG.md
```

### `bin/`

Contains the executable command-line interface.

The current implementation is centered on:

```text
bin/kicho
```

This script determines the installation paths and loads the CLI library. The
library is responsible for:

- discovering commands in `lib/kicho/commands/`
- parsing and validating dispatch-level arguments
- displaying help and version information
- reporting errors
- dispatching subcommands

Individual command files contain metadata and command-specific behavior.
Shared dispatch checks and output helpers belong in `loader.sh` and
`common.sh`. Manifest metadata and small project-path predicates live in
`metadata.sh` and `path.sh`; command-specific path rules remain in each command.

### `tests/` and `.github/workflows/`

`tests/run.sh` is the local entry point for ShellCheck, syntax checks, and fast
integration tests. CI runs it on macOS with `/bin/bash`, which is the supported
Bash 3.2 compatibility baseline. A separate CI job runs real English and
Japanese LuaLaTeX template smoke builds.

### `templates/`

Contains files copied by:

```bash
kicho init PROJECT
```

The template defines the initial structure of a Kicho project.

Kicho currently provides two built-in paper templates:

```text
templates/english-paper/    amsart, English
templates/japanese-paper/   jlreq, LuaLaTeX-ja, Japanese
```

`kicho init PROJECT` selects the English template for backward compatibility.
`kicho init --template japanese PROJECT` selects the Japanese template. Template
selection belongs to `init`; build behavior remains owned by each template's
`.latexmkrc`.

Templates may include thin editor integration that selects `latexmk`, but they
must not duplicate the engine or build flags stored in `.latexmkrc`. Root TeX
files must not use `% !TEX program` magic comments because LaTeX Workshop gives
those comments priority over its recipe during automatic builds.

The LaTeX Workshop configuration disables magic-comment build selection and
passes `%DOCFILE_EXT%` to `latexmk`. The editor runs from the root file's
directory, so this keeps iCloud Drive paths containing spaces and literal `~`
characters out of the TeX engine's input filename.

The workspace setting `latex-workshop.latex.outDir` mirrors the conventional
`build/` destination only so the editor can locate the PDF. It does not pass an
output-directory option to `latexmk`; `.latexmkrc` remains authoritative for
where and how compilation occurs.

Documentation files belong to the repository itself and must not be copied into every generated paper project unless there is a specific reason.

---

## Generated Project Structure

A newly created Kicho project currently has a structure similar to:

```text
PROJECT/
├── main.tex
├── preamble/
├── sections/
├── bib/
├── figures/
├── build/
└── .latexmkrc
```

### `main.tex`

The default main document.

The template defaults to `main.tex`; project.sh resolves custom paths from
`kicho.conf`, environment variables, and global command options.

### `preamble/`

Contains reusable preamble fragments or local style definitions.

The directory may remain empty in simple projects.

### `sections/`

Contains split document sections when multi-file organization becomes useful.

Kicho should not require users to move content into this directory immediately.

### `bib/`

Contains bibliography databases and related files.

### `figures/`

Contains figures, diagrams, and other visual assets.

### `build/`

Contains generated compilation files.

The default compiled document is `build/main.pdf`. A root-level `main.pdf` is
not part of the generated project contract.

This directory is disposable and may be deleted by:

```bash
kicho clean
```

### `.latexmkrc`

Contains the project's LaTeX build configuration.

In the current design, `.latexmkrc` is both:

- the build configuration used by `latexmk`
- the minimal marker used to identify a Kicho project

This is intentionally simple and may change later.

---

## Build Architecture

Kicho delegates compilation to the standard LaTeX toolchain.

```text
kicho build
    ↓
latexmk
    ↓
.latexmkrc
    ↓
LuaLaTeX
    ↓
Biber
```

Kicho should not directly reproduce or override configuration already expressed in `.latexmkrc`.

The build command should remain a thin coordination layer.

This provides several benefits:

- users can still run `latexmk` directly
- editor integrations remain usable
- Kicho does not become a custom build system
- the project remains compatible with ordinary LaTeX environments
- build behavior is inspectable outside Kicho

---

## Clean Architecture

The clean command first checks authored files and known source dependencies
inside the selected build directory, then delegates generated-file removal to:

```text
latexmk -C
```

Kicho then prunes empty directories only. Unknown files and populated LuaTeX
caches remain available; the build tree is never recursively deleted.

The clean command must only remove generated files.

It must not remove:

- source files
- bibliography databases
- figures
- preamble files
- project configuration
- manually created research notes

Generated and source files should remain clearly separated.

---

## Project Detection

The current implementation considers a directory to be a Kicho project when it contains:

```text
.latexmkrc
```

This is a pragmatic temporary rule.

It avoids introducing configuration machinery before Kicho needs it.

However, `.latexmkrc` is fundamentally a LaTeX build configuration file, not a Kicho metadata file.

A future release may introduce:

```text
kicho.toml
```

A dedicated configuration file could explicitly identify a Kicho project and store information such as:

```toml
[project]
main = "main.tex"

[build]
directory = "build"

[archive]
directory = "archive"
```

The configuration format must not be introduced until Kicho has settings that justify it.

---

## Configuration Principles

Kicho should avoid duplicating configuration owned by existing tools.

Examples:

- LuaLaTeX options belong in `.latexmkrc`
- LuaTeX cache placement defaults to generated `build/` state while preserving
  an explicit `TEXMFVAR`
- bibliography settings belong in LaTeX or Biber configuration
- editor-specific settings belong in the editor
- Kicho workflow settings may eventually belong in `kicho.toml`

A Kicho-specific setting should only be added when it describes behavior that is genuinely owned by Kicho.

Possible future Kicho settings include:

- main TeX file
- project name
- archive destination
- flatten behavior
- submission profile
- ignored files
- generated package contents

---

## Single-File-First Principle

Kicho follows a single-file-first philosophy.

A new project should be usable immediately with:

```text
main.tex
```

Users should not be forced to begin with many files or directories.

The `sections/` directory exists as an option, not as a requirement.

The `split` command helps users transition from a large single file to a multi-file structure when needed.

The `flatten` command reverses that structure for journal submission or portability.

---

## External Tool Policy

Kicho may rely on standard external tools when they already solve the relevant problem well.

Current dependency:

- `latexmk`

Expected LaTeX toolchain:

- LuaLaTeX
- Biber

Before invoking an external tool, Kicho should check that it is available and provide a clear error if it is missing.

Kicho should preserve the exit status of underlying tools where practical.

---

## Diagnostics Architecture

Kicho separates environment diagnostics from project validation:

```text
doctor    installation and external toolchain
check     current project structure and file references
```

`doctor` may run anywhere. Missing required tools are failures; the absence of
optional tools is a warning. It does not diagnose project files.

`check` deliberately does not use the loader's `requires_project` precondition.
It must be able to inspect and report a missing `.latexmkrc` rather than failing
before its report begins. Its MVP is a conservative static scan of literal TeX
references. It follows `\input` and `\include` recursively, confines resolved
paths to the project root, refuses symbolic-link references, and reports
references containing macros as warnings because evaluating TeX is outside
Kicho's scope. A real build remains the authoritative compiler check.

Both commands print their reports to standard output. Warnings return status
`0`; failures or validation errors return status `1`.

---

## Error-Handling Design

Errors should be:

- concise
- actionable
- written to standard error
- free of unnecessary implementation details

Preferred style:

```text
Error: latexmk is not installed or is not available through PATH.
```

When usage is relevant, Kicho should suggest:

```text
Run 'kicho --help' for usage.
```

Commands should fail early before modifying files whenever possible.

---

## File-Safety Principles

Commands that modify files must follow conservative behavior.

Kicho should:

- avoid overwriting existing files without explicit permission
- fail when an initialization destination already exists
- avoid deleting files outside known generated directories
- preserve source files during cleaning
- make destructive behavior visible
- prefer reversible operations where practical

Commands such as `split`, `flatten`, `archive`, and `submit` require especially
careful file-safety design.

---

## File-Transformation Command Design

### Proofreading corrections

`lib/kicho/latex/kichoproof.sty` renders literal correction commands with red
text, correction IDs, and explicit deletion/replacement cues. The `proofread`
command delegates package installation, snippet generation, validation, and
approval to `lib/kicho/proofread.py`, using Python's standard library. IDs are
independent of paragraph IDs: they identify a correction that disappears from
the active source after approval.

The two commands share manuscript discovery, working-source traversal and ID
allocation in `lib/kicho/review_ids.py`. The traversal excludes the effective
build directory and exports. Old section ledgers contribute their reserved
numbers to the manuscript-wide sequence. Each batch
appends its highest number to `.kicho-review-ids` under an exclusive file lock.
The allocator flushes the reservation before returning any IDs. Approval
manifests also reserve numbers from corrections entered directly in TeX. The
local style declares support for compact IDs so older packages can still
receive compatible snippets.

Approval is a source transformation rather than a display switch. A literal
balanced-argument scanner ignores comments and known literal environments and
rejects malformed, nested, or duplicate corrections before changing sources.
The selected commands are replaced with accepted content; unselected commands
remain active. Accepted argument groups are retained, including empty deletion
groups, preserving local formatting scope and TeX control-word boundaries.
Original bytes and a manifest containing author attribution,
UTC time, correction contents, and before/after hashes are saved under a unique
`archives/proofread/` operation directory. Handled write failures restore the
saved sources. The record attributes the explicit approval command; it does
not authenticate an author or establish mathematical correctness.

Submission staging refuses remaining corrections before disabling the unused
package. ID uniqueness is checked on the original main and selected dependencies.
The flattened main is checked independently so that included corrections keep
their original locations and a generated copy cannot conceal a pending mark.
Existing release preparation and PDF rebuilding handle approved
sources. Ordinary build and archive paths retain pending annotations, so a
successful build cannot silently approve a change.

`proofread show` and `approve` resolve copied numbers against the same pending
corrections and history. The read-only command prints the parser's original
argument text and source location.

### Paragraph review marks

`lib/kicho/latex/paragraphids.sty` is the maintained package source. The
`paraids` shell command delegates installation and literal-ID operations to
`lib/kicho/paraids.py`, using Python's standard library. Package bytes and the
existing identifier format stay compatible with copies previously distributed
through writing skills. Skills no longer own runtime code or package assets.

Submission calls the same helper's internal release preparation only after
copying sources into its temporary workspace. A balanced-delimiter scanner
masks comments and common literal environments, comments complete editorial
commands, and validates all transformations before writing them. It preserves
body text, paragraph boundaries, and unrelated package loading, and fails on
unsupported active package settings. This is a literal source transformation,
not a TeX expansion engine. A marked standard submission invokes the existing
build command in the cleaned workspace and copies that new PDF into the export;
it never substitutes the annotated working PDF after a rebuild failure.

### `split`

The `split` command uses explicit `% kicho:section NAME` and `% kicho:end`
markers. Explicit markers avoid attempting to parse arbitrary TeX structure.
The command defaults to `main.tex` and can also split a specified project-local
`.tex` file, allowing an existing section to be divided further. All source
paths, markers, and output paths are validated before writes begin. The original
source is preserved beside it as a backup, and existing section files are never
overwritten. Validation and rendering consume the same comment-preserving
literal mask, so marker examples inside literal environments cannot disagree
between the two passes. A section path enters the rollback list before its copy
begins, including any partial result of a failed copy.

### `flatten`

The `flatten` command recursively expands full-line `\input` and `\include`
statements. Restricting expansion to complete lines keeps the MVP behavior
explicit and avoids pretending to be a complete TeX parser. Paths are confined
to the project, cycles are rejected, and output is written to `dist/main.tex`
without changing source files. Known verbatim/listing environments are tracked
by the shared `tex-active.awk` filter, preserving source offsets and line counts.
It streams lines, reading ahead only for a split delimiter. The excluded
`comment` environment is inactive in both the AWK and Python readers. The
release note scrubber can still remove notes inside that environment.
The filter masks only literal ranges, so surrounding active text remains
visible; its comment-preserving mode also serves `split` and `flatten`. Strict
transformation scans reject unclosed literal blocks. Expanded `\include`
commands receive leading and trailing `\clearpage`; ordinary `\input` does not.
Output directory links and existing destination links are rejected before
publication.

### `archive`

The `archive` command creates a reproducible, timestamped snapshot without
modifying the project source.

The snapshot contains:

- source files
- bibliography files
- figures
- configuration
- the compiled PDF when available
- JSON metadata containing the Kicho version, creation time, and project name
- read-only Git branch, commit, and dirty-state metadata when available

Generated temporary files other than the compiled PDF are excluded. Git is
queried before archive output is created so the archive itself does not affect
the recorded dirty state. Kicho must not perform Git mutations as part of
archiving. After copying, the existing static checker runs in the snapshot
in a subshell; a failing check is reported as a warning with its diagnostics.
This reports unavailable dependencies after resolved project-local dependencies
have been copied, without claiming complete TeX dependency analysis.

### `submit`

The `submit` command prepares a new local `submission/` directory containing a
flattened main document, bibliography, figures, build configuration, compiled
PDF when available, and a JSON manifest. It never uploads files and never
overwrites an existing package. Dependency collection preflights generated
root filenames before copying, rejecting conflicts instead of replacing a
flattened document, normalized configuration, compiled bibliography, or manifest.
The arXiv worksheet tracks abstract delimiter positions within each line and
publishes only a completely closed abstract.

---

## Implementation Strategy

The current implementation uses a shell script.

This is appropriate while Kicho remains small because it provides:

- direct access to system commands
- minimal dependencies
- fast development
- transparent behavior

The implementation should remain in shell while:

- command parsing remains simple
- file transformations remain manageable
- portability requirements remain limited
- maintenance remains understandable

A migration to another language should only occur when shell becomes a genuine limitation.

Possible future reasons for migration include:

- complex configuration parsing
- substantial TeX source transformation
- cross-platform support
- structured error reporting
- extensive automated testing
- package distribution requirements

The language choice should follow project needs rather than fashion.

---

# Design Philosophy

Kicho is a workflow manager for LaTeX research projects.

Its primary purpose is to manage the lifecycle of a research project while coordinating existing tools into a reproducible workflow.

Kicho is intentionally designed as an orchestration layer rather than a replacement for established tools.

The project follows one fundamental principle:

> **Kicho manages research projects, not research itself.**

---

# Scope

Kicho manages the lifecycle of a LaTeX research project.

The intended workflow is:

```text
Project Initialization
        ↓
Writing
        ↓
Building
        ↓
Project Organization
        ↓
Submission Preparation
        ↓
Archive
```

Kicho focuses on managing the project and its workflow, rather than every aspect of the research process.

For arXiv preparation, Kicho packages files for the existing arXiv submission
workflow; it does not upload or submit on the user's behalf. Metadata extraction
is intentionally limited to common literal TeX forms. A project-root
`arxiv-metadata.txt` remains human-editable and authoritative so Kicho does not
grow into a general TeX parser or silently reinterpret author metadata.

`--strip-notes` removes literal note spans in staging, including inside
consecutive TeX comments. `--verify` compiles a fresh extraction of the final
ZIP with latexmk before the metadata draft and destination are published.

---

# Responsibilities

Kicho is responsible for:

- initializing research projects
- maintaining a consistent project structure
- coordinating document builds
- organizing project files
- preparing submission packages
- archiving completed projects

These responsibilities define the core scope of Kicho.

---

# Non-Goals

Kicho does **not** attempt to replace existing tools.

Instead, it builds upon them.

Examples include:

- Git
- GitHub
- latexmk
- LuaLaTeX
- Biber
- VS Code
- TeXShop
- Zotero
- arXiv

These tools already solve their respective problems well.

Whenever possible, Kicho delegates specialized tasks to them instead of reimplementing their functionality.

---

# Design Principles

Every new feature should satisfy the following principles.

## Workflow First

A feature should improve the lifecycle of a research project.

Features that are unrelated to project workflow generally do not belong in Kicho.

---

## Orchestration over Reinvention

Kicho should coordinate existing tools rather than replace them.

Whenever an established tool already provides a reliable solution, Kicho should integrate with it instead of introducing a new implementation.

---

## Convention over Configuration

Kicho should prefer widely accepted LaTeX conventions whenever practical.

Projects generated by Kicho should remain understandable and usable without Kicho itself.

---

## Simplicity

The simplest architecture that satisfies the requirements should be preferred.

Avoid unnecessary abstraction or configuration.

Complexity should be introduced only when justified by practical needs.

---

## Compatibility

Kicho should remain compatible with standard LaTeX workflows.

Users should always be free to continue using:

- latexmk
- LuaLaTeX
- editors
- Git
- external build tools

outside of Kicho.

---

# Design Guideline

When evaluating a new feature, ask the following question first:

> **Does this improve the lifecycle of a LaTeX research project?**

If the answer is **no**, the feature probably does not belong in Kicho.

If the answer is **yes**, the next question is:

> **Can an existing tool already do this well?**

If so, Kicho should integrate with that tool rather than replace it.

Only functionality that is unique to Kicho should be implemented within Kicho itself.

---

## Documentation Architecture

Kicho documentation is divided by responsibility.

### `README.md`

For first-time users.

Contains:

- project overview
- installation
- quick start
- implemented features
- project philosophy

### `SPEC.md`

Defines user-visible behavior.

Contains:

- commands
- arguments
- options
- exit behavior
- project detection
- compatibility promises

### `DESIGN.md`

Explains internal architecture and rationale.

### `TODO.md`

Tracks implementation priorities and unfinished work.

### `AI.md`

Defines rules for AI-assisted development.

### `CHANGELOG.md` and `RELEASING.md`

`CHANGELOG.md` records user-visible release history. `RELEASING.md` defines the
repeatable release checklist and is not a feature roadmap.

These roles should remain separate to avoid turning the README into a complete internal manual.

---

## Development Principles

Kicho development should follow these principles:

1. Implement the smallest coherent feature first.
2. Keep the command-line interface stable.
3. Preserve compatibility with standard LaTeX tools.
4. Avoid introducing configuration before it is needed.
5. Prefer explicit behavior over hidden automation.
6. Protect user files.
7. Update the specification when user-visible behavior changes.
8. Update the design document when architecture changes.
9. Distinguish clearly between implemented and planned features.
10. Do not let documentation describe features that do not exist.

---

## Current Design Decisions

The following decisions are currently accepted:

- Kicho is a workflow manager, not only a template generator.
- The CLI is organized around subcommands.
- `latexmk` remains the build engine.
- `.latexmkrc` remains the current build configuration.
- `.latexmkrc` is temporarily used for project detection.
- `main.tex` is the current default main document.
- Main and generated-output paths are configurable through project.sh.
- A dedicated `kicho.toml` file may be introduced in the future.
- New projects should support single-file writing.
- Multi-file organization should remain optional.
- Build artifacts belong in the selected generated directory, default `build/`.
- Cleaning must never remove source files.
- `doctor` owns environment diagnostics; `check` owns detailed project validation.
- Static validation reports only references it can resolve conservatively.
- Command help is generated from metadata and runs before precondition checks.
- The supported shell baseline is the macOS system Bash 3.2.


Dependency preservation reuses the static checker's resolved file list. Archives
and submission packages copy these dependencies with their project-relative
paths; arXiv omits bibliography databases. Scans mask inline verbatim examples
and skip known literal blocks. This remains a literal-reference scanner, not a
TeX interpreter; dynamic references are reported for manual review.

### Diagnostics and portable exports

The static checker retains source file/line context through recursive calls,
uses an active input stack independently of the visited-file set, and shares
its literal graphicspath and local-style resolution with export collection.
Human and JSON output use the same error/warning records. JSON escaping reuses
metadata.sh, retaining Bash 3.2 and avoiding another runtime dependency.

Recorder dependency collection reads INPUT/PWD records from build/main.fls
using compiler output rather than expanding arbitrary TeX macros. Only
project-local, regular source dependencies are copied with their relative
paths. Generated auxiliaries and files outside the root are omitted.
Submission --build explicitly refreshes compiler output before collection;
ordinary PDF/BBL copies warn when known inputs are newer. Exports reuse the
collected paths for timestamp checks. Archives record the comparison alongside
their hashes. arXiv exports omit bulk copies of figure directories and local
styles so the dependency list determines which project assets are public.

Archive publication uses a unique staging directory and timestamp lock under
archives/. A subshell owns cleanup traps for success, failure, and signals;
completed snapshots are never used as staging.

Paragraph-ID directory traversal prunes generated Kicho export directories
without preventing an explicitly selected stored edition from being inspected.


### Project configuration and shared export responsibilities

`project.sh` resolves the two literal project-path settings without evaluating
shell or Perl configuration, and centralizes main/output path validation.
`source.sh` owns static source traversal and its diagnostic records. Its small
`tex-events.awk` lexer consumes the shared active-source filter and emits literal
command/group events with opening line numbers. It buffers multiline arguments
and skips escaped braces without expanding TeX. Byte-oriented AWK scanning
preserves UTF-8 path bytes. A graphics-state stack follows explicit groups and
literal environments across recursive inputs; unsupported macros remain warnings.
`dependencies.sh` combines those literal inputs with compiler recorder inputs,
keeps the original relative paths, and owns safe copying into export trees.
For `check --log` the freshness check consumes the completed source traversal.
Build diagnostics still collect their own inputs. Deduplicate file lists in
first-seen order after traversal, since repeated TeX inputs can change state.
Command modules only parse command-specific options and orchestrate these
helpers. Preserve Bash 3.2 and the current command metadata protocol.

`arxiv.sh` owns ZIP staging and metadata worksheets.
`diagnostics.sh` reads warnings produced by existing TeX tools; it never
reimplements citation or label resolution. `provenance.py` uses Python's
standard library for deterministic streaming file hashes and JSON metadata
augmentation. Only successful tool version queries are cached across exports.
Recheck executable identity on each use and replace the cache atomically.
Shared copy/staging helpers remain small functions, without a
plugin framework or generic transaction system.

The active-source filter also feeds metadata extraction. Path-component link
checks are shared by project settings, source/recorder lookup, and flattening.
Project-path validation runs before and after normalization so an export config
can be read back without silently changing the selected path.

## Manuscript inspection and editing

The shell remains the entry point and owns project path precedence. Each
command module supplies a summary, help and dispatch function. Summaries
print one newline-terminated line so the loader can invoke them directly.
`cli_json.py` adapts existing text commands. `check` emits JSON directly in
Bash, including diagnostics for invalid configuration.

`document.py` builds a literal inventory with the review helpers' masking and
balanced group parser. Source offsets stay local to each file. The inventory
visits literal inputs in manuscript order and includes other working sources
once. `manuscript.py` serves the read commands and paragraph comparisons.
`editing.py` plans changes at original offsets, validates the whole batch,
then issues IDs through `review_ids.py`. Edits and approvals share the checked
backup and replacement path but keep separate histories.

`indexing.py` stores optional per-file lexical events and source inventories
in SQLite. Keys cover file bytes and parser sources. `check --changed` replays
events through the same shell traversal as a full check, including repeated
inputs under different graphics paths. Export checks never use cached events.
Edits read the original files afresh. Refreshing the lexical cache does not
advance the explicit index, build or translation baselines.
