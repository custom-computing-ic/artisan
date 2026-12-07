#!/usr/bin/env bash
set -euo pipefail

if (( $# > 1 )); then
    echo "Usage: $0 [environment-name]" >&2
    exit 1
fi

# Use the base conda install (set by conda's shell setup), not a 'conda' found on
# PATH: an active environment with its own conda (e.g. conda-build) would list and
# create environments inside itself.
conda_exe=${CONDA_EXE:-conda}

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$root"
default_name=$(awk '/^name:[[:space:]]*/ {print $2; exit}' environment.yml)
env_name=${1:-$default_name}
if [[ -z "$env_name" || "$env_name" == base || "$env_name" == */* ]]; then
    echo "Invalid environment name: '$env_name'" >&2
    exit 1
fi
if [[ "${CONDA_DEFAULT_ENV:-}" == "$env_name" || "${CONDA_DEFAULT_ENV:-}" == */"$env_name" ]]; then
    echo "Deactivate the '$env_name' environment before recreating it." >&2
    exit 1
fi

env_list=$("$conda_exe" env list)
if awk -v name="$env_name" '$1 == name { found=1 } END { exit !found }' <<< "$env_list"; then
    echo "Removing existing environment '$env_name'."
    "$conda_exe" env remove -n "$env_name" -y
fi

"$conda_exe" env create -f environment.yml -n "$env_name"
if [[ -f conda/recipe/post-install.sh ]]; then
    bash conda/recipe/post-install.sh "$env_name"
fi

echo "Activate the environment with: conda activate $env_name"
