# shellcheck shell=bash

kicho_command_edit_summary() { printf '%s\n' 'Edit marked paragraphs with optional hash checks and backups.'; }
kicho_command_edit_usage() {
    printf '%s\n' 'Usage:
    kicho edit replace|insert-before|insert-after ID --stdin [--expect-sha256 HASH] [--dry-run] [--json]
    kicho edit split ID --at N [--expect-sha256 HASH] [--dry-run] [--json]
    kicho edit move ID --after ID [--expect-sha256 HASH] [--dry-run] [--json]'
}
kicho_command_edit_accepts_arguments() { return 0; }
kicho_command_edit() { kicho_manuscript edit "$@"; }
