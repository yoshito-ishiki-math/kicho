# shellcheck shell=bash
# Summarize warnings already emitted by TeX; do not resolve labels or citations.

# File/line locals are read by source.sh through Bash dynamic scoping.
# shellcheck disable=SC2034
kicho_log_diagnostics() {
    local log number message status code
    log="$(kicho_project_output log)"
    local KICHO_SOURCE_FILE="$KICHO_SOURCE_ROOT/$log" KICHO_SOURCE_LINE=0
    if [[ -L "$log" || ! -f "$log" ]]; then
        kicho_source_warn "TeX log is unavailable: '$log'. Run 'kicho build' first." MISSING_LOG
        return 0
    fi
    if kicho_inputs_newer_than "$log" "${1:-}"; then
        kicho_source_warn "TeX log may be stale; '$KICHO_NEWER_INPUT' is newer. Run 'kicho build' to refresh it." STALE_LOG
    else
        status=$?
        if [[ "$status" != 1 ]]; then
            kicho_source_warn 'Could not inspect dependencies to establish log freshness.' UNKNOWN_FRESHNESS
        fi
    fi
    while IFS=$'\t' read -r number code message; do
        [[ -n "$number" ]] || continue
        KICHO_SOURCE_LINE="$number"
        kicho_source_warn "$message" "$code"
    done < <(LC_ALL=C awk '
        function flush(    key) {
            # A TeX hard wrap may split any word, even "undefined".
            # Keep the original warning readable and normalize only the match.
            key = tolower(warning)
            gsub(/[[:space:]]/, "", key)
            if (key ~ /therewereundefined(references|citations)/) {
                summary_line = start
                summary = warning
            } else if (key ~ /undefined/ && key ~ /(citation|reference)/) {
                printf "%d\t%s\t%s\n", start, (key ~ /citation/ ? "UNDEFINED_CITATION" : "UNDEFINED_REFERENCE"), warning
                reported++
            }
            warning = ""
        }
        /^(LaTeX|Package [[:alnum:]_-]+) Warning:/ {
            flush()
            start = NR
            warning = $0
            next
        }
        warning != "" {
            if ($0 ~ /^[[:space:]]*$/) { flush(); next }
            # Physical log wrapping inserts no space. An explicit break
            # before the whole keyword still separates it from the label.
            if ($0 ~ /^undefined([[:space:]]|$)/ && warning !~ /[[:space:]]$/)
                warning = warning " "
            warning = warning $0
        }
        END {
            flush()
            if (!reported && summary_line)
                printf "%d\t%s\t%s\n", summary_line, (tolower(summary) ~ /citation/ ? "UNDEFINED_CITATION" : "UNDEFINED_REFERENCE"), summary
        }
    ' "$log")
    return 0
}
