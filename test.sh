#!/usr/bin/env bash
# The test suite. Fake data only, in temporary folders:
#
#   ./test.sh                       everything
#   ./test.sh tests.test_store      one module (or class, or test)
#
# Postit has no tests on purpose. This has them because a mistake here can leak or
# lose passwords. Standard library unittest, so nothing is added to pyproject.toml.
set -euo pipefail
cd "$(dirname "$0")"
unset VIRTUAL_ENV

if [ $# -gt 0 ]; then
  exec uv run python -W error::ResourceWarning -m unittest "$@"
fi
exec uv run python -W error::ResourceWarning -m unittest discover -s tests -t .
