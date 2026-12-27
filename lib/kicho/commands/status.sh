# shellcheck shell=bash

kicho_command_status_summary() { printf '%s\n' 'Summarize manuscript checks, PDF freshness and review blockers.'; }
kicho_command_status_usage() {
    printf '%s\n' 'Usage:
    kicho status [--json]'
}
kicho_command_status_accepts_arguments() { return 0; }
kicho_command_status() { kicho_manuscript status "$@"; }
