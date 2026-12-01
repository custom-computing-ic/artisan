#!/usr/bin/env python3
"""Run each Python example in a separate temporary copy of its directory."""

import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile

import yaml


def load_filters(path):
    with path.open(encoding="utf-8") as config_file:
        config = yaml.safe_load(config_file) or {}
    if not isinstance(config, dict) or not isinstance(config.get("filter", {}), dict):
        raise ValueError("configuration and filter must be mappings")
    filters = config.get("filter", {})
    include = filters.get("include", ["*"])
    exclude = filters.get("exclude", [])
    for key, patterns in (("include", include), ("exclude", exclude)):
        if not isinstance(patterns, list) or not all(isinstance(pattern, str) for pattern in patterns):
            raise ValueError(f"filter.{key} must be a list of strings")
    return include, exclude


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=float, default=30, help="seconds per example (default: 30)")
    root = Path(__file__).resolve().parent
    parser.add_argument("--config", type=Path, default=root / "examples.yml", help="YAML filter configuration")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")

    try:
        include, exclude = load_filters(args.config)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        parser.error(f"cannot load filters: {exc}")
    scripts = []
    for path in sorted(root.rglob("*.py")):
        if path.parent == root:
            continue
        name = path.relative_to(root).with_suffix("").as_posix()
        if any(fnmatchcase(name, pattern) for pattern in include) and not any(
            fnmatchcase(name, pattern) for pattern in exclude
        ):
            scripts.append(path)
    failures = 0
    for script in scripts:
        name = script.relative_to(root)
        with tempfile.TemporaryDirectory(prefix="artisan-example-") as temp:
            project = Path(temp) / "project"
            shutil.copytree(script.parent, project, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            print(f"Running {name} ...", flush=True)
            process = subprocess.Popen(
                [sys.executable, "-u", script.name], cwd=project,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            try:
                output, _ = process.communicate(timeout=args.timeout)
                failed = process.returncode != 0
                reason = f"exit {process.returncode}" if failed else ""
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                output, _ = process.communicate()
                failed = True
                reason = f"timed out after {args.timeout:g}s"
            except BaseException:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
                raise

            if failed:
                failures += 1
                print(f"FAIL {name} ({reason})", flush=True)
                print(output.decode("utf-8", errors="replace"), end="\n", flush=True)
            else:
                print(f"PASS {name}", flush=True)

    print(f"\n{len(scripts) - failures} passed, {failures} failed, {len(scripts)} total")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
