#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
if [[ "${CONDA_DEFAULT_ENV:-}" != "conda-build" ]]; then
    echo "[x] error: please activate the 'conda-build' environment" >&2
    exit 1
fi
if (( $# > 1 )) || { (( $# == 1 )) && [[ "$1" != "--build-only" ]]; }; then
    echo "[x] usage: $0 [--build-only]" >&2
    exit 1
fi
# Avoid failures fetching sharded channel metadata; allow an explicit override.
export CONDA_REPODATA_USE_SHARDS="${CONDA_REPODATA_USE_SHARDS:-false}"
conda build --package-format 2 --no-anaconda-upload -c ckiddo74 -c conda-forge conda/recipe/
PACKAGE=$(conda build --output --package-format 2 -c ckiddo74 -c conda-forge conda/recipe/ | tail -n 1)
if [[ ! -f "$PACKAGE" ]]; then
    echo "[x] error: package not found: $PACKAGE" >&2
    exit 1
fi
if [[ "${1:-}" == "--build-only" ]]; then
    echo "[i] built $PACKAGE"
else
    echo "[i] uploading $PACKAGE"
    anaconda upload --force "$PACKAGE"
fi
