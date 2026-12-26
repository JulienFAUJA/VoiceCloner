"""Interruptible private JSON-lines worker. The GUI never waits on model loading."""

import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal


def spawn(cmd, **kwargs):
    if os.name != "nt":
        return subprocess.Popen(cmd, start_new_session=True, **kwargs), None
    import psutil
    import win32job
    import win32process

    job = win32job.CreateJobObject(None, "")
    kind = win32job.JobObjectExtendedLimitInformation
    limits = win32job.QueryInformationJobObject(job, kind)
    limits["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    win32job.SetInformationJobObject(job, kind, limits)
    p = subprocess.Popen(
        cmd, creationflags=subprocess.CREATE_NO_WINDOW | win32process.CREATE_SUSPENDED, **kwargs
    )
    try:
        win32job.AssignProcessToJobObject(job, int(p._handle))
        psutil.Process(p.pid).resume()
        return p, job
    except Exception:
        job.Close()
        p.kill()
        raise


class Worker:
    """One pipe per window for serial voice work. Other jobs remain single-use."""

    def __init__(self, persistent=False):
        self.persistent = persistent
        self.serial = threading.Lock()
        self.guard = threading.Lock()
        self.proc = self.job = self.log = self.device = None

    def stop(self):
        with self.guard:
            if self.job:
                self.job.Close()
                self.job = None
            elif self.proc and self.proc.poll() is None:
                if os.name == "nt":
                    self.proc.kill()
                else:
                    os.killpg(self.proc.pid, 9)

    def close(self):
        self.stop()
        with self.guard:
            p, self.proc = self.proc, None
            log, self.log = self.log, None
        if p:
            with p:
                pass
        if log:
            log.close()

    def start(self, device):
        if self.proc and self.proc.poll() is None and self.device == device:
            return
        self.close()
        self.device = device
        entry = Path(__file__).resolve().parents[1] / "main.py"
        self.log = tempfile.TemporaryFile()  # noqa: SIM115 - owned by Worker until close(), across requests
        proc, job = spawn(
            [
                sys.executable,
                "-I",
                "-X",
                "utf8",
                "-u",
                str(entry),
                "--voice" if self.persistent else "--worker",
            ],
            cwd=entry.parent,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self.log,
        )
        with self.guard:
            self.proc, self.job = proc, job


class Job(QThread):
    progress = Signal(int, str)

    def __init__(self, request, worker=None):
        super().__init__()
        self.request = request
        self.worker = worker or Worker()
        self.error = self.result = self.proc = None
        self.cancelled = False

    def cancel(self):
        self.cancelled = True
        self.worker.stop()

    def exchange(self):
        p = self.proc
        p.stdin.write(json.dumps(self.request).encode() + b"\n")
        p.stdin.flush()
        if not self.worker.persistent:
            p.stdin.close()
        for line in p.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if "progress" in event:
                self.progress.emit(event["progress"], event["message"])
            elif "result" in event:
                self.result = event["result"]
                if self.worker.persistent:
                    return
            elif "error" in event:
                self.error = event["error"]
                break
        if p.wait() or self.result is None:
            log = self.worker.log
            log.seek(max(0, log.tell() - 1500))
            self.error = self.error or log.read().decode("utf8", "replace") or f"Worker {p.returncode}"

    def run(self):
        timer = threading.Timer(7200, self.cancel)
        with self.worker.serial:
            try:
                timer.start()
                if self.request["op"] == "preview":
                    from .config import uid
                    from .media import pcm_preview

                    out = Path(tempfile.gettempdir()) / (uid() + ".wav")
                    if pcm_preview(
                        self.request["source"],
                        out,
                        self.request["start"],
                        self.request["seconds"],
                        lambda: self.cancelled,
                    ):
                        self.result = str(out)
                        return
                self.worker.start(self.request.get("device"))
                self.proc = self.worker.proc
                if not self.cancelled:
                    self.exchange()
            except Exception as exc:  # noqa: BLE001 - Report worker failures on the GUI thread.
                self.error = str(exc)
            finally:
                timer.cancel()
                if self.cancelled:
                    self.error = "Annulé ou délai dépassé / Cancelled or timed out"
                if not self.worker.persistent or self.error or self.result is None:
                    self.worker.close()
