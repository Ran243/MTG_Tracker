#!/usr/bin/env python3
r"""
build_app.py - build MTG Match Tracker.exe: the window and the scraper in one
file that runs without Python.

    python packaging/build_app.py              build it, into dist\
    python packaging/build_app.py --install    build it, then install it

It needs PyInstaller (pip install pyinstaller) besides PySide6. Its work goes
in build\ and the .exe in dist\, both beside the packaging folder.

Installing puts the .exe in %LOCALAPPDATA%\Programs\MTG Match Tracker, with a
shortcut to it in the Start menu and on the desktop (close the app first if
it's open). The first time, it also copies the scripts' results (mtgo_export)
and settings into the app's own folder, %LOCALAPPDATA%\MTG Match Tracker;
once the app has results or settings of its own, nothing is copied there.
"""

import argparse
import json
import os
import shutil
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
sys.path.insert(0, PROJECT)
SYSTEM = os.path.join(os.environ.get("SystemRoot") or r"C:\Windows", "System32")

from mtgo_tracker.gui import bundle  # noqa: E402  (once the package can be found)


def with_system_path():
    """This environment, with Windows' own folder on the PATH (some shells
    leave it out), so the tools run find what Windows has."""
    env = dict(os.environ)
    if SYSTEM.lower() not in env.get("PATH", "").lower().split(os.pathsep):
        env["PATH"] = env.get("PATH", "") + os.pathsep + SYSTEM
    return env


class AppIcon:
    """The window's logo (theme.logo) as a Windows icon: drawn at each size
    Windows shows icons at, each kept as a PNG in the .ico."""

    SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)

    def __init__(self, mode="light"):
        self.mode = mode  # whose accent blue it's drawn in

    def write(self, path):
        from PySide6.QtCore import QBuffer, QIODevice
        from PySide6.QtWidgets import QApplication

        from mtgo_tracker.gui.theme import theme

        self.app = QApplication.instance() or QApplication([])  # the logo draws with Qt
        theme.apply(self.mode)
        images = []
        for size in self.SIZES:
            png = QBuffer()
            png.open(QIODevice.OpenModeFlag.WriteOnly)
            theme.logo(size).save(png, "PNG")
            images.append((size, bytes(png.data())))
        with open(path, "wb") as fh:
            fh.write(self.ico(images))
        return path

    @staticmethod
    def ico(images):
        """An .ico file's bytes, of (size, PNG bytes) images."""
        head = struct.pack("<HHH", 0, 1, len(images))  # reserved, an icon, how many
        offset = len(head) + 16 * len(images)
        entries = []
        for size, png in images:
            side = 0 if size >= 256 else size  # 0 stands for 256
            entries.append(struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(png), offset))
            offset += len(png)
        return head + b"".join(entries) + b"".join(png for _, png in images)


class Build:
    """MTG Match Tracker.exe, built by PyInstaller from app_main.py: one file
    (--onefile) with no console window (--windowed), holding the mana symbols,
    with the logo for its icon."""

    def __init__(self, project=PROJECT):
        self.project = project
        self.work = os.path.join(project, "build")
        self.dist = os.path.join(project, "dist")
        self.exe = os.path.join(self.dist, bundle.NAME + ".exe")

    def run(self):
        try:
            import PyInstaller  # noqa: F401
        except ImportError:
            sys.exit("PyInstaller isn't installed. Install it with: pip install pyinstaller")
        os.makedirs(self.work, exist_ok=True)
        icon = AppIcon().write(os.path.join(self.work, "app.ico"))
        symbols = os.path.join(self.project, "mtgo_tracker", "gui", "symbols")
        command = [sys.executable, "-m", "PyInstaller", os.path.join(HERE, "app_main.py"),
                   "--name", bundle.NAME, "--onefile", "--windowed", "--icon", icon,
                   "--paths", self.project,
                   "--add-data", f"{symbols}{os.pathsep}mtgo_tracker/gui/symbols",
                   "--distpath", self.dist, "--workpath", os.path.join(self.work, "pyinstaller"),
                   "--specpath", self.work, "--noconfirm", "--log-level", "WARN"]
        print(f"Building {self.exe} (a minute or two)...")
        if subprocess.run(command, env=with_system_path()).returncode != 0:
            sys.exit("PyInstaller couldn't build it; what it printed above says why.")
        return self.exe


class CarryOver:
    """The scripts' results and settings, copied into the app's own folder
    the first time: once the app has either of its own, nothing is copied,
    so they're never overwritten. The settings copied have their paths made
    to work from there: the scripts' results folder becomes the app's own,
    and a path relative to the scripts' folder is made whole."""

    def __init__(self, scripts_folder, app_folder):
        from mtgo_tracker.gui.settings import Workspace

        self.scripts, self.app = Workspace(scripts_folder), Workspace(app_folder)

    def run(self):
        results, settings = self.app.default_out, self.app.settings_file
        if os.path.exists(results) or os.path.exists(settings):
            print(f"The app has its own results or settings already, in {self.app.folder}: "
                  "nothing copied")
            return
        os.makedirs(self.app.folder, exist_ok=True)
        if os.path.isdir(self.scripts.default_out):
            partial = results + ".partial"  # so a copy cut short isn't taken for the app's own
            shutil.rmtree(partial, ignore_errors=True)
            shutil.copytree(self.scripts.default_out, partial)
            os.replace(partial, results)
            print(f"Copied your results to {results}")
        try:
            with open(self.scripts.settings_file, encoding="utf-8") as fh:
                saved = json.load(fh)
        except (OSError, ValueError):
            saved = None
        if isinstance(saved, dict):
            with open(settings, "w", encoding="utf-8") as fh:
                json.dump(self.moved(saved), fh, indent=2)
            print(f"Copied your settings to {settings}")

    def moved(self, saved):
        """Saved settings, with their paths made to work from the app's folder."""
        saved = dict(saved)
        out = saved.get("out")
        if isinstance(out, str):
            where = self.scripts.results_folder(out)
            same = os.path.normcase(where) == os.path.normcase(self.scripts.default_out)
            saved["out"] = self.app.default_out if same else where
        for key in ("decks", "logs_dir"):
            value = saved.get(key)
            if isinstance(value, str) and value.strip():
                saved[key] = self.scripts.resolve(value)
        return saved


class Install:
    """The .exe installed for you: in your Programs folder, with a shortcut in
    the Start menu and on the desktop, and the scripts' data carried over to
    the app's own folder the first time (see CarryOver)."""

    ABOUT = "Your MTG match history: winrates, decks, matchups and cards"
    # WScript.Shell makes the shortcuts; the paths come in by the environment, unquoted
    SHORTCUTS = r"""
$shell = New-Object -ComObject WScript.Shell
foreach ($place in 'Programs', 'Desktop') {
    $path = Join-Path ([Environment]::GetFolderPath($place)) ($env:APP_NAME + '.lnk')
    $link = $shell.CreateShortcut($path)
    $link.TargetPath = $env:APP_EXE
    $link.WorkingDirectory = $env:APP_FOLDER
    $link.IconLocation = $env:APP_EXE + ',0'
    $link.Description = $env:APP_ABOUT
    $link.Save()
    Write-Output "Made the shortcut $path"
}
"""

    def __init__(self, exe, project=PROJECT):
        self.exe = exe
        self.project = project
        local = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"),
                                                               "AppData", "Local")
        self.folder = os.path.join(local, "Programs", bundle.NAME)
        self.target = os.path.join(self.folder, bundle.NAME + ".exe")

    def run(self):
        self.copy_exe()
        self.make_shortcuts()
        CarryOver(self.project, bundle.data_folder()).run()

    def copy_exe(self):
        os.makedirs(self.folder, exist_ok=True)
        try:
            shutil.copy2(self.exe, self.target)
        except PermissionError:
            sys.exit(f"Couldn't replace {self.target}: close {bundle.NAME}, then install again.")
        print(f"Installed {self.target}")

    def make_shortcuts(self):
        env = dict(with_system_path(), APP_NAME=bundle.NAME, APP_EXE=self.target,
                   APP_FOLDER=self.folder, APP_ABOUT=self.ABOUT)
        powershell = (shutil.which("powershell", path=env["PATH"])
                      or os.path.join(SYSTEM, "WindowsPowerShell", "v1.0", "powershell.exe"))
        done = subprocess.run([powershell, "-NoProfile", "-NonInteractive", "-Command",
                               self.SHORTCUTS], env=env)
        if done.returncode != 0:
            sys.exit("Couldn't make the shortcuts; what PowerShell printed above says why.")


def main(argv=None):
    sys.stdout.reconfigure(line_buffering=True)  # in order with PyInstaller's, when piped
    parser = argparse.ArgumentParser(
        description=f"Build {bundle.NAME}.exe, the window and the scraper in one file.")
    parser.add_argument("--install", action="store_true",
                        help="then install it in your Programs folder, with shortcuts in the "
                             "Start menu and on the desktop")
    args = parser.parse_args(argv)
    exe = Build().run()
    print(f"Built {exe}")
    if args.install:
        Install(exe).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
