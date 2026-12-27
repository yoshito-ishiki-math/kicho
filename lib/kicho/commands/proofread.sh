# shellcheck shell=bash
# Literal author corrections and explicit approval; no inferred approval.

kicho_command_proofread_summary() {
    printf 'Mark corrections in red and apply recorded author approvals.\n'
}

kicho_command_proofread_usage() {
    cat <<'USAGE'
Usage:
    kicho proofread install [--upgrade] [--root DIRECTORY]
    kicho proofread new --kind add --new TEXT [--root DIRECTORY]
    kicho proofread new --kind delete --old TEXT [--root DIRECTORY]
    kicho proofread new --kind replace --old TEXT --new TEXT [--root DIRECTORY]
    kicho proofread list [--root DIRECTORY]
    kicho proofread show ID [ID ...] [--root DIRECTORY]
    kicho proofread propose --stdin [--dry-run] [--expect-sha256 HASH] [--json]
    kicho proofread check [--root DIRECTORY]
    kicho proofread approve ID [ID ...] --author NAME [--root DIRECTORY] [--dry-run]
    kicho proofread approve --all --author NAME [--root DIRECTORY] [--dry-run]

Requires Python 3.9+. Add \usepackage{kichoproof} after installation.
The default root is the enclosing manuscript. new prints a snippet with an ID
such as r0001. show prints the location and the old and new text of a pending
correction. Both show and approve accept r0001 or the
digits 0001 copied from the PDF. Keep .kicho-review-ids with the manuscript.
An older local style still gets legacy IDs. Use install --upgrade to update
the unmodified bundled v0.1 style. For legacy r- IDs,
approve also accepts the entire 12-digit suffix. Pending corrections stay red.
approve replaces selected marks with accepted text and preserves originals and
an approval manifest in archives/proofread/. Rebuild the PDF after approval.
USAGE
}

kicho_command_proofread_accepts_arguments() {
    return 0
}

kicho_command_proofread() {
    case "${1:-}" in
        propose) shift; kicho_manuscript propose "$@" ;;
        install|new|list|show|check|approve) kicho_review_run proofread "$@" ;;
        *)
            kicho_error 'proofread requires install, new, list, show, check, or approve.'
            printf "Run 'kicho help proofread' for usage.\n" >&2
            return 1
            ;;
    esac
}
