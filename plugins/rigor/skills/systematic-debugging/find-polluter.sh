#!/usr/bin/env bash
# find-polluter.sh: find which test file creates an unwanted file or directory.
#
# Runs the matching test files one at a time, in sorted order (a linear scan,
# not a bisection), and stops at the first file after which the artefact exists.
#
# Usage:   bash ./find-polluter.sh <artefact-path> '<test-glob>'
# Example: bash ./find-polluter.sh '.git' 'src/**/*.test.ts'
#
# <artefact-path> is relative to the current directory. Quote the glob so the
# shell does not expand it. Run from the project root.
#
# Precondition: delete the artefact before running. If it already exists the
# script stops without running any test (exit 2), because the scan could not
# tell which file creates it.
#
# The test command defaults to `npm test`; override it with the environment
# variable FIND_POLLUTER_TEST_CMD (split on spaces; the test file path is
# appended as one argument), for example:
#   FIND_POLLUTER_TEST_CMD='npx vitest run' bash ./find-polluter.sh '.git' 'src/**/*.test.ts'
#
# Exit status:
#   0  no polluter found
#   1  polluter found, or wrong usage
#   2  the artefact existed before the run, or no test file matched the glob

set -eu

if [ "$#" -ne 2 ]; then
  echo "Usage:   $0 <artefact-path> '<test-glob>'" >&2
  echo "Example: $0 '.git' 'src/**/*.test.ts'" >&2
  exit 1
fi

artefact=$1
pattern=${2#./}
# find -path cannot make '**/' match zero directories, so also try the pattern
# with every '**/' removed: that finds files directly under the base folder.
flat_pattern=${pattern//\*\*\//}

read -r -a test_cmd <<< "${FIND_POLLUTER_TEST_CMD:-npm test}"
if [ "${#test_cmd[@]}" -eq 0 ]; then
  echo "Error: FIND_POLLUTER_TEST_CMD is set but empty." >&2
  exit 1
fi

echo "Searching for the test that creates: $artefact"
echo "Test pattern: $pattern"
echo "Test command: ${test_cmd[*]} <file>"
echo

if [ -e "$artefact" ] || [ -L "$artefact" ]; then
  echo "Error: '$artefact' already exists before any test has run." >&2
  echo "Delete it and run again; otherwise the polluter cannot be identified." >&2
  exit 2
fi

files=()
while IFS= read -r -d '' f; do
  files+=("$f")
done < <(find . -type f \( -path "./$pattern" -o -path "./$flat_pattern" \) -print0 | sort -z -u)

total=${#files[@]}
echo "Found $total test file(s)."
if [ "$total" -eq 0 ]; then
  echo "Error: no test file matched './$pattern'. Check the glob and the current directory." >&2
  exit 2
fi
echo

i=0
for file in "${files[@]}"; do
  i=$((i + 1))
  echo "[$i/$total] Running: $file"
  "${test_cmd[@]}" "$file" < /dev/null > /dev/null 2>&1 || true

  if [ -e "$artefact" ] || [ -L "$artefact" ]; then
    echo
    echo "POLLUTER FOUND"
    echo "  Test file: $file"
    echo "  Created:   $artefact"
    echo
    ls -la "$artefact"
    echo
    echo "Next steps:"
    echo "  ${test_cmd[*]} '$file'    # run only this test"
    echo "  cat '$file'               # read the test"
    exit 1
  fi
done

echo
echo "No polluter found: none of the $total test file(s) created '$artefact' when run alone."
exit 0
