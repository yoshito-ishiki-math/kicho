# shellcheck shell=bash
# Kicho owns paragraphids.sty and the shared literal-ID helper.

kicho_command_paraids_summary() {
    printf 'Install, issue, find, and check stable paragraph IDs.\n'
}

kicho_command_paraids_usage() {
    cat <<'USAGE'
Usage:
    kicho paraids install [--upgrade] [--root DIRECTORY]
    kicho paraids new [--root PATH] [--count N]
    kicho paraids find ID [--root PATH] [--include-comments]
    kicho paraids check [--root PATH] [--include-comments]

The root defaults to the current directory. Requires Python 3.9 or later.
Use p0001 or paste just 0001 from the PDF. For legacy p- IDs, find also accepts
the entire 12-digit suffix. An older local style still gets legacy IDs.
install --upgrade updates the unmodified bundled v0.4 style.
new reserves issued numbers in .kicho-review-ids and skips commented IDs.
Scope searches to the active draft.
Submission commands disable the marks in their staging copy automatically.
USAGE
}

kicho_command_paraids_accepts_arguments() {
    return 0
}

kicho_paraids_run() {
    kicho_require_python || return 1
    python3 "$KICHO_LIB_DIR/paraids.py" "$@"
}

kicho_command_paraids() {
    case "${1:-}" in
        install|new|find|check) kicho_paraids_run "$@" ;;
        *)
            kicho_error 'paraids requires install, new, find, or check.'
            printf "Run 'kicho help paraids' for usage.\n" >&2
            return 1
            ;;
    esac
}
