# shellcheck shell=bash

kicho_command_batch_summary() { printf '%s\n' 'Validate and apply JSON Lines proposals, notes and replacements.'; }
kicho_command_batch_usage() {
    printf '%s\n' 'Usage:
    kicho batch --input FILE (--dry-run | --apply) [--json]'
}
kicho_command_batch_accepts_arguments() { return 0; }
kicho_command_batch() { kicho_manuscript batch "$@"; }
