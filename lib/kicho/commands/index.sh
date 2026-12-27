# shellcheck shell=bash

kicho_command_index_summary() { printf '%s\n' 'Build a local index and record a paragraph baseline.'; }
kicho_command_index_usage() {
    printf '%s\n' 'Usage:
    kicho index [--json]'
}
kicho_command_index_accepts_arguments() { return 0; }
kicho_command_index() { kicho_manuscript index "$@"; }
