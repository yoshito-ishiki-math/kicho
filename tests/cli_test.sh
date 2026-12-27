#!/usr/bin/env bash

set -u

TEST_DIR="$(
    cd -- "$(dirname -- "${BASH_SOURCE[0]}")" &&
    pwd
)"
# shellcheck source=test_helper.sh
source "$TEST_DIR/test_helper.sh"

test_root="$(mktemp -d "${TMPDIR:-/tmp}/kicho-cli-test.XXXXXX")" || exit 1
trap 'rm -rf "$test_root"' EXIT HUP INT TERM

run_in "$test_root" "$KICHO" --version
assert_status 0 '--version'
[[ "$(<"$command_stdout")" == 'kicho 0.4.0-alpha.1' ]] || fail 'unexpected --version output'

run_in "$test_root" "$KICHO"
assert_status 0 'empty command'
assert_contains 'Kicho — Workflow manager for LaTeX research projects.' "$command_stdout" 'general help heading'

for command in archive build check clean doctor flatten init paraids split submit; do
    run_in "$test_root" "$KICHO" help "$command"
    assert_status 0 "help $command"
    assert_contains "kicho $command" "$command_stdout" "help $command usage"
done

for command in archive build check clean doctor flatten init paraids split submit; do
    for help_option in -h --help; do
        run_in "$test_root" "$KICHO" "$command" "$help_option"
        assert_status 0 "$command $help_option outside a project"
        assert_contains "kicho $command" "$command_stdout" "$command $help_option usage"
    done
done

run_in "$test_root" "$KICHO" --version unexpected
assert_status 1 '--version with argument'
assert_contains "'--version' does not accept arguments" "$command_stderr" '--version argument error'

run_in "$test_root" "$KICHO" --help unexpected
assert_status 1 '--help with argument'
assert_contains "'--help' does not accept arguments" "$command_stderr" '--help argument error'

run_in "$test_root" "$KICHO" help build unexpected
assert_status 1 'help with extra argument'
assert_contains 'help accepts only one command name' "$command_stderr" 'help argument error'

run_in "$test_root" "$KICHO" missing
assert_status 1 'unknown command'
assert_contains "unknown command 'missing'" "$command_stderr" 'unknown command error'

run_in "$test_root" "$KICHO" 'Invalid!'
assert_status 1 'invalid command name'
assert_contains "invalid command name 'Invalid!'" "$command_stderr" 'invalid command error'

run_in "$test_root" "$KICHO" help missing
assert_status 1 'unknown help command'
assert_contains "unknown command 'missing'" "$command_stderr" 'unknown help command error'

# Exercise discovery with a private installation, including names with dashes.
fixture="$test_root/Test Installation"
mkdir "$fixture" && cp -R "$KICHO_ROOT/bin" "$KICHO_ROOT/lib" "$fixture" || exit 1
commands="$fixture/lib/kicho/commands"
cat > "$commands/extra-cmd.sh" <<'EOF'
kicho_command_extra_cmd() { printf 'extra command\n'; }
kicho_command_extra_cmd_aliases() { printf 'first\nsecond-name\n'; }
EOF
run_in "$fixture" bin/kicho second-name
assert_status 0 'dispatch alias'
assert_contains 'extra command' "$command_stdout"
run_in "$fixture" bin/kicho help first
assert_status 0 'help for alias'
assert_contains 'kicho extra-cmd' "$command_stdout"
run_in "$fixture" bin/kicho check-summary
assert_status 1 'metadata functions are not commands'
printf 'kicho_command_extra_cmd_aliases() { echo submit; }\n' >> "$commands/extra-cmd.sh"
run_in "$fixture" bin/kicho --help
assert_status 1 'reject alias shadowing a command'
assert_contains "command alias 'submit' is already in use" "$command_stderr"
: > "$commands/extra-cmd.sh"
run_in "$fixture" bin/kicho --help
assert_status 1 'missing implementation'
assert_contains "command 'extra-cmd' has no implementation" "$command_stderr"
for option in --version -v version; do
    run_in "$fixture" bin/kicho --main paper.tex "$option"
    assert_status 0 "$option bypasses command loading"
    [[ "$(<"$command_stdout")" == 'kicho 0.4.0-alpha.1' ]] || fail "unexpected $option output"
done

run_in "$test_root" "$KICHO" init
assert_status 1 'init without project'
assert_contains 'project name required' "$command_stderr" 'init missing-project error'
assert_contains "Run 'kicho help init' for usage." "$command_stderr" 'init missing-project help'

run_in "$test_root" "$KICHO" init One Two
assert_status 1 'init with extra argument'
assert_contains 'init accepts exactly one project name' "$command_stderr" 'init extra-argument error'

project="$test_root/Paper With Spaces"
run_in "$test_root" "$KICHO" init "$project"
assert_status 0 'init project with spaces'
assert_contains "Created project: $project" "$command_stdout" 'init success output'
assert_file "$project/main.tex" 'initialized main.tex'
assert_file "$project/.latexmkrc" 'initialized .latexmkrc'
assert_file "$project/.vscode/settings.json" 'initialized VS Code settings'
assert_file "$project/build/.gitkeep" 'initialized build placeholder'
assert_contains '{amsart}' "$project/main.tex" 'default English template'
assert_contains '\usepackage[no-math]{fontspec}' \
    "$project/preamble/packages.tex" 'English template preserves AMS math fonts'
assert_not_contains 'program = lualatex' "$project/main.tex" 'English template magic comment'
assert_contains '"latex-workshop.latex.build.enableMagicComments": false' \
    "$project/.vscode/settings.json" 'English template disables magic comments'
assert_contains '"%DOCFILE_EXT%"' "$project/.vscode/settings.json" \
    'English template uses relative root filename'
assert_contains '"latex-workshop.latex.outDir": "%DIR%/build"' \
    "$project/.vscode/settings.json" 'English template PDF output directory'
assert_contains "ENV{'TEXMFVAR'}" "$project/.latexmkrc" 'English project LuaTeX cache fallback'
assert_not_exists "$project/build/main.pdf" 'init excludes ignored PDF artifact'
assert_not_exists "$project/main.pdf" 'init excludes root PDF'
assert_not_exists "$project/build/main.aux" 'init excludes ignored auxiliary artifact'

run_in "$test_root" "$KICHO" init "$project"
assert_status 1 'init existing destination'
assert_contains 'already exists' "$command_stderr" 'init existing-destination error'

japanese_parent="$test_root/Mobile Documents/com~apple~CloudDocs"
mkdir -p "$japanese_parent"
japanese_project="$japanese_parent/日本語 論文"
run_in "$test_root" "$KICHO" init --template japanese "$japanese_project"
assert_status 0 'init Japanese project'
assert_file "$japanese_project/main.tex" 'Japanese main.tex'
assert_file "$japanese_project/preamble/packages.tex" 'Japanese packages.tex'
assert_file "$japanese_project/preamble/macros.tex" 'Japanese macros.tex'
assert_file "$japanese_project/preamble/theorem.tex" 'Japanese theorem.tex'
assert_file "$japanese_project/.vscode/settings.json" 'Japanese VS Code settings'
assert_file "$japanese_project/sections/introduction.tex" 'Japanese introduction.tex'
assert_file "$japanese_project/build/.gitkeep" 'Japanese build placeholder'
assert_contains '{jlreq}' "$japanese_project/main.tex" 'Japanese document class'
assert_contains 'luatexja-fontspec' "$japanese_project/preamble/packages.tex" 'LuaLaTeX-ja package'
assert_contains 'HaranoAjiMincho' "$japanese_project/preamble/packages.tex" 'Japanese main font'
assert_contains '\newtheorem{theorem}{定理}' "$japanese_project/preamble/theorem.tex" 'Japanese theorem label'
assert_not_contains 'program = lualatex' "$japanese_project/main.tex" 'Japanese template magic comment'
assert_contains '"latex-workshop.latex.build.enableMagicComments": false' \
    "$japanese_project/.vscode/settings.json" 'Japanese template disables magic comments'
assert_contains '"%DOCFILE_EXT%"' "$japanese_project/.vscode/settings.json" \
    'Japanese template uses relative root filename'
assert_contains '"latex-workshop.latex.outDir": "%DIR%/build"' \
    "$japanese_project/.vscode/settings.json" 'Japanese template PDF output directory'
assert_contains "ENV{'TEXMFVAR'}" "$japanese_project/.latexmkrc" 'Japanese project LuaTeX cache fallback'
assert_not_exists "$japanese_project/build/main.pdf" 'Japanese init excludes PDF artifact'
assert_not_exists "$japanese_project/main.pdf" 'Japanese init excludes root PDF'

if command -v python3 >/dev/null 2>&1; then
    if ! python3 -c 'import json, sys; [json.load(open(path, encoding="utf-8")) for path in sys.argv[1:]]' \
        "$project/.vscode/settings.json" \
        "$japanese_project/.vscode/settings.json"; then
        fail 'generated VS Code settings are not valid JSON'
    fi
fi

run_in "$test_root" "$KICHO" init --template unknown "$test_root/UnknownTemplate"
assert_status 1 'init unknown template'
assert_contains "unknown project template 'unknown'" "$command_stderr" 'unknown template error'
assert_not_exists "$test_root/UnknownTemplate" 'unknown template destination'

run_in "$test_root" "$KICHO" init --template ghsps
assert_status 1 'init unknown template without project'
assert_contains "unknown project template 'ghsps'" "$command_stderr" \
    'unknown template takes priority over missing project'

run_in "$test_root" "$KICHO" init --template
assert_status 1 'init missing template value'
assert_contains 'requires a template name' "$command_stderr" 'missing template value error'

for command in build clean archive split flatten submit; do
    run_in "$test_root" "$KICHO" "$command"
    assert_status 1 "$command outside a project"
    assert_contains "'.latexmkrc' not found" "$command_stderr" "$command project requirement"
done

run_in "$test_root" "$KICHO" doctor --help
assert_status 0 'doctor help outside a project'
assert_contains 'The doctor command can be run inside or outside a Kicho project.' "$command_stdout" 'doctor help text'

path_without_latexmk="$test_root/path-without-latexmk"
mkdir -p "$path_without_latexmk"
ln -s "$(command -v bash)" "$path_without_latexmk/bash"
ln -s "$(command -v basename)" "$path_without_latexmk/basename"
ln -s "$(command -v dirname)" "$path_without_latexmk/dirname"

run_in "$project" env \
    PATH="$path_without_latexmk" \
    "$KICHO" build
assert_status 1 'build without latexmk'
assert_contains "'latexmk' is not installed" "$command_stderr" 'missing latexmk error'

fake_bin="$test_root/fake-bin"
latexmk_log="$test_root/latexmk.log"
mkdir -p "$fake_bin"
# The single-quoted strings below are the literal contents of the fake command.
# shellcheck disable=SC2016
{
    printf '#!/usr/bin/env bash\n'
    printf 'printf "%%s\\n" "$*" >> "$KICHO_TEST_LATEXMK_LOG"\n'
    printf 'printf "TEXMFVAR=%%s\\n" "${TEXMFVAR:-}" >> "$KICHO_TEST_LATEXMK_LOG"\n'
    printf 'if [[ "$1" == -C && "${KICHO_TEST_LATEXMK_STATUS:-0}" == 0 ]]; then rm -f build/generated.aux; fi\n'
    printf 'exit "${KICHO_TEST_LATEXMK_STATUS:-0}"\n'
} > "$fake_bin/latexmk"
chmod +x "$fake_bin/latexmk"

run_in "$project" env -u TEXMFVAR \
    PATH="$fake_bin:$PATH" \
    KICHO_TEST_LATEXMK_LOG="$latexmk_log" \
    "$KICHO" build
assert_status 0 'build with latexmk'
assert_contains 'Build completed successfully.' "$command_stdout" 'build success output'
project_logical="$(cd -- "$project" && pwd -L)"
assert_contains "TEXMFVAR=$project_logical/build/texmf-var" "$latexmk_log" 'build project LuaTeX cache fallback'

: > "$latexmk_log"
configured_texmfvar="$test_root/configured-texmfvar"
run_in "$project" env \
    PATH="$fake_bin:$PATH" \
    KICHO_TEST_LATEXMK_LOG="$latexmk_log" \
    TEXMFVAR="$configured_texmfvar" \
    "$KICHO" build
assert_status 0 'build preserves configured TEXMFVAR'
assert_contains "TEXMFVAR=$configured_texmfvar" "$latexmk_log" 'configured TEXMFVAR preservation'

run_in "$project" env \
    PATH="$fake_bin:$PATH" \
    KICHO_TEST_LATEXMK_LOG="$latexmk_log" \
    "$KICHO" build unexpected
assert_status 1 'build with argument'
assert_contains 'build does not accept arguments' "$command_stderr" 'build argument error'

run_in "$project" env \
    PATH="$fake_bin:$PATH" \
    KICHO_TEST_LATEXMK_LOG="$latexmk_log" \
    KICHO_TEST_LATEXMK_STATUS=7 \
    "$KICHO" build
assert_status 7 'failed build preserves latexmk status'
assert_contains 'build failed' "$command_stderr" 'failed build error'

printf 'generated file\n' > "$project/build/generated.aux"
run_in "$project" env \
    PATH="$fake_bin:$PATH" \
    KICHO_TEST_LATEXMK_LOG="$latexmk_log" \
    KICHO_TEST_LATEXMK_STATUS=8 \
    "$KICHO" clean
assert_status 8 'failed clean preserves latexmk status'
assert_file "$project/build/generated.aux" 'failed clean preserves build directory'

run_in "$project" env \
    PATH="$fake_bin:$PATH" \
    KICHO_TEST_LATEXMK_LOG="$latexmk_log" \
    "$KICHO" clean unexpected
assert_status 1 'clean with argument'
assert_contains 'clean does not accept arguments' "$command_stderr" 'clean argument error'

run_in "$project" env \
    PATH="$fake_bin:$PATH" \
    KICHO_TEST_LATEXMK_LOG="$latexmk_log" \
    "$KICHO" clean
assert_status 0 'clean with latexmk'
assert_contains 'Clean completed successfully.' "$command_stdout" 'clean success output'
assert_not_exists "$project/build/generated.aux" 'successful clean removes generated output'
assert_file "$project/build/.gitkeep" 'successful clean retains build placeholder'
assert_not_exists "$project/build/texmf-var" 'successful clean prunes empty cache directory'
assert_contains '-C' "$latexmk_log" 'clean invokes latexmk -C'

for command in flatten submit; do
    run_in "$project" "$KICHO" "$command" unexpected
    assert_status 1 "$command with argument"
    assert_contains "$command does not accept arguments" "$command_stderr" "$command argument error"
done

run_in "$project" "$KICHO" split one.tex two.tex
assert_status 1 'split with extra argument'
assert_contains 'split accepts at most one source file' "$command_stderr" 'split extra-argument error'

run_in "$project" "$KICHO" submit --output
assert_status 1 'submit missing output value'
assert_contains 'requires an output directory' "$command_stderr" 'submit missing output error'

run_in "$project" "$KICHO" submit --output one --output two
assert_status 1 'submit duplicate output option'
assert_contains 'output was specified more than once' "$command_stderr" 'submit duplicate output error'

run_in "$project" "$KICHO" submit --arxiv --arxiv
assert_status 1 'submit duplicate arXiv option'
assert_contains "option '--arxiv' was specified more than once" "$command_stderr" 'submit duplicate arXiv error'

for option in --strip-notes --verify; do
    run_in "$project" "$KICHO" submit "$option"
    assert_status 1 "submit $option without --arxiv"
    assert_contains 'require --arxiv' "$command_stderr" 'arXiv-only option'
    run_in "$project" "$KICHO" submit --arxiv "$option" "$option"
    assert_status 1 "submit duplicate $option"
    assert_contains 'specified more than once' "$command_stderr" 'duplicate arXiv-only option'
done
run_in "$project" "$KICHO" submit --arxiv --verify=unknown
assert_status 1 'unknown verification engine'

run_in "$project" "$KICHO" archive unexpected
assert_status 1 'archive with argument'
assert_contains 'archive does not accept arguments' "$command_stderr" 'archive argument error'

if ((failures > 0)); then
    printf '%d CLI test(s) failed.\n' "$failures" >&2
    exit 1
fi

printf 'CLI tests passed.\n'
