# Changelog

All notable user-visible changes to Kicho are documented in this file.

## [Unreleased]

## [0.4.0-alpha.1] - 2026-12-27

This prerelease adds manuscript inspection and editing tools for local automation.
Use a working copy and preview edits with `--dry-run`. The optional SQLite index
can contain manuscript text. Keep `.kicho/` private.

- Add JSON responses with diagnostic codes, a build summary and filtered log output.
- Inspect project status, outlines, paragraph context, labels, citations and macros.
- Look up multiple paragraph or correction IDs in a single command.
- Preview and apply paragraph edits and JSON Lines batches with hash checks and backups.
- Insert pending corrections with `proofread propose`. Author approval stays separate.
- Compare paragraph revisions and track ID correspondence between translations.
- Add `index` and `check --changed` to reuse unchanged lexical scans.
- Speed up startup and handle version requests before command discovery.
- Reuse the source scan in `check --log` and deduplicate dependencies in
  first-seen order without pairwise comparisons.
- Reuse successful TeX tool version probes across archives and submissions.
  Use `KICHO_NO_CACHE=1` to force fresh probes.
- Select arXiv figures and styles from source references and compiler records.
  For dynamically named files, refresh those records with `--build`.
- Detect unresolved references and citations across wrapped TeX log lines.
- Honor excluded `comment` blocks in source commands and scrub their
  `\paranote` text when `--strip-notes` is selected.
- Stream TeX scans and avoid starting a subshell per line in split and flatten.
- Report an expanded pending correction at its original location.
- Warn on stale archived PDFs and record freshness in `metadata/archive.json`.
- Return structured diagnostics for invalid configuration in `check --json`.

## [0.3.0] - 2026-11-30

- Issue paragraph and correction IDs from one manuscript ledger, including
  when working inside a chapter. Previously reserved chapter numbers are
  respected even before the snippets are pasted.
- Exclude the configured build directory from paragraph ID checks, lookup
  and allocation, matching proofreading commands.
- Paste a number into `kicho proofread show 0042` to see the pending correction's
  location, original text and proposed text.
- Use `kicho submit --arxiv --strip-notes` to omit active and commented
  `\paranote` contents from the public sources.
- Use `kicho submit --arxiv --verify` to compile the finished ZIP locally
  before saving it. Verification defaults to LuaLaTeX and also supports
  `--verify=pdflatex` and `--verify=xelatex`.

## [0.2.0] - 2026-11-30

Kicho 0.2.0 brings English and Japanese project templates, source checks,
archives, and standard and arXiv submissions to the stable release series.
Paragraph IDs and author-approved corrections now support four-digit numbers
copied from a review PDF. Existing twelve-digit IDs remain valid.

To enable short IDs in a manuscript using the older bundled styles, run
`kicho paraids install --upgrade` and `kicho proofread install --upgrade` in
the manuscript directory. Each command updates its unmodified bundled style.

### Added

- Add `proofread install/new/list/check/approve` and `kichoproof.sty` for red
  additions, deletions, and replacements with correction IDs
- Accept selected author-approved corrections into ordinary source text while
  preserving originals, hashes, correction contents, and attributed audit records
- Refuse pending corrections in both submission modes and rebuild approved
  standard submissions from their cleaned source rather than copying a red PDF
- Configure main/build paths through literal `kicho.conf`, environment variables,
  and global `--main` / `--build-dir` options
- Summarize unresolved TeX citations/references with `check --log` and `build --strict`
- Diagnose optional Python 3.9+ and ZIP capabilities in `doctor`
- Record SHA-256 file hashes and installed TeX tool versions in schema-2 manifests

- Source file/line diagnostics and `check --json` structured output
- `submit --build` to refresh PDFs, compiled bibliographies, and recorder files
- Warnings when known inputs are newer than a copied submission PDF or BBL
- Manage the paragraphids package and literal IDs with `paraids install/new/find/check`
- Disable paragraph IDs, red notes, and showkeys in submission sources; rebuild
  marked standard-submission PDFs and omit the editorial package
- Preserve local style files, including the review package, in archives

- Preserve project-local dependencies in archives and submission packages,
  including inputs outside conventional directories and inline input references
- Ignore comments and literal examples when detecting bibliography usage
- Avoid treating inline verbatim examples as environment openings

### Changed

- Issue paragraph and correction IDs such as `p0001` and `r0001`. Paste the
  digits selected in the PDF to find a paragraph or approve a correction.
  Existing twelve-digit IDs still work, including pasting their full suffix.
- Separate ordered source traversal, project paths, TeX log diagnostics, arXiv
  packaging, and provenance from individual command implementations
- Reuse one deduplicated dependency collector for copying and freshness checks
- Check the Bash syntax of each shell file individually in the test harness

### Fixed

- Run CI on macOS 15 and update BasicTeX together with its installed tools

- Preserve active references beside literal environments, preventing missing
  export dependencies and unsafe cleanup of original figures
- Reject submission dependencies that collide with generated root output files
- Retain page boundaries when flattening full-line `\include` commands
- Remove partial section copies during split rollback and ignore literal marker examples
- Extract one-line and mixed-line abstracts without absorbing subsequent body text

- Preserve referenced figures, recorded data, other files, and populated caches
  during cleaning; prune only empty generated directories after latexmk
- Collect multiline literal dependencies and restore graphics search paths after
  explicit groups and environments, including groups spanning input files
- Reject directory symlinks in source and recorder references and arXiv figures
- Ignore comments and literal examples when extracting arXiv metadata
- Reject path overrides whose outer whitespace cannot survive configuration storage

- Keep explicitly referenced hidden files in arXiv ZIPs while excluding unrelated
  hidden figure files; compile extracted ZIPs in real-template smoke tests
- Process supported static commands in source order, including repeated inputs
  under different graphicspath settings
- Refuse cleaning generated directories containing authored TeX/bibliography/style files
- Clean submission staging on failures and handled HUP/INT/TERM signals

- Resolve literal graphicspath lists and report input/include cycles in `check`
- Preserve nested project-local styles/classes and compiler-recorded inputs
- Keep generated archive/submission copies out of paragraph-ID directory scans
- Stage complete archives before publication and clean up after failures and signals
- Reject dependency copies through symlinks in export destinations
- Preserve known verbatim and listing environments during flattening and submission
- Check every literal file reference on a line and retain escaped percent signs
- Reject symbolic-link flatten output directories and dangling destination links
- Warn when static checks find missing or invalid dependencies in archived sources

## [0.2.0-alpha.3] - 2026-08-26

### Fixed

- Roll back files created by `split` when a later write fails, and avoid
  publishing an arXiv package before generated root metadata is saved
- Preserve AMS math fonts in the English template so inline and display
  mathematics work inside the `amsart` abstract

### Changed

- Separate shared metadata and path predicates from command implementations
- Share the shell-test runner and assertions across test files
- Add real English and Japanese LuaLaTeX template smoke builds to CI
- Consolidate roadmap and architectural review documentation into `TODO.md`
  and `REVIEW.md`

### Added

- Allow `kicho split FILE` to divide an existing project-local TeX file into
  additional section files
- Add `kicho submit --arxiv` for a flattened source ZIP containing `main.bbl`
  instead of `.bib` files, plus a reusable metadata worksheet for manual review
- Add a project-local LuaTeX font-cache fallback for Kicho, generated
  `.latexmkrc` files, and cache-writability diagnostics in `kicho doctor`
- Add `kicho submit --output DIRECTORY` for preserving earlier submission
  packages and preparing revisions without overwriting them

## [0.2.0-alpha.2] - 2026-07-30

### Fixed

- Prevent LaTeX Workshop save-triggered builds from bypassing `latexmk` because
  of a `% !TEX program` magic comment
- Use a relative root filename in the bundled LaTeX Workshop recipe so projects
  under iCloud Drive paths containing spaces or `~` build correctly
- Point the LaTeX Workshop PDF viewer at the expected `build/main.pdf` output
- Report an unknown `init` template clearly even when the project name is omitted

## [0.2.0-alpha.1] - 2026-07-22

### Added

- Command metadata for summaries, usage, examples, aliases, and requirements
- `kicho help COMMAND` and `kicho COMMAND --help`
- English and Japanese project templates
- Environment diagnostics with `kicho doctor`
- Static project validation with `kicho check`
- Marker-based source splitting with `kicho split`
- Recursive source flattening with `kicho flatten`
- Project snapshots with `kicho archive`
- Local submission packages with `kicho submit`
- ShellCheck, syntax, CLI, diagnostic, archive, and workflow tests
- macOS GitHub Actions coverage using the system Bash 3.2

### Changed

- Centralized project and `latexmk` precondition checks in the command loader
- Standardized command help, unsupported-argument errors, exit behavior, and
  overwrite protection
- Expanded documentation to describe the implemented workflow

## [0.1.0]

### Added

- Project initialization with `init`
- LaTeX builds with `build`
- Generated-file cleanup with `clean`
- Initial README, specification, design, and roadmap
