# shellcheck shell=bash
# Literal project paths; never source or evaluate project configuration.

KICHO_ENV_MAIN_SET="${KICHO_MAIN+x}"
KICHO_ENV_MAIN="${KICHO_MAIN-}"
KICHO_ENV_BUILD_SET="${KICHO_BUILD_DIR+x}"
KICHO_ENV_BUILD="${KICHO_BUILD_DIR-}"
KICHO_OPTION_MAIN_SET=''
KICHO_OPTION_BUILD_SET=''
KICHO_MAIN=main.tex
KICHO_BUILD_DIR=build
KICHO_JOBNAME=main

kicho_project_options() {
    local option value
    while [[ $# -gt 0 ]]; do
        option="$1"
        case "$option" in
            --main|--build-dir)
                if [[ $# -lt 2 || -z "$2" || "$2" == -* ]]; then
                    kicho_error "$option requires a path."
                    return 1
                fi
                value="$2"
                shift 2
                ;;
            --main=*|--build-dir=*)
                value="${option#*=}"
                option="${option%%=*}"
                shift
                ;;
            *) break ;;
        esac
        case "$option" in
            --main)
                [[ -z "$KICHO_OPTION_MAIN_SET" ]] || { kicho_error 'duplicate --main option.'; return 1; }
                KICHO_OPTION_MAIN_SET=true
                KICHO_OPTION_MAIN="$value"
                ;;
            --build-dir)
                [[ -z "$KICHO_OPTION_BUILD_SET" ]] || { kicho_error 'duplicate --build-dir option.'; return 1; }
                KICHO_OPTION_BUILD_SET=true
                KICHO_OPTION_BUILD="$value"
                ;;
        esac
    done
    # Remaining arguments are consumed by bin/kicho.
    # shellcheck disable=SC2034
    KICHO_ARGUMENTS=("$@")
}

kicho_project_trim() {
    local value="$1"
    value="${value#"${value%%[![:space:]]*}"}"
    value="${value%"${value##*[![:space:]]}"}"
    printf '%s\n' "$value"
}

kicho_project_normalize_path() {
    local component result='' components=()
    IFS='/' read -r -a components <<< "$1"
    for component in "${components[@]}"; do
        [[ -n "$component" && "$component" != . ]] || continue
        [[ -z "$result" ]] || result+='/'
        result+="$component"
    done
    printf '%s\n' "$result"
}

# The loader supplies the origin of each effective setting. An empty origin
# means a command-line or environment override, not a line in kicho.conf.
# The source reporter reads these locals through Bash dynamic scoping.
# shellcheck disable=SC2034
kicho_project_error() {
    if [[ "$project_json" == true ]]; then
        local KICHO_SOURCE_FILE='' KICHO_SOURCE_LINE="${config_line:-0}"
        if [[ -n "$config_line" ]]; then
            KICHO_SOURCE_FILE="$KICHO_SOURCE_ROOT/kicho.conf"
        fi
        kicho_source_fail "$1" INVALID_CONFIG
    else
        kicho_error "$1"
    fi
}

kicho_project_validate_path() {
    local path="$1" description="$2" config_line="$3"
    if [[ -z "$path" || "$path" == /* || "$path" == -* || "$path" == . || "$path" == *$'\n'* || "$path" == *$'\r'* ]] ||
        kicho_path_has_parent_component "$path"; then
        kicho_project_error "$description must be a nonempty project-relative path without '..': '$path'."
        return 1
    fi
    if [[ "$path" != "$(kicho_project_trim "$path")" ]]; then
        kicho_project_error "$description must not have leading or trailing whitespace: '$path'."
        return 1
    fi
    if kicho_path_has_symlink_component "$path"; then
        kicho_project_error "$description does not follow symbolic links: '$path'."
        return 1
    fi
    case "/$path/" in
        */.git/*|*/.agents/*|*/.codex/*|*/.kicho/*)
            kicho_project_error "$description uses a reserved directory: '$path'."
            return 1 ;;
    esac
}

kicho_project_load() {
    local line key value config_line=0 main_line='' build_line=''
    local project_json="${1:-false}"
    KICHO_MAIN=main.tex
    KICHO_BUILD_DIR=build
    if [[ -L kicho.conf || ( -e kicho.conf && ! -f kicho.conf ) ]]; then
        kicho_project_error 'kicho.conf must be a regular file, not a symbolic link.'
        return 1
    fi
    if [[ -f kicho.conf ]]; then
        if [[ ! -r kicho.conf ]]; then
            kicho_project_error 'could not read kicho.conf.'
            return 1
        fi
        while IFS= read -r line || [[ -n "$line" ]]; do
            config_line=$((config_line + 1))
            line="$(kicho_project_trim "$line")"
            [[ -n "$line" && "$line" != \#* ]] || continue
            if [[ "$line" != *=* ]]; then
                kicho_project_error "invalid kicho.conf setting: '$line'."
                return 1
            fi
            key="$(kicho_project_trim "${line%%=*}")"
            value="$(kicho_project_trim "${line#*=}")"
            case "$key" in
                main)
                    [[ -z "$main_line" ]] || { kicho_project_error 'duplicate main in kicho.conf.'; return 1; }
                    main_line="$config_line"
                    KICHO_MAIN="$value" ;;
                build_dir)
                    [[ -z "$build_line" ]] || { kicho_project_error 'duplicate build_dir in kicho.conf.'; return 1; }
                    build_line="$config_line"
                    KICHO_BUILD_DIR="$value" ;;
                *) kicho_project_error "unknown kicho.conf key: '$key'."; return 1 ;;
            esac
            [[ -n "$value" ]] || { kicho_project_error "empty kicho.conf value for '$key'."; return 1; }
        done < kicho.conf
    fi
    [[ -z "$KICHO_ENV_MAIN_SET" ]] || { KICHO_MAIN="$KICHO_ENV_MAIN"; main_line=''; }
    [[ -z "$KICHO_ENV_BUILD_SET" ]] || { KICHO_BUILD_DIR="$KICHO_ENV_BUILD"; build_line=''; }
    [[ -z "$KICHO_OPTION_MAIN_SET" ]] || { KICHO_MAIN="$KICHO_OPTION_MAIN"; main_line=''; }
    [[ -z "$KICHO_OPTION_BUILD_SET" ]] || { KICHO_BUILD_DIR="$KICHO_OPTION_BUILD"; build_line=''; }
    kicho_project_validate_path "$KICHO_MAIN" 'main file' "$main_line" || return 1
    kicho_project_validate_path "$KICHO_BUILD_DIR" 'build directory' "$build_line" || return 1
    KICHO_MAIN="$(kicho_project_normalize_path "$KICHO_MAIN")"
    KICHO_BUILD_DIR="$(kicho_project_normalize_path "$KICHO_BUILD_DIR")"
    kicho_project_validate_path "$KICHO_MAIN" 'main file' "$main_line" || return 1
    kicho_project_validate_path "$KICHO_BUILD_DIR" 'build directory' "$build_line" || return 1
    if [[ "$KICHO_MAIN" != *.tex ]]; then
        config_line="$main_line"
        kicho_project_error 'main file must have a .tex extension.'
        return 1
    fi
    case "$KICHO_BUILD_DIR" in
        archives|archives/*|submission|submission/*|submissions|submissions/*|dist|dist/*)
            config_line="$build_line"
            kicho_project_error "build directory is reserved for exports: '$KICHO_BUILD_DIR'."; return 1 ;;
    esac
    if [[ "$KICHO_MAIN" == "$KICHO_BUILD_DIR"/* ]]; then
        config_line="${build_line:-$main_line}"
        kicho_project_error 'build directory must not contain the main source.'
        return 1
    fi
    KICHO_JOBNAME="${KICHO_MAIN##*/}"
    KICHO_JOBNAME="${KICHO_JOBNAME%.tex}"
}

kicho_project_output() {
    printf '%s/%s.%s\n' "$KICHO_BUILD_DIR" "$KICHO_JOBNAME" "$1"
}

kicho_project_write_config() {
    printf 'main = %s\nbuild_dir = %s\n' "$2" "$3" > "$1/kicho.conf"
}
