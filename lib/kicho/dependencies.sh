# shellcheck shell=bash
# Preserve project-local inputs recorded by the compiler, without parsing TeX.

kicho_collect_recorded_dependencies() {
    local root="$KICHO_SOURCE_ROOT" recorder recorded_root recorded_path records line file relative
    local directory resolved physical_directory="$root" last_directory=.
    recorder="$(kicho_project_output fls)"
    KICHO_RECORDED_FILES=()
    [[ -e "$recorder" || -L "$recorder" ]] || return 0
    if [[ -L "$recorder" || ! -f "$recorder" ]]; then
        kicho_error "compiler dependency record is not a regular file: '$recorder'."
        return 1
    fi
    recorded_path="$(LC_ALL=C awk '/^PWD / { sub(/^PWD /, ""); print; exit }' "$recorder")" || return 1
    recorded_root="$recorded_path"
    if [[ -z "$recorded_root" ]] ||
        ! recorded_root="$(cd -- "$recorded_root" 2>/dev/null && pwd -P)" ||
        [[ "$recorded_root" != "$root" ]]; then
        printf "Warning: '%s' belongs to another project root; run 'kicho build' to refresh it.\n" "$recorder" >&2
        KICHO_DEPENDENCY_INCOMPLETE=true
        return 0
    fi
    # TeX often records the same input many times. Check each spelling once,
    # retaining the original order and validating all distinct paths.
    records="$(LC_ALL=C awk '/^INPUT / && !seen[$0]++' "$recorder")" || return 1
    [[ -n "$records" ]] || return 0
    while IFS= read -r line; do
        file="${line#INPUT }"
        if [[ "$file" == /* ]]; then
            if [[ "$file" == "$recorded_path/"* ]]; then
                file="$root/${file#"$recorded_path/"}"
            fi
            kicho_path_is_within_root "$root" "$file" || continue
            relative="${file#"$root/"}"
        else
            relative="$file"
            while [[ "$relative" == ./* ]]; do relative="${relative#./}"; done
        fi
        [[ "$relative" == "$KICHO_MAIN" || "$relative" == "$KICHO_BUILD_DIR/texmf-var/"* ]] && continue
        case "$relative" in
            *.aux|*.bbl|*.blg|*.log|*.fls|*.fdb_latexmk|*.bcf|*.run.xml|*.toc|*.lof|*.lot|*.out|*.synctex|*.synctex.gz) continue ;;
        esac
        if kicho_path_has_parent_component "$relative"; then
            kicho_error "unsafe recorded dependency: '$relative'."
            return 1
        fi
        if kicho_path_has_symlink_component "$relative"; then
            kicho_error "recorded dependency is a symbolic link: '$relative'."
            return 1
        fi
        directory="${relative%/*}"
        [[ "$directory" != "$relative" ]] || directory=.
        if [[ "$directory" != "$last_directory" ]]; then
            if ! resolved="$(CDPATH='' cd -- "$directory" 2>/dev/null && pwd -P)"; then
                printf "Warning: recorded dependency was not found: '%s'; run 'kicho build' to refresh it.\n" "$relative" >&2
                KICHO_DEPENDENCY_INCOMPLETE=true
                continue
            fi
            physical_directory="$resolved"
            last_directory="$directory"
        fi
        if ! kicho_path_is_within_root "$root" "$physical_directory" || [[ -L "$relative" ]]; then
            kicho_error "recorded dependency is a symbolic link or resolves outside the project: '$relative'."
            return 1
        fi
        if [[ -f "$relative" ]]; then
            KICHO_RECORDED_FILES+=("$root/$relative")
        else
            printf "Warning: recorded dependency was not found: '%s'; run 'kicho build' to refresh it.\n" "$relative" >&2
            KICHO_DEPENDENCY_INCOMPLETE=true
        fi
    done <<< "$records"
    return 0
}

# Isolate a fresh traversal from the caller's diagnostic state (e.g. build).
# shellcheck disable=SC2034
kicho_dependencies_collect() {
    local mode="$1"
    local KICHO_SOURCE_QUIET=true KICHO_SOURCE_JSON=true
    [[ "$mode" != export ]] || KICHO_SOURCE_JSON=false
    local KICHO_SOURCE_ROOT KICHO_SOURCE_VISITED='' KICHO_SOURCE_STACK=''
    local KICHO_SOURCE_FILE='' KICHO_SOURCE_LINE=0 KICHO_SOURCE_RESOLVED=''
    local KICHO_SOURCE_DIAGNOSTICS=() KICHO_SOURCE_FILES=() KICHO_SOURCE_KINDS=()
    local KICHO_SOURCE_ERRORS=0 KICHO_SOURCE_WARNINGS=0 KICHO_SOURCE_USES_BIBLIOGRAPHY=false
    local KICHO_SOURCE_GRAPHICS_PATHS=() KICHO_SOURCE_GRAPHICS_DYNAMIC=false
    local KICHO_SOURCE_GROUP_COUNTS=() KICHO_SOURCE_GROUP_PATHS=() KICHO_SOURCE_GROUP_DYNAMIC=()
    kicho_source_init
    if [[ -f "$KICHO_MAIN" ]]; then
        kicho_source_scan_tex_file "$KICHO_SOURCE_ROOT/$KICHO_MAIN" >&2
    fi
    kicho_dependencies_from_scan
}

# Merge the completed traversal with recorder-only inputs. Do not reset the
# source diagnostics or skip repeated TeX inputs during the traversal itself.
# The archive command reads KICHO_DEPENDENCY_INCOMPLETE for PDF freshness.
# shellcheck disable=SC2034
kicho_dependencies_from_scan() {
    local KICHO_RECORDED_FILES=() files indices index
    KICHO_DEPENDENCY_INCOMPLETE=false
    if [[ ! -f "$KICHO_MAIN" ]] || ((KICHO_SOURCE_ERRORS || KICHO_SOURCE_WARNINGS)); then
        KICHO_DEPENDENCY_INCOMPLETE=true
    fi
    kicho_collect_recorded_dependencies || return 1
    KICHO_DEPENDENCY_ERRORS="$KICHO_SOURCE_ERRORS"
    KICHO_DEPENDENCY_USES_BIBLIOGRAPHY="$KICHO_SOURCE_USES_BIBLIOGRAPHY"
    files=("${KICHO_SOURCE_FILES[@]}" "${KICHO_RECORDED_FILES[@]}")
    if ((${#files[@]} < 2)); then
        KICHO_DEPENDENCY_FILES=("${files[@]}")
        return 0
    fi
    # Use one line per key even for unusual paths. Only indices cross back
    # from awk, so the original paths are never parsed as shell expressions.
    indices="$(printf '%q\n' "${files[@]}" | LC_ALL=C awk '!seen[$0]++ { print NR - 1 }')" || return 1
    KICHO_DEPENDENCY_FILES=()
    while IFS= read -r index; do
        KICHO_DEPENDENCY_FILES+=("${files[index]}")
    done <<< "$indices"
}

kicho_copy_source_dependencies() {
    local destination="$1" mode="$2" file relative root output_name pdf
    root="$(pwd -P)"
    pdf="$(kicho_project_output pdf)"
    kicho_dependencies_collect export || return 1
    if ((KICHO_DEPENDENCY_ERRORS > 0)) && [[ "$mode" != archive ]]; then
        kicho_error 'submission has missing or unsafe source dependencies.'
        return 1
    fi
    if [[ "$mode" == arxiv && "$KICHO_DEPENDENCY_USES_BIBLIOGRAPHY" == true && ! -f "$(kicho_project_output bbl)" ]]; then
        kicho_error "$(kicho_project_output bbl) was not found for an included document that uses a bibliography."
        return 1
    fi
    # Dependencies retain their original names; never replace generated output.
    for file in "${KICHO_DEPENDENCY_FILES[@]}"; do
        relative="${file#"$root/"}"
        [[ "$relative" != "$KICHO_MAIN" ]] || continue
        if [[ "/$relative/" == */.kicho/* ]]; then
            kicho_error "cannot export a private index dependency: '$relative'."
            return 1
        fi
        [[ "$relative" != */* ]] || continue
        output_name="$(printf '%s' "$relative" | LC_ALL=C tr '[:upper:]' '[:lower:]')"
        case "$mode/$output_name" in
            arxiv/main.tex|arxiv/main.bbl|standard/main.tex|standard/main.pdf|standard/kicho.conf|standard/manifest.json)
                kicho_error "submission dependency conflicts with generated output: '$relative'. Rename the dependency before submission."
                return 1 ;;
        esac
    done
    for file in "${KICHO_DEPENDENCY_FILES[@]}"; do
        relative="${file#"$root/"}"
        [[ "$relative" != "$KICHO_MAIN" ]] || continue
        if [[ "$mode" == arxiv ]]; then
            case "$relative" in
                *.[bB][iI][bB]|*.kicho-backup|.latexmkrc|arxiv-metadata.txt|manifest.json) continue ;;
            esac
            [[ "$relative" != "$pdf" ]] || continue
        fi
        if ! kicho_prepare_dependency_destination "$destination" "$relative" ||
            ! cp "$file" "$destination/$relative"; then
            kicho_error "could not preserve dependency: '$relative'."
            return 1
        fi
    done
}

# 0: known newer input; 1: no newer input; 2: dependency inspection failed.
kicho_inputs_newer_than() {
    if [[ "${2:-}" == scanned ]]; then
        kicho_dependencies_from_scan || return 2
    else
        kicho_dependencies_collect quiet || return 2
    fi
    kicho_known_inputs_newer_than "$1"
}

# Export callers have already collected the exact inputs they copied.
kicho_known_inputs_newer_than() {
    local output="$1" root file inputs=()
    root="$(pwd -P)"
    KICHO_NEWER_INPUT=''
    for file in "$KICHO_MAIN" .latexmkrc kicho.conf "${KICHO_DEPENDENCY_FILES[@]}"; do
        [[ ! -f "$file" ]] || inputs+=("$file")
    done
    ((${#inputs[@]})) || return 1
    # Bash 3.2's -nt only compares whole seconds. Compare all paths in one
    # find call so a quick edit after a build is visible at filesystem precision.
    KICHO_NEWER_INPUT="$(find "${inputs[@]}" -maxdepth 0 -newer "$output" -print -quit)" || return 2
    KICHO_NEWER_INPUT="${KICHO_NEWER_INPUT#"$root/"}"
    [[ -n "$KICHO_NEWER_INPUT" ]]
}

kicho_submit_warn_stale_output() {
    local output="$1"
    [[ -f "$output" ]] || return 0
    if kicho_known_inputs_newer_than "$output"; then
        printf "Warning: '%s' may be stale; '%s' is newer. Run 'kicho submit --build' to refresh outputs.\n" \
            "$output" "$KICHO_NEWER_INPUT" >&2
    elif [[ $? == 2 ]]; then
        kicho_error "could not inspect dependencies for '$output'."
        return 1
    fi
    return 0
}
