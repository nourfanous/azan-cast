#!/bin/bash
# Runs before every shell command Claude uses. If the command opens a pull request,
# all tests must pass first. Exit code 2 blocks the command and tells Claude why.
input="$(cat)"
opens_pr='("command": *"|[;&|(] *|\\n *)([A-Za-z_]+=[^ ]* +)*gh( +-[^ ]+ +[^ ]+)* +pr +(create|new)'
grep -qE "$opens_pr" <<<"$input" || exit 0

block() { echo "Pull request blocked: $1" >&2; exit 2; }
cd "$(git rev-parse --show-toplevel)" || block "could not find the repo."
# Otherwise the tests could pass on changes that are missing from the pull request.
[ -z "$(git status --porcelain)" ] || block "commit or remove these changes first, as a separate command:
$(git status --short)"
result="$(python3 -m unittest discover -s tests 2>&1)" || block "the tests failed.
$(tail -n 60 <<<"$result")"
