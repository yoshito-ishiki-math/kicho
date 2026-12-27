# shellcheck shell=bash

kicho_command_cites_summary() { printf '%s\n' 'Locate citation keys and bibliography entries.'; }
kicho_command_cites_usage() {
    printf '%s\n' 'Usage:
    kicho cites [KEY ...] [--json]'
}
kicho_command_cites_accepts_arguments() { return 0; }
kicho_command_cites() { kicho_manuscript cites "$@"; }
