#!/usr/bin/env bash

set -u

TEST_DIR="$(
    cd -- "$(dirname -- "${BASH_SOURCE[0]}")" &&
    pwd
)"
KICHO_ROOT="$(
    cd -- "$TEST_DIR/.." &&
    pwd
)"
KICHO_TEST_BASH="${KICHO_TEST_BASH:-bash}"

# Fake tools in the suite must not replace the user's cached versions.
KICHO_CACHE_DIR="$(mktemp -d "${TMPDIR:-/tmp}/kicho-test-cache.XXXXXX")" || exit 1
export KICHO_CACHE_DIR
trap 'rm -rf "$KICHO_CACHE_DIR"' EXIT HUP INT TERM

status=0

if ! command -v shellcheck >/dev/null 2>&1; then
    printf 'ShellCheck is required to run the test suite.\n' >&2
    status=1
elif ! shellcheck -x -P "$TEST_DIR" \
    "$KICHO_ROOT/bin/kicho" \
    "$KICHO_ROOT/lib/kicho/"*.sh \
    "$KICHO_ROOT/lib/kicho/commands/"*.sh \
    "$TEST_DIR/"*_test.sh \
    "$TEST_DIR/run.sh"; then
    status=1
fi

for source_file in \
    "$KICHO_ROOT/bin/kicho" \
    "$KICHO_ROOT/lib/kicho/"*.sh \
    "$KICHO_ROOT/lib/kicho/commands/"*.sh \
    "$TEST_DIR/"*.sh; do
    if ! "$KICHO_TEST_BASH" -n "$source_file"; then
        status=1
    fi
done

for test_file in \
    "$TEST_DIR/cli_test.sh" \
    "$TEST_DIR/doctor_test.sh" \
    "$TEST_DIR/check_test.sh" \
    "$TEST_DIR/archive_test.sh" \
    "$TEST_DIR/workflow_test.sh"; do
    if ! "$KICHO_TEST_BASH" "$test_file"; then
        status=1
    fi
done

for test_file in "$TEST_DIR/paraids_test.py" "$TEST_DIR/proofread_test.py" \
    "$TEST_DIR/export_test.py" "$TEST_DIR/manuscript_test.py"; do
    if ! python3 "$test_file"; then
        status=1
    fi
done

if ((status != 0)); then
    printf 'Test suite failed.\n' >&2
    exit "$status"
fi

printf 'All tests passed.\n'
