# shellcheck shell=bash

kicho_command_log_summary() { printf '%s\n' 'Select errors and overfull boxes from the last TeX log.'; }
kicho_command_log_usage() {
    printf '%s\n' 'Usage:
    kicho log [--errors] [--overfull] [--context N] [--json]'
}
kicho_command_log_accepts_arguments() { return 0; }
kicho_command_log() { kicho_manuscript log "$@"; }
