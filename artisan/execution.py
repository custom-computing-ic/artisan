"""Running a clone's build and reading its trace."""
import json
import os
import shlex
import subprocess
import sys
import threading

TRACE_ENV = "ARTISAN_TRACE"


class ExecResult:
    """Outcome of Ast.exec().

    returncode: the command's exit status.
    output:     everything the command printed (stdout and stderr, interleaved).
    trace:      the events the program recorded with artisan::trace(...), as a list of
                dicts, in order. A line cut short by a crash is ignored.
    """

    def __init__(self, returncode, output, trace):
        self.returncode = returncode
        self.output = output
        self.trace = trace

    @property
    def ok(self):
        return self.returncode == 0

    def __repr__(self):
        return f"<ExecResult returncode={self.returncode} trace={len(self.trace)} event(s)>"


def read_trace(path):
    events = []
    if not os.path.isfile(path):
        return events
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue    # e.g. the last line, if the program crashed while writing it
    return events


def run(cmd, *, cwd, env, trace_path, echo=True, timeout=None):
    if isinstance(cmd, str):
        cmd = shlex.split(cmd)
    if os.path.exists(trace_path):
        os.remove(trace_path)
    os.makedirs(os.path.dirname(trace_path), exist_ok=True)

    _env = os.environ.copy()
    _env.update(env)
    _env[TRACE_ENV] = trace_path

    proc = subprocess.Popen(cmd, cwd=cwd, env=_env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, errors="replace")
    timed_out = threading.Event()

    def kill():
        timed_out.set()
        proc.kill()

    timer = threading.Timer(timeout, kill) if timeout else None
    if timer:
        timer.start()
    lines = []
    try:
        for line in proc.stdout:
            lines.append(line)
            if echo:
                sys.stdout.write(line)
                sys.stdout.flush()
        returncode = proc.wait()
    finally:
        if timer:
            timer.cancel()
        proc.stdout.close()

    if timed_out.is_set():
        raise subprocess.TimeoutExpired(cmd, timeout, output="".join(lines))
    return ExecResult(returncode, "".join(lines), read_trace(trace_path))
