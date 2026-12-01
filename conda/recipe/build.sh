#!/bin/bash
set -euo pipefail
python -m pip install --no-build-isolation --no-deps . -vv
mkdir -p "$PREFIX/etc/conda/activate.d" "$PREFIX/etc/conda/deactivate.d"
cp "$RECIPE_DIR/script/activate.sh" "$PREFIX/etc/conda/activate.d/artisan.sh"
cp "$RECIPE_DIR/script/deactivate.sh" "$PREFIX/etc/conda/deactivate.d/artisan.sh"
