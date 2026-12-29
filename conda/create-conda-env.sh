#!/usr/bin/env bash
set -euo pipefail

if (( $# > 1 )); then
    echo "Usage: $0 [environment-name]" >&2
    exit 1
fi

# CONDA_EXE normally points to the installation that initialized the shell,
# even when an environment has its own conda on PATH. An explicit prefix is
# available for shells where that installation cannot be identified safely.
if [[ -n "${BASE_CONDA_PREFIX:-}" ]]; then
    candidate="$BASE_CONDA_PREFIX/bin/conda"
else
    candidate=${CONDA_EXE:-$(command -v conda || true)}
fi
if [[ -z "$candidate" || ! -x "$candidate" ]]; then
    echo "Cannot find Conda. Initialize Conda or set BASE_CONDA_PREFIX to its base installation." >&2
    exit 1
fi
actual_base=$("$candidate" info --base)
if [[ ! -d "$actual_base" || ! -x "$actual_base/bin/conda" ]]; then
    echo "Cannot find the base Conda installation reported by $candidate." >&2
    exit 1
fi
actual_base=$(cd "$actual_base" && pwd -P)
if [[ -n "${BASE_CONDA_PREFIX:-}" && "$(cd "$BASE_CONDA_PREFIX" && pwd -P)" != "$actual_base" ]]; then
    echo "BASE_CONDA_PREFIX is not a base Conda installation: $BASE_CONDA_PREFIX." >&2
    exit 1
fi
# A conda executable installed inside the currently active environment can
# mistake that environment for its root. Refuse rather than create inside it.
if [[ -n "${CONDA_PREFIX:-}" && -d "$CONDA_PREFIX" && "$(cd "$CONDA_PREFIX" && pwd -P)" == "$actual_base" && "${CONDA_DEFAULT_ENV:-}" != base ]]; then
    echo "Conda reports the active environment as its base; set BASE_CONDA_PREFIX to the actual base installation." >&2
    exit 1
fi
conda_exe="$actual_base/bin/conda"

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$root"
default_name=$(awk '/^name:[[:space:]]*/ {print $2; exit}' environment.yml)
env_name=${1:-$default_name}
if [[ -z "$env_name" || "$env_name" == base || "$env_name" == . || "$env_name" == .. || "$env_name" == */* ]]; then
    echo "Invalid environment name: '$env_name'" >&2
    exit 1
fi
if [[ "${CONDA_DEFAULT_ENV:-}" == "$env_name" || "${CONDA_DEFAULT_ENV:-}" == */"$env_name" ]]; then
    echo "Deactivate the '$env_name' environment before recreating it." >&2
    exit 1
fi

# Specify the destination explicitly: Conda's envs_dirs configuration and an
# active build environment must not redirect creation to another installation.
env_prefix="$actual_base/envs/$env_name"
if [[ -e "$env_prefix" ]]; then
    echo "Removing existing environment '$env_prefix'."
    "$conda_exe" env remove -p "$env_prefix" -y
fi

"$conda_exe" env create -f environment.yml -p "$env_prefix"
if [[ -f conda/recipe/post-install.sh ]]; then
    bash conda/recipe/post-install.sh "$env_prefix"
fi

echo "Activate the environment with: conda activate $env_prefix"
