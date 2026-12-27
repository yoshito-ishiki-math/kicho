# shellcheck shell=bash

kicho_command_refs_summary() { printf '%s\n' 'Locate label definitions and cross-references.'; }
kicho_command_refs_usage() {
    printf '%s\n' 'Usage:
    kicho refs [KEY ...] [--json]'
}
kicho_command_refs_accepts_arguments() { return 0; }
kicho_command_refs() { kicho_manuscript refs "$@"; }
