"""Running mtgo_scraper.py in the background, as Update results does.

ScraperCommand turns the settings into a command line (or says what's wrong
with them); UpdateRunner runs it and reports what it prints; UpdateOutcome is
how it ended.
"""

import codecs
import os
import shlex
import subprocess
import sys

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, Signal

from .data import parse_date


def python_exe():
    """The Python to run the scraper with: this one, but with a console stream
    even when the window was started by pythonw.exe."""
    exe = sys.executable or "python"
    if os.path.basename(exe).lower() == "pythonw.exe":
        console = os.path.join(os.path.dirname(exe), "python.exe")
        if os.path.isfile(console):
            return console
    return exe


class ScraperCommand:
    """mtgo_scraper.py's arguments for the settings. problem says what's wrong
    with them instead, when something is (then argv is None)."""

    def __init__(self, settings, workspace):
        self.workspace = workspace
        self.out = workspace.results_folder(settings["out"])
        self.problem = None
        try:
            self.argv = self.arguments(settings)
        except ValueError as exc:
            self.argv, self.problem = None, str(exc)

    def arguments(self, settings):
        if os.path.isfile(self.out):
            raise ValueError(f"The results folder is a file:\n{self.out}")
        argv = ["--out", self.out]
        if settings["user"].strip():
            argv += ["--user", settings["user"].strip()]
        if settings["since_on"] and parse_date(settings["since"] + " 00:00"):
            argv += ["--since", settings["since"]]
        argv += ["--bundle", str(settings["bundle"])]
        argv += ["--recent-months", str(settings["recent_months"])]
        decks = self.workspace.resolve(settings["decks"])
        if decks:
            if not os.path.isfile(decks):
                raise ValueError(f"Can't find the deck signature file:\n{decks}")
            argv += ["--decks", decks]
        logs = self.workspace.resolve(settings["logs_dir"])
        if logs:
            if not os.path.isdir(logs):
                raise ValueError(f"Can't find the logs folder:\n{logs}")
            argv += ["--logs-dir", logs]
        if not settings["archetypes"]:
            argv.append("--no-archetypes")
        if settings["backup"]:
            argv.append("--backup")
        return argv

    def text(self):
        """The command as you'd type it."""
        parts = ["python", self.workspace.SCRAPER] + self.argv
        return subprocess.list2cmdline(parts) if sys.platform == "win32" else shlex.join(parts)


class UpdateOutcome:
    """How a run ended: its exit code, whether it crashed or was stopped, and
    everything it printed."""

    # What the scraper tells a command-line user to do, and where that is in the window
    CLI_ADVICE = [("Run it again with --user YourMTGOName.",
                   "Type your MTGO name in Settings, then update again."),
                  ("Point the script at another folder with --logs-dir.",
                   "Settings can point it at another folder."),
                  ("Close it and run again.", "Close it and update again.")]

    def __init__(self, code, crashed, stopped, output):
        self.code, self.crashed, self.stopped, self.output = code, crashed, stopped, output

    @property
    def succeeded(self):
        return not (self.crashed or self.stopped) and self.code == 0

    @property
    def needs_user_name(self):
        """It couldn't tell which player is you."""
        return self.code == 2 and "--user" in self.output

    def failure_message(self):
        """The end of what the scraper printed before it gave up, worded for the window."""
        lines = [line.rstrip() for line in self.output.splitlines() if line.strip()]
        text = "\n".join(lines[-12:])
        for advice, here in self.CLI_ADVICE:
            text = text.replace(advice, here)
        return text or f"mtgo_scraper.py stopped with exit code {self.code}."


class UpdateRunner(QObject):
    """Runs a ScraperCommand in another process.

    output sends what it prints as it prints it, progress the latest line
    worth showing on its own, and finished an UpdateOutcome. If Python can't
    be started at all, failed_to_start sends which Python it tried instead."""

    output = Signal(str)
    progress = Signal(str)
    finished = Signal(object)
    failed_to_start = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.proc = None
        self.decoder = None
        self.printed = []
        self.stopping = False

    @property
    def running(self):
        return self.proc is not None

    def start(self, command):
        if self.running:
            return
        proc = QProcess(self)
        proc.setProgram(python_exe())
        proc.setArguments(["-u", command.workspace.scraper] + command.argv)
        proc.setWorkingDirectory(command.workspace.folder)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONIOENCODING", "utf-8")  # card names aren't all ASCII
        env.insert("PYTHONUNBUFFERED", "1")
        proc.setProcessEnvironment(env)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.readyReadStandardOutput.connect(self.read)
        proc.finished.connect(self.done)
        proc.errorOccurred.connect(self.error)
        self.proc = proc
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.printed = []
        self.stopping = False
        proc.start()

    def stop(self, wait_ms=0):
        """Stop the run; it still ends with finished (stopped)."""
        if not self.running:
            return
        self.stopping = True
        self.proc.kill()
        if wait_ms:
            self.proc.waitForFinished(wait_ms)

    def take(self, text):
        if not text:
            return
        self.printed.append(text)
        self.output.emit(text)
        for line in reversed(text.splitlines()):  # progress, not the summary's indented rows
            if line.strip() and not line[0].isspace():
                self.progress.emit(line.strip())
                break

    def read(self):
        if self.running:
            self.take(self.decoder.decode(bytes(self.proc.readAllStandardOutput())))

    def error(self, error):
        if error != QProcess.ProcessError.FailedToStart or not self.running:
            return  # a crash or a stop also ends in done()
        self.release()
        self.failed_to_start.emit(python_exe())

    def done(self, code, status):
        if not self.running:
            return
        self.read()
        self.take(self.decoder.decode(b"", final=True))
        crashed = status != QProcess.ExitStatus.NormalExit
        stopped = self.stopping
        self.release()
        self.finished.emit(UpdateOutcome(code, crashed, stopped, "".join(self.printed)))

    def release(self):
        self.proc.deleteLater()
        self.proc = None
