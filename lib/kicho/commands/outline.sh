# shellcheck shell=bash

kicho_command_outline_summary() { printf '%s\n' 'List sections and theorem-like environments in source order.'; }
kicho_command_outline_usage() {
    printf '%s\n' 'Usage:
    kicho outline [--theorems] [--definitions] [--questions] [--proofs] [--labels] [--json]'
}
kicho_command_outline_accepts_arguments() { return 0; }
kicho_command_outline() { kicho_manuscript outline "$@"; }
