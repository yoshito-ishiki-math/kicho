# shellcheck shell=bash
# Command discovery and dispatch for Kicho.

readonly KICHO_COMMAND_DIR="$KICHO_LIB_DIR/commands"

kicho_command_query() {
    local metadata_function="kicho_command_${1//-/_}_$2"

    if ! declare -F "$metadata_function" >/dev/null 2>&1; then
        return 1
    fi

    "$metadata_function"
}

kicho_validate_commands() {
    local command alias aliases aliases_function names=()
    local registered_names=" help version "

    for command in "${KICHO_COMMAND_NAMES[@]}"; do
        if [[ ! "$command" =~ ^[a-z0-9][a-z0-9-]*$ ]]; then
            kicho_error "invalid command filename '$command.sh'."
            exit 1
        fi

        if [[ "$registered_names" == *" $command "* ]]; then
            kicho_error "command name '$command' is reserved or already in use."
            exit 1
        fi

        if ! declare -F "kicho_command_${command//-/_}" >/dev/null; then
            kicho_error "command '$command' has no implementation."
            exit 1
        fi

        registered_names+="$command "
    done

    # Check all canonical names before registering aliases. Most commands
    # have no aliases, so only capture output when the function exists.
    KICHO_COMMAND_ALIASES=()
    for command in "${KICHO_COMMAND_NAMES[@]}"; do
        aliases_function="kicho_command_${command//-/_}_aliases"
        declare -F "$aliases_function" >/dev/null || continue
        aliases="$("$aliases_function")" || continue
        read -r -a names <<< "${aliases//$'\n'/ }"
        for alias in "${names[@]}"; do
            if [[ ! "$alias" =~ ^[a-z0-9][a-z0-9-]*$ ]]; then
                kicho_error "command '$command' has invalid alias '$alias'."
                exit 1
            fi

            if [[ "$registered_names" == *" $alias "* ]]; then
                kicho_error "command alias '$alias' is already in use."
                exit 1
            fi

            registered_names+="$alias "
            KICHO_COMMAND_ALIASES+=("$alias=$command")
        done
    done
}

kicho_load_commands() {
    local command_file filename

    if [[ ! -d "$KICHO_COMMAND_DIR" ]]; then
        kicho_error "command directory not found: '$KICHO_COMMAND_DIR'."
        exit 1
    fi

    KICHO_COMMAND_NAMES=()
    shopt -s nullglob
    for command_file in "$KICHO_COMMAND_DIR"/*.sh; do
        filename="${command_file##*/}"
        KICHO_COMMAND_NAMES+=("${filename%.sh}")
        # shellcheck source=/dev/null
        source "$command_file"
    done
    shopt -u nullglob

    kicho_validate_commands
}

kicho_list_commands() {
    local command summary_function

    for command in "${KICHO_COMMAND_NAMES[@]}"; do
        summary_function="kicho_command_${command//-/_}_summary"
        if declare -F "$summary_function" >/dev/null; then
            printf '    %-16s ' "$command"
            "$summary_function"
        else
            printf '    %s\n' "$command"
        fi
    done
}

kicho_resolve_command() {
    local requested="$1" canonical entry

    for canonical in "${KICHO_COMMAND_NAMES[@]}"; do
        if [[ "$canonical" == "$requested" ]]; then
            printf -v "$2" '%s' "$canonical"
            return
        fi
    done
    for entry in "${KICHO_COMMAND_ALIASES[@]}"; do
        if [[ "${entry%%=*}" == "$requested" ]]; then
            printf -v "$2" '%s' "${entry#*=}"
            return
        fi
    done

    return 1
}

kicho_show_command_help() {
    local requested="$1"
    local command
    local aliases
    local examples
    local summary
    local usage

    if ! kicho_resolve_command "$requested" command; then
        kicho_error "unknown command '$requested'."
        printf "Run 'kicho --help' for usage.\n" >&2
        exit 1
    fi

    summary=""
    if summary="$(kicho_command_query "$command" summary)"; then
        printf '%s\n\n' "$summary"
    fi

    usage=""
    if usage="$(kicho_command_query "$command" usage)"; then
        printf '%s\n' "$usage"
    else
        printf 'Usage:\n    kicho %s\n' "$command"
    fi

    examples=""
    if examples="$(kicho_command_query "$command" examples)"; then
        printf '\n%s\n' "$examples"
    fi

    aliases=""
    if aliases="$(kicho_command_query "$command" aliases)"; then
        printf '\nAliases:\n    %s\n' "$aliases"
    fi
}

kicho_check_command_requirements() {
    local command="$1"

    if kicho_command_query "$command" requires_project; then
        kicho_require_project
        kicho_project_load || exit 1
    fi

    if kicho_command_query "$command" requires_latexmk; then
        kicho_require_latexmk
    fi
}

kicho_dispatch() {
    local command="${1:-}"

    # Native JSON commands keep their own structured results. Adapt existing
    # human-oriented commands without changing their normal execution path.
    if kicho_wants_json "$@"; then
        case "$command" in
            check|status|outline|context|batch|edit|refs|cites|macros|diff|concordance|index|log) ;;
            proofread) if [[ "${2:-}" != propose ]]; then kicho_legacy_json "$@"; return; fi ;;
            *) kicho_legacy_json "$@"; return ;;
        esac
    fi

    case "$command" in
        "")
            kicho_show_help
            return
            ;;

        -h|--help)
            if [[ -n "${2:-}" ]]; then
                kicho_error "'$command' does not accept arguments."
                printf "Run 'kicho --help' for usage.\n" >&2
                return 1
            fi
            kicho_show_help
            return
            ;;

        help)
            shift
            if [[ -z "${1:-}" ]]; then
                kicho_show_help
                return
            fi

            if [[ -n "${2:-}" ]]; then
                kicho_error "help accepts only one command name."
                exit 1
            fi

            kicho_show_command_help "$1"
            return
            ;;
    esac

    if [[ ! "$command" =~ ^[a-z0-9][a-z0-9-]*$ ]]; then
        kicho_error "invalid command name '$command'."
        exit 1
    fi

    local resolved_command
    if ! kicho_resolve_command "$command" resolved_command; then
        kicho_error "unknown command '$command'."
        printf "Run 'kicho --help' for usage.\n" >&2
        exit 1
    fi

    local command_function="kicho_command_${resolved_command//-/_}"

    shift

    case "${1:-}" in
        -h|--help)
            if [[ $# -ne 1 ]]; then
                kicho_error "'$resolved_command --help' does not accept arguments."
                printf "Run 'kicho help %s' for usage.\n" "$resolved_command" >&2
                return 1
            fi

            kicho_show_command_help "$resolved_command"
            return
            ;;
    esac

    if [[ $# -gt 0 ]] &&
        ! kicho_command_query "$resolved_command" accepts_arguments; then
        kicho_error "$resolved_command does not accept arguments."
        printf "Run 'kicho help %s' for usage.\n" "$resolved_command" >&2
        return 1
    fi

    kicho_check_command_requirements "$resolved_command"
    "$command_function" "$@"
}

kicho_legacy_json() {
    local options=()
    if ! kicho_python_available; then
        kicho_json_failure "$1" MISSING_TOOL 'Python 3.9 or later is required for this JSON command.'
        return 1
    fi
    if [[ -n "$KICHO_OPTION_MAIN_SET" ]]; then
        options+=("--main=$KICHO_OPTION_MAIN")
    elif [[ -n "$KICHO_ENV_MAIN_SET" ]]; then
        options+=("--main=$KICHO_ENV_MAIN")
    fi
    if [[ -n "$KICHO_OPTION_BUILD_SET" ]]; then
        options+=("--build-dir=$KICHO_OPTION_BUILD")
    elif [[ -n "$KICHO_ENV_BUILD_SET" ]]; then
        options+=("--build-dir=$KICHO_ENV_BUILD")
    fi
    KICHO_SHELL="$BASH" python3 -B "$KICHO_LIB_DIR/cli_json.py" "${options[@]}" "$@"
}
