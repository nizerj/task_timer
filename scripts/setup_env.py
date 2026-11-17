#!/usr/bin/env python3
"""Create (or update) the project's virtual environment and install everything.

Standard library only, so it runs with any system Python >= 3.9. Normally
called through ./setup.sh (Linux/macOS) or setup.bat (Windows).

Where packages come from (first match wins):
  1. --wheelhouse DIR, or a ./wheelhouse folder   -> fully offline (see prepare_offline_install.sh)
  2. --index-url URL                              -> e.g. a PyPI mirror
  3. pip's own configuration: PIP_INDEX_URL, pip.conf / pip.ini
     (so a machine already configured for a mirror needs nothing extra)

Linux needs a GUI backend for the desktop window. GTK needs system packages,
so Qt is installed from PyPI instead and *tested* by opening a hidden window.
Qt 5 is tried first on x86_64 because Qt >= 6.5 additionally needs the
system library libxcb-cursor0. If no backend works, the app still runs in
browser mode (python3 main.py falls back automatically).
"""

import argparse
import configparser
import hashlib
import html.parser
import os
import platform
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

MIN_PYTHON = (3, 9)
PROJECT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_VENV = PROJECT_DIR / ".venv"
REQUIREMENTS = PROJECT_DIR / "requirements.txt"
MARKER_NAME = ".tasktimer-setup"

# pip requirement + packages to remove if that backend turns out not to work
BACKENDS = {
    "qt5": (["pywebview[qt5]"], ["PyQt5", "PyQt5-Qt5", "PyQt5-sip", "PyQtWebEngine", "PyQtWebEngine-Qt5"]),
    "qt6": (["pywebview[qt]"], ["PyQt6", "PyQt6-Qt6", "PyQt6-sip", "PyQt6-WebEngine", "PyQt6-WebEngine-Qt6"]),
}


# --------------------------------------------------------------------- output

def say(msg: str = "") -> None:
    print(msg, flush=True)


def step(msg: str) -> None:
    say(f"\n==> {msg}")


def fail(msg: str) -> "None":
    say(f"\nERROR: {msg}")
    sys.exit(1)


# ---------------------------------------------------------------------- paths

def venv_python(venv: Path) -> Path:
    if os.name == "nt":
        return venv / "Scripts" / "python.exe"
    return venv / "bin" / "python"


def run(cmd, **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run([str(c) for c in cmd], **kwargs)


def python_works(py: Path) -> bool:
    return py.exists() and run([py, "-c", "import sys"], capture_output=True).returncode == 0


def has_pip(py: Path) -> bool:
    return run([py, "-m", "pip", "--version"], capture_output=True).returncode == 0


# ------------------------------------------------------------ pip config/index

def pip_config_files():
    files = []
    if os.environ.get("PIP_CONFIG_FILE"):
        files.append(Path(os.environ["PIP_CONFIG_FILE"]))
    if os.name == "nt":
        files += [Path(os.environ.get("PROGRAMDATA", "C:/ProgramData")) / "pip" / "pip.ini",
                  Path(os.environ.get("APPDATA", "")) / "pip" / "pip.ini",
                  Path.home() / "pip" / "pip.ini"]
    else:
        xdg_dirs = os.environ.get("XDG_CONFIG_DIRS", "/etc/xdg").split(":")
        files += [Path(d) / "pip" / "pip.conf" for d in xdg_dirs]
        files += [Path("/etc/pip.conf"), Path.home() / ".pip" / "pip.conf",
                  Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "pip" / "pip.conf"]
    return files


def pip_setting(key: str):
    """Value of a pip setting from env or config files (later files win, like pip)."""
    env = os.environ.get("PIP_" + key.upper().replace("-", "_"))
    if env:
        return env
    value = None
    for f in pip_config_files():
        if f.is_file():
            cp = configparser.ConfigParser()
            try:
                cp.read(f, encoding="utf-8")
            except configparser.Error:
                continue
            for section in ("global", "install", "download"):
                if cp.has_option(section, key):
                    value = cp.get(section, key)
    return value


def describe_index(args) -> str:
    if args.wheelhouse:
        return f"local wheelhouse {args.wheelhouse} (offline)"
    if args.index_url:
        return f"{args.index_url} (--index-url)"
    configured = pip_setting("index-url")
    if configured:
        return f"{configured} (pip configuration)"
    return "https://pypi.org/simple (pip default; set PIP_INDEX_URL or pip.conf to use a mirror)"


def pip_source_args(args):
    if args.wheelhouse:
        return ["--no-index", "--find-links", str(args.wheelhouse)]
    if args.index_url:
        return ["--index-url", args.index_url]
    return []


# ----------------------------------------------------------- pip bootstrapping

class _LinkParser(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            a = dict(attrs)
            if a.get("href"):
                self.links.append((a["href"], a.get("data-requires-python") or ""))


def _version_tuple(v: str):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


def _python_ok(requires: str) -> bool:
    """Good-enough check of data-requires-python like '>=3.9' (html-escaped)."""
    cur = sys.version_info[:2]
    for spec in requires.replace("&gt;", ">").replace("&lt;", "<").split(","):
        m = re.match(r"\s*(>=|>|<=|<|==|!=)\s*([\d.]+)", spec)
        if not m:
            continue
        op, ver = m.group(1), _version_tuple(m.group(2))[:2]
        if not {">=": cur >= ver, ">": cur > ver, "<=": cur <= ver, "<": cur < ver,
                "==": cur == ver, "!=": cur != ver}[op]:
            return False
    return True


def _open_url(url: str):
    parts = urllib.parse.urlsplit(url)
    headers = {"User-Agent": "tasktimer-setup"}
    if parts.username:  # credentials embedded in the mirror URL
        import base64
        creds = f"{urllib.parse.unquote(parts.username)}:{urllib.parse.unquote(parts.password or '')}"
        headers["Authorization"] = "Basic " + base64.b64encode(creds.encode()).decode()
        netloc = parts.hostname + (f":{parts.port}" if parts.port else "")
        url = urllib.parse.urlunsplit(parts._replace(netloc=netloc))
    cafile = pip_setting("cert")
    context = ssl.create_default_context(cafile=cafile) if cafile and os.path.exists(cafile) else None
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60, context=context)


def download_pip_wheel(index_url: str, dest: Path) -> Path:
    """Fetch the newest compatible pip wheel from a PEP 503 'simple' index."""
    page_url = index_url.rstrip("/") + "/pip/"
    with _open_url(page_url) as resp:
        parser = _LinkParser()
        parser.feed(resp.read().decode("utf-8", "replace"))
    candidates = []
    for href, requires in parser.links:
        name = urllib.parse.unquote(urllib.parse.urlsplit(href).path.rsplit("/", 1)[-1])
        m = re.match(r"pip-([\d.]+)-py3-none-any\.whl$", name)
        if m and _python_ok(requires):
            candidates.append((_version_tuple(m.group(1)), name, urllib.parse.urljoin(page_url, href)))
    if not candidates:
        raise RuntimeError(f"no pip wheel found at {page_url}")
    _, name, url = max(candidates)
    target = dest / name
    with _open_url(url) as resp:
        data = resp.read()
    expected = urllib.parse.urlsplit(url).fragment
    if expected.startswith("sha256=") and hashlib.sha256(data).hexdigest() != expected[7:]:
        raise RuntimeError(f"checksum mismatch for {name}")
    target.write_bytes(data)
    return target


def bootstrap_pip(py: Path, args) -> None:
    """Install pip into a venv created with --without-pip (no ensurepip available)."""
    tmp = Path(tempfile.mkdtemp(prefix="tasktimer-pip-"))
    try:
        wheel = None
        if args.wheelhouse:
            found = sorted(Path(args.wheelhouse).glob("pip-*.whl"))
            wheel = found[-1] if found else None
        if wheel is None and has_pip(Path(sys.executable)):
            say("    downloading pip with the system pip ...")
            r = run([sys.executable, "-m", "pip", "download", "--disable-pip-version-check", "--no-deps", "--dest", tmp, *pip_source_args(args), "pip"])
            found = sorted(tmp.glob("pip-*.whl"))
            wheel = found[-1] if r.returncode == 0 and found else None
        if wheel is None:
            index = args.index_url or pip_setting("index-url") or "https://pypi.org/simple"
            say(f"    downloading pip from {index} ...")
            wheel = download_pip_wheel(index, tmp)
        say(f"    installing {wheel.name} into the virtual environment ...")
        # A pip wheel can run itself: python pip-X.whl/pip install pip-X.whl
        r = run([py, str(wheel / "pip"), "install", "--no-index", "--no-deps", str(wheel)])
        if r.returncode != 0 or not has_pip(py):
            raise RuntimeError("pip installation failed")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ----------------------------------------------------------------------- venv

def create_venv(venv: Path, args) -> Path:
    py = venv_python(venv)
    if args.recreate and venv.exists():
        step(f"Removing old virtual environment {venv}")
        shutil.rmtree(venv)
    if python_works(py) and has_pip(py):
        step(f"Using existing virtual environment {venv}")
        return py

    step(f"Creating virtual environment {venv}")
    r = run([sys.executable, "-m", "venv", venv], capture_output=True, text=True)
    if r.returncode != 0 or not has_pip(py):
        # Typical on Debian/Ubuntu without the python3-venv package: ensurepip is missing.
        say("    'python -m venv' could not install pip (ensurepip missing?); working around it ...")
        shutil.rmtree(venv, ignore_errors=True)
        r2 = run([sys.executable, "-m", "venv", "--without-pip", venv], capture_output=True, text=True)
        if r2.returncode != 0:
            fail("could not create the virtual environment:\n" + (r.stderr or r2.stderr))
        try:
            bootstrap_pip(py, args)
        except Exception as exc:
            fail(f"could not install pip into the virtual environment: {exc}\n"
                 "Give a PyPI mirror with --index-url URL (or PIP_INDEX_URL), or put a pip wheel in ./wheelhouse.")
    return py


def pip_install(py: Path, args, *packages: str, quiet_fail: bool = False) -> bool:
    cmd = [py, "-m", "pip", "install", "--disable-pip-version-check", *pip_source_args(args), *packages]
    r = run(cmd, capture_output=quiet_fail, text=True)
    return r.returncode == 0


# -------------------------------------------------------------- GUI backend

def has_display() -> bool:
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def probe(py: Path):
    """Test the window (same settings the app uses). Returns (ok, detail)."""
    try:
        r = run([py, "-m", "tasktimer.gui.diagnose", "--check"], capture_output=True, text=True,
                cwd=PROJECT_DIR, timeout=600)
    except subprocess.TimeoutExpired:
        return False, "the window test did not finish within 10 minutes"
    if r.returncode == 0 and "WINDOW_OK" in r.stdout:
        return True, r.stdout.strip().splitlines()[-1].replace("WINDOW_OK ", "settings: ")
    detail = [l.split("-> FAILED:", 1)[1].strip() for l in r.stdout.splitlines() if "-> FAILED:" in l]
    return False, "; ".join(detail) or (r.stderr.strip().splitlines() or [f"exit code {r.returncode}"])[-1]


def backend_candidates(choice: str):
    if choice in BACKENDS:
        return [choice]
    if platform.machine().lower() in ("x86_64", "amd64"):
        return ["qt5", "qt6"]
    return ["qt6", "qt5"]  # Qt 5 WebEngine wheels are x86_64-only


def uninstall_backends(py: Path, except_name: str = "") -> None:
    """Remove other Qt bindings: with several installed, QtPy would pick PyQt5
    regardless of which one was just installed and tested."""
    packages = [p for name, (_, pkgs) in BACKENDS.items() if name != except_name for p in pkgs]
    run([py, "-m", "pip", "uninstall", "-y", "-q", *packages], capture_output=True)


def setup_backend(py: Path, args) -> str:
    """Returns a one-line description of how the UI will be shown."""
    if args.backend == "none":
        if sys.platform.startswith("linux"):
            uninstall_backends(py)
        return "browser mode (no window backend installed, --backend none)"
    if sys.platform == "win32":
        return "native window (Edge WebView2)"
    if sys.platform == "darwin":
        return "native window (Cocoa WebKit)"

    step("Installing a window backend for pywebview (Linux: Qt from PyPI)")
    display = has_display()
    if not display:
        say("    No display found (DISPLAY/WAYLAND_DISPLAY unset): backends can be installed but not tested.")

    reasons = []
    installed_ok = []      # candidates that installed fine
    installed_now = None   # the candidate currently installed in the venv
    for name in backend_candidates(args.backend):
        requirement, _packages = BACKENDS[name]
        say(f"    trying {name}: pip install {' '.join(requirement)}")
        uninstall_backends(py, except_name=name)
        installed_now = None
        if not pip_install(py, args, *requirement):
            reasons.append(f"{name}: could not be installed from the package index")
            continue
        installed_ok.append(name)
        installed_now = name
        if not display or args.no_probe:
            return f"native window via {name} (not tested: {'no display' if not display else '--no-probe'})"
        say(f"    testing {name} by opening a hidden window (the first start can take a minute) ...")
        ok, why = probe(py)
        if ok:
            return f"native window via {name} (tested OK, {why})"
        say(f"    {name} does not work here: {why.splitlines()[0]}")
        reasons.append(f"{name}: {why}")

    # Keep a backend installed anyway: if the cause is on the system side (a
    # missing library, no display right now), fixing it is then enough - the
    # app tests the window at every start and falls back to the browser.
    if installed_ok and installed_now is None:
        pip_install(py, args, *BACKENDS[installed_ok[0]][0], quiet_fail=True)
        installed_now = installed_ok[0]

    say("\n    The window did not work in this test. That's OK: the app will open in your web browser")
    say("    until the cause is fixed. For details run:  ./run.sh --diagnose")
    for r in reasons:
        say("      - " + r.replace("\n", "\n        "))
    if any("xcb-cursor" in r for r in reasons):
        say("    (Qt 6 needs the system package libxcb-cursor0.)")
    kept = f" ({installed_now} kept installed)" if installed_now else ""
    return f"browser mode for now: the window test failed{kept}"


# ----------------------------------------------------------------------- main

def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Set up the Task Timer virtual environment.")
    p.add_argument("--venv", type=Path, default=Path(os.environ.get("TASKTIMER_VENV", DEFAULT_VENV)),
                   help="where to create the virtual environment (default: ./.venv, or $TASKTIMER_VENV)")
    p.add_argument("--recreate", action="store_true", help="delete and rebuild the virtual environment")
    p.add_argument("--index-url", help="package index / PyPI mirror URL (default: pip's configuration)")
    p.add_argument("--wheelhouse", type=Path, help="install offline from this folder (default: ./wheelhouse if present)")
    p.add_argument("--backend", choices=["auto", "qt5", "qt6", "none"], default="auto",
                   help="Linux window backend (default: auto = first one that works)")
    p.add_argument("--no-probe", action="store_true", help="don't test the window backend by opening a hidden window")
    p.add_argument("--no-tests", action="store_true", help="don't install pytest")
    args = p.parse_args(argv)
    if args.wheelhouse is None and (PROJECT_DIR / "wheelhouse").is_dir():
        args.wheelhouse = PROJECT_DIR / "wheelhouse"
    if args.wheelhouse is not None:
        args.wheelhouse = args.wheelhouse.resolve()
        if not args.wheelhouse.is_dir():
            fail(f"wheelhouse folder not found: {args.wheelhouse}")
    args.venv = args.venv.resolve()
    return args


def main(argv=None) -> int:
    args = parse_args(argv)
    if sys.version_info < MIN_PYTHON:
        fail(f"Python {'.'.join(map(str, MIN_PYTHON))} or newer is required, this is {platform.python_version()}.")

    say(f"Python:   {platform.python_version()} ({sys.executable})")
    say(f"Packages: {describe_index(args)}")

    py = create_venv(args.venv, args)

    step("Installing the application's packages")
    pip_install(py, args, "--upgrade", "pip", quiet_fail=True)  # nice to have, not required
    requirements = [l.split("#")[0].strip() for l in REQUIREMENTS.read_text().splitlines()]
    requirements = [r for r in requirements if r and not (args.no_tests and r.lower().startswith("pytest"))]
    if not pip_install(py, args, *requirements):
        fail("installing the packages failed (see pip's message above).\n"
             "  - Using a PyPI mirror? Pass it with --index-url URL or set PIP_INDEX_URL.\n"
             "  - No network at all? Create a wheelhouse with prepare_offline_install.sh on a machine that has it.")

    ui = setup_backend(py, args)

    step("Checking the installation")
    with tempfile.TemporaryDirectory() as tmp:
        r = run([py, PROJECT_DIR / "main.py", "--cli", "--data-dir", tmp], capture_output=True, text=True)
    if r.returncode != 0:
        fail("the application does not start:\n" + r.stderr)
    say("    OK")

    (args.venv / MARKER_NAME).write_text(f"{ui}\n", encoding="utf-8")

    run_cmd = "run.bat" if os.name == "nt" else "./run.sh"
    test_cmd = "run_tests.bat" if os.name == "nt" else "./run_tests.sh"
    say("\nSetup complete.")
    say(f"  Environment: {args.venv}")
    say(f"  UI:          {ui}")
    say(f"  Start:       {run_cmd}                 (runs in the background; stop: {run_cmd} --stop)")
    say(f"  Tests:       {test_cmd}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
