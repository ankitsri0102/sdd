#!/usr/bin/env bash
set -euo pipefail
exec python3 "$(dirname "$0")/../_harness/build.py" implement-spec-conflict
