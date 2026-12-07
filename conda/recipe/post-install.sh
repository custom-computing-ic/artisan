#!/usr/bin/env bash
set -euo pipefail
if [[ $# -ne 1 ]]; then
    echo "Usage: $0 <conda environment prefix>" >&2
    exit 1
fi
prefix=$1

# Use the base conda install (set by conda's shell setup), not a 'conda' found on
# PATH: an active environment with its own conda (e.g. conda-build) would list and
# create environments inside itself.
conda_exe=${CONDA_EXE:-conda}
if [[ "$prefix" != /* ]]; then
    prefix=$("$conda_exe" env list | awk -v name="$prefix" '$1 == name {print $NF; exit}')
fi
if [[ ! -d "$prefix/conda-meta" ]]; then
    echo "Conda environment not found: $1" >&2
    exit 1
fi
recipe=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
mkdir -p "$prefix/etc/conda/activate.d" "$prefix/etc/conda/deactivate.d"
cp "$recipe/script/activate.sh" "$prefix/etc/conda/activate.d/artisan.sh"
cp "$recipe/script/deactivate.sh" "$prefix/etc/conda/deactivate.d/artisan.sh"
echo "Activate the environment again to apply Artisan settings."
