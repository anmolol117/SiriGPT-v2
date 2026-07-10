"""Code-execution sandbox — the ONE place model-authored (untrusted) code runs. No Docker.

Isolation (spec §6.3), all native macOS:
  - fresh per-run working dir; code + any output confined there
  - no network + writes confined to the run dir, enforced by `sandbox-exec`
  - CPU + address-space limits via `resource`; wall-clock timeout kills the process group
  - minimal env (HOME/TMPDIR point at the run dir so caches stay contained)
Returns stdout, stderr, and the paths of any charts/images produced (surfaced to the UI in Phase 9).
"""
import os
import signal
import site
import subprocess
import sys
import uuid
from pathlib import Path

from langchain_core.tools import tool

from ..config import APP_SUPPORT

CPU_SECONDS = 10
MEM_BYTES = 4 * 1024**3
WALL_SECONDS = 20
IMG_EXT = (".png", ".jpg", ".jpeg", ".svg", ".pdf", ".gif")
_SANDBOX_DIR = APP_SUPPORT / "sandbox"


def _site_packages() -> str:
    """Return the current venv's site-packages path so sandboxed code can import installed libs."""
    paths = site.getsitepackages()
    # Also include the user site-packages if available.
    user = site.getusersitepackages()
    if isinstance(user, str):
        paths.append(user)
    return os.pathsep.join(p for p in paths if os.path.isdir(p))


def _profile(rundir: str) -> str:
    # allow everything, then remove network and all writes except the run dir (+ /dev for /dev/null).
    return ("(version 1)(allow default)(deny network*)(deny file-write*)"
            f'(allow file-write* (subpath "{rundir}"))(allow file-write* (subpath "/dev"))')


def _limits():
    os.setsid()  # own process group, so a timeout can kill children too
    import resource
    resource.setrlimit(resource.RLIMIT_CPU, (CPU_SECONDS, CPU_SECONDS))
    try:
        resource.setrlimit(resource.RLIMIT_AS, (MEM_BYTES, MEM_BYTES))
    except (ValueError, OSError):
        pass  # some hosts reject an AS cap; network + timeout are the primary guards


def run_python(code: str) -> str:
    rundir = _SANDBOX_DIR / uuid.uuid4().hex
    rundir.mkdir(parents=True, exist_ok=True)
    script_file = rundir / "main.py"
    script_file.write_text(code)
    env = {"PATH": "/usr/bin:/bin:/usr/local/bin", "HOME": str(rundir), "TMPDIR": str(rundir),
           "MPLBACKEND": "Agg", "PYTHONDONTWRITEBYTECODE": "1"}
    # Include venv site-packages so imports like pandas, matplotlib, numpy work.
    sp = _site_packages()
    if sp:
        env["PYTHONPATH"] = sp
    # Dev: sys.executable is a real python → run the script directly.
    # Packaged .app: sys.executable is the app stub → re-invoke it with SIRI_RUN_SCRIPT (handled in __main__).
    if Path(sys.executable).name.lower().startswith("python"):
        py_cmd = [sys.executable, "main.py"]
    else:
        py_cmd = [sys.executable]
        env["SIRI_RUN_SCRIPT"] = str(script_file.resolve())
    cmd = ["sandbox-exec", "-p", _profile(str(rundir.resolve())), *py_cmd]

    p = subprocess.Popen(cmd, cwd=rundir, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, preexec_fn=_limits)
    try:
        out, err = p.communicate(timeout=WALL_SECONDS)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        p.communicate()
        return f"error: execution timed out after {WALL_SECONDS}s"

    # Detect produced charts/images, skipping the script file itself.
    charts = [str(f) for f in rundir.iterdir()
              if f.suffix.lower() in IMG_EXT and f.name != "main.py"]
    result = (out or "").strip()
    if err.strip():
        result += f"\n[stderr]\n{err.strip()}"
    for c in sorted(charts):
        result += f"\n[chart] {c}"
    return result.strip() or "(no output)"


@tool
def python_sandbox(code: str) -> str:
    """Run Python in a restricted sandbox (no network; fresh temp dir; time/memory limits).
    Use for math, data analysis, and charts. Available packages: matplotlib, pandas, numpy,
    plus the standard library (math, json, csv, re, collections, itertools, etc.).
    Do NOT try to pip-install anything — it will fail.
    Save charts with plt.savefig('chart.png'); the UI will automatically display the chart.
    DO NOT output markdown image links or mention the chart's file path in your text response.
    Print results you want to report back."""
    return run_python(code)


SANDBOX_TOOLS = [python_sandbox]
