# shellcheck shell=bash

kicho_command_concordance_summary() { printf '%s\n' 'Compare paragraph IDs between two manuscripts.'; }
kicho_command_concordance_usage() {
    printf '%s\n' 'Usage:
    kicho concordance OTHER [--record] [--json]'
}
kicho_command_concordance_accepts_arguments() { return 0; }
kicho_command_concordance() { kicho_manuscript concordance "$@"; }
