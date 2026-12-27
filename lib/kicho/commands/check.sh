# shellcheck shell=bash
# Implementation of `kicho check`.

kicho_command_check_summary() {
    printf 'Validate the current Kicho project.\n'
}

kicho_command_check_usage() {
    cat <<'USAGE'
Usage:
    kicho check [--log] [--changed] [--json]

Check project files and literal TeX file references without building.
--log also summarizes undefined citations/references from the existing TeX log.
--json writes structured errors and warnings with source locations.
--changed reuses unchanged lexical events and rechecks all file references.
USAGE
}

kicho_command_check_accepts_arguments() {
    return 0
}

kicho_command_check_examples() {
    cat <<'EXAMPLES'
Examples:
    kicho check
    kicho check --json
    kicho check --help
EXAMPLES
}

# KICHO_CHECK_PDF is consumed by the JSON writer in source.sh.
# shellcheck disable=SC2034
kicho_command_check() {
    local KICHO_SOURCE_JSON=false use_log=false changed=false option argument_error=''
    kicho_source_init
    for option in "$@"; do
        case "$option" in
            --json)
                [[ "$KICHO_SOURCE_JSON" == false ]] || argument_error='duplicate --json option.'
                KICHO_SOURCE_JSON=true ;;
            --log)
                [[ "$use_log" == false ]] || argument_error='duplicate --log option.'
                use_log=true ;;
            --changed)
                [[ "$changed" == false ]] || argument_error='duplicate --changed option.'
                changed=true ;;
            *) argument_error="check does not accept arguments other than '--json', '--changed' and '--log'." ;;
        esac
    done
    if [[ -n "$argument_error" ]]; then
        if [[ "$KICHO_SOURCE_JSON" == true ]]; then
            kicho_source_fail "$argument_error" INVALID_ARGUMENT
            kicho_source_write_json
        else
            kicho_error "$argument_error"
        fi
        return 1
    fi
    if ! kicho_project_load "$KICHO_SOURCE_JSON"; then
        [[ "$KICHO_SOURCE_JSON" != true ]] || kicho_source_write_json
        return 1
    fi

    if [[ "$KICHO_SOURCE_JSON" != true ]]; then
        printf 'Kicho check\n===========\n\nProject files\n'
    fi

    if [[ -f '.latexmkrc' ]]; then
        kicho_source_ok '.latexmkrc found.'
    else
        kicho_source_fail '.latexmkrc was not found.' MISSING_PROJECT
    fi

    if [[ -f "$KICHO_MAIN" ]]; then
        kicho_source_ok "$KICHO_MAIN found."
    else
        kicho_source_fail "$KICHO_MAIN was not found." MISSING_MAIN
    fi

    if [[ -d 'bib' ]]; then
        kicho_source_ok 'bib directory found.'
    else
        kicho_source_warn 'bib directory was not found.' MISSING_DIRECTORY
    fi

    if [[ -d 'figures' ]]; then
        kicho_source_ok 'figures directory found.'
    else
        kicho_source_warn 'figures directory was not found.' MISSING_DIRECTORY
    fi

    if [[ -f "$KICHO_MAIN" ]]; then
        [[ "$KICHO_SOURCE_JSON" == true ]] || printf '\nReferences\n'
        if [[ "$changed" == true ]]; then
            KICHO_EVENT_DIR="$(mktemp -d "${TMPDIR:-/tmp}/kicho-events.XXXXXX")" || return 1
            if ! python3 -B "$KICHO_LIB_DIR/indexing.py" "$KICHO_BUILD_DIR" "$KICHO_EVENT_DIR"; then
                rm -rf -- "$KICHO_EVENT_DIR"
                KICHO_EVENT_DIR=''
                kicho_source_warn 'Index unavailable. Checking all sources.' INDEX_UNAVAILABLE
            fi
        fi
        kicho_source_scan_tex_file "$KICHO_SOURCE_ROOT/$KICHO_MAIN"
        if [[ -n "$KICHO_EVENT_DIR" ]]; then
            rm -rf -- "$KICHO_EVENT_DIR"
            KICHO_EVENT_DIR=''
        fi
    fi

    if [[ "${KICHO_STATUS_PDF:-}" == 1 ]]; then
        local pdf
        pdf="$(kicho_project_output pdf)"
        KICHO_CHECK_PDF=missing
        if [[ -f "$pdf" && ! -L "$pdf" ]]; then
            KICHO_CHECK_PDF=unknown
            if kicho_inputs_newer_than "$pdf" scanned; then
                KICHO_CHECK_PDF=stale
            elif [[ $? == 1 && "$KICHO_DEPENDENCY_INCOMPLETE" == false ]]; then
                KICHO_CHECK_PDF=no_newer_inputs
            fi
        fi
    fi
    if [[ "$use_log" == true ]]; then
        kicho_log_diagnostics scanned
    fi
    if [[ "$KICHO_SOURCE_JSON" == true ]]; then
        kicho_source_write_json
        ((KICHO_SOURCE_ERRORS == 0))
        return
    fi
    printf '\nSummary\n'
    printf '  Errors:   %d\n' "$KICHO_SOURCE_ERRORS"
    printf '  Warnings: %d\n' "$KICHO_SOURCE_WARNINGS"

    if ((KICHO_SOURCE_ERRORS > 0)); then
        printf '\nKicho check found project errors.\n'
        return 1
    fi

    if ((KICHO_SOURCE_WARNINGS > 0)); then
        printf '\nProject checks passed, with warnings.\n'
        return 0
    fi

    printf '\nAll project checks passed.\n'
    return 0
}
