# shellcheck shell=bash

kicho_command_macros_summary() { printf '%s\n' 'Locate literal macro definitions and uses.'; }
kicho_command_macros_usage() {
    printf '%s\n' 'Usage:
    kicho macros [NAME ...] [--json]'
}
kicho_command_macros_accepts_arguments() { return 0; }
kicho_command_macros() { kicho_manuscript macros "$@"; }
