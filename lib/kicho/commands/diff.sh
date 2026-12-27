# shellcheck shell=bash

kicho_command_diff_summary() { printf '%s\n' 'Compare marked paragraphs with a directory or stored baseline.'; }
kicho_command_diff_usage() {
    printf '%s\n' 'Usage:
    kicho diff --paragraphs [OTHER | --since index|last-build] [--json]'
}
kicho_command_diff_accepts_arguments() { return 0; }
kicho_command_diff() { kicho_manuscript diff "$@"; }
