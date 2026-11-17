# PyInstaller build description for the Task Timer binary.
# Build with:  ./build_binary.sh   (or: python scripts/build_binary.py)
#
# One-file executable containing Python, the app, the web UI, the sample data
# (--demo), pywebview and the Qt window backend installed in the build
# environment (Qt 5 on x86_64 Linux, see setup.sh). Other Qt bindings and the
# test tools are left out.

import os

from PyInstaller.utils.hooks import collect_data_files

ROOT = os.path.abspath(os.path.join(SPECPATH, os.pardir))   # SPECPATH: folder of this file

datas = [
    (os.path.join(ROOT, "tasktimer", "gui", "web"), os.path.join("tasktimer", "gui", "web")),
    (os.path.join(ROOT, "samples"), "samples"),
]
# pywebview reads its JavaScript bridge (webview/js/*.js) from disk at runtime;
# the stock hook only collects files on Windows.
datas += collect_data_files("webview", subdir="js")

# Started by name as helper processes (tasktimer.runtime.HELPER_MODULES) or
# imported lazily: PyInstaller cannot see these imports.
hiddenimports = [
    "tasktimer.gui.window_child",
    "tasktimer.gui.probe",
    "tasktimer.gui.diagnose",
    "tasktimer.notifications.popup",
    "tasktimer.demo",
    "webview.platforms.qt",
    "jeepney.io.blocking",
]

# Qt modules the window does not use (pywebview's Qt backend needs QtCore, QtGui,
# QtWidgets, QtNetwork, QtWebChannel, QtWebEngineCore, QtWebEngineWidgets).
UNUSED_QT_MODULES = [
    "QtBluetooth", "QtDesigner", "QtHelp", "QtLocation", "QtMultimedia", "QtMultimediaWidgets", "QtNfc",
    "QtOpenGL", "QtPositioning", "QtQml", "QtQuick", "QtQuick3D", "QtQuickWidgets", "QtRemoteObjects",
    "QtSensors", "QtSerialPort", "QtSql", "QtSvg", "QtTest", "QtTextToSpeech", "QtWebSockets",
    "QtX11Extras", "QtXml", "QtXmlPatterns", "QtWebEngine",
]

excludes = [
    "pytest", "_pytest", "pluggy", "iniconfig", "pygments",  # test tools
    "PyQt6", "PySide6", "PySide2",                          # only the Qt binding of the build venv
    "gi",                                                   # GTK backend (needs system packages)
    "tkinter", "_tkinter",                                  # popup fallback; the binary always has Qt
] + [f"PyQt5.{m}" for m in UNUSED_QT_MODULES] + [f"qtpy.{m}" for m in UNUSED_QT_MODULES]

a = Analysis(
    [os.path.join(ROOT, "main.py")],
    pathex=[ROOT],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=excludes,
    noarchive=False,
)
# ---- Trim Qt: the PyQt5 hooks collect every QML and plugin folder --------------
QT_DIR = "PyQt5/Qt5/"
DROP_DIRS = [QT_DIR + "qml/", QT_DIR + "translations/qtwebengine_locales/"] + [
    f"{QT_DIR}plugins/{d}/" for d in (
        "assetimporters", "audio", "geometryloaders", "geoservices", "mediaservice", "playlistformats",
        "position", "renderers", "renderplugins", "sceneparsers", "sensorgestures", "sensors", "sqldrivers",
        "texttospeech", "webview", "wayland-decoration-client", "wayland-graphics-integration-client",
        "wayland-shell-integration", "printsupport", "generic", "bearer")]
KEEP_PLATFORMS = {"libqxcb.so", "libqoffscreen.so", "libqminimal.so"}   # X11 (also XWayland), tests


def keep(dest):
    dest = dest.replace(os.sep, "/")
    if any(dest.startswith(d) for d in DROP_DIRS):
        return False
    if dest.startswith(QT_DIR + "plugins/platforms/") and os.path.basename(dest) not in KEEP_PLATFORMS:
        return False
    return True


a.binaries = [b for b in a.binaries if keep(b[0])]
a.datas = [d for d in a.datas if keep(d[0])]

# Keep only the Qt libraries (and other libraries) that the remaining files link to.
from PyInstaller.depend import bindepend

by_name = {os.path.basename(dest): src for dest, src, kind in a.binaries}


def loaded_directly(dest):
    """Files loaded by Python or Qt themselves; libraries are kept only if one of these needs them."""
    name, d = os.path.basename(dest), dest.replace(os.sep, "/")
    return (name.endswith(".abi3.so") or ".cpython-" in name or name.startswith("libpython")
            or d.startswith(QT_DIR + "plugins/") or d.startswith(QT_DIR + "libexec/"))


wanted = set()
todo = [os.path.basename(dest) for dest, src, kind in a.binaries if loaded_directly(dest)]
while todo:
    name = todo.pop()
    if name in wanted:
        continue
    wanted.add(name)
    for dep_name, dep_path in bindepend.get_imports(by_name[name]) if name in by_name else ():
        if dep_name in by_name and dep_name not in wanted:
            todo.append(dep_name)
dropped = sorted(os.path.basename(d) for d, s_, k in a.binaries if os.path.basename(d) not in wanted)
print(f"Trimmed {len(dropped)} unused libraries (set TASKTIMER_BUILD_VERBOSE=1 to list them)")
if os.environ.get("TASKTIMER_BUILD_VERBOSE"):
    print("  " + ", ".join(dropped))
a.binaries = [b for b in a.binaries if os.path.basename(b[0]) in wanted]

# Don't ship this machine's system libraries (X11, fontconfig, D-Bus, GLib, NSS,
# libstdc++, ...). Every desktop has them, running from source uses them too,
# and bundled copies would raise the required glibc to the build machine's and
# can clash with the target's graphics drivers. Python and the Qt wheels are
# built for old glibc (manylinux2014), so the binary runs on older distributions.
SYSTEM_LIB_DIRS = ("/lib/", "/lib64/", "/usr/lib/", "/usr/lib64/", "/usr/local/lib/")


def system_library(dest, src):
    """A plain shared library from the OS (not Python itself or a Python extension module,
    which live under /usr/lib too when building with a distribution's Python)."""
    name = os.path.basename(dest)
    return (src.startswith(SYSTEM_LIB_DIRS) and not name.startswith("libpython")
            and ".cpython-" not in name and not name.endswith(".abi3.so") and "lib-dynload" not in src)


system_libs = sorted(os.path.basename(d) for d, src, k in a.binaries if system_library(d, src))
print(f"Left out {len(system_libs)} system libraries (provided by the target desktop)")
if os.environ.get("TASKTIMER_BUILD_VERBOSE"):
    print("  " + ", ".join(system_libs))
a.binaries = [b for b in a.binaries if not system_library(b[0], b[1])]

pyz = PYZ(a.pure)

# TASKTIMER_ONEDIR=1 (build_binary.py --onedir): a folder with the executable and
# its files instead of one file; starts much faster (nothing to unpack per start).
if os.environ.get("TASKTIMER_ONEDIR") == "1":
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="tasktimer",
              debug=False, strip=False, upx=False, console=True)
    coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="tasktimer-app")
else:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name="tasktimer",
        debug=False,
        strip=False,
        upx=False,
        console=True,            # keeps --cli/--status/--diagnose output on the terminal
        runtime_tmpdir=None,
    )
