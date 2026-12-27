# shellcheck shell=bash

kicho_command_context_summary() { printf '%s\n' 'Read marked paragraphs, nearby text and source locations.'; }
kicho_command_context_usage() {
    printf '%s\n' 'Usage:
    kicho context ID [ID ...] [--before N] [--after N] [--definitions] [--references] [--max-bytes N] [--json]'
}
kicho_command_context_accepts_arguments() { return 0; }
kicho_command_context() { kicho_manuscript context "$@"; }
