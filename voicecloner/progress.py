"""Worker events and time-weighted extraction progress. No Qt in the worker."""

import json


def stage(report, part, percent=-1, **detail):
    report(int(percent), json.dumps(dict(part=part, **detail)))


# (step number, relative work, estimated seconds for an unreported interval)
PARTS = {
    "download": (1, 20, 8),
    "probe": (2, 2, 1),
    "decode": (2, 8, 2),
    "trim": (2, 2, 1),
    "models": (3, 25, 30),
    "loading": (3, 6, 3),
    "speakers": (3, 15, 5),
    "whisper": (4, 4, 2),
    "language": (4, 3, 3),
    "transcribe": (4, 36, 6),
    "silence": (3, 6, 2),
    "write": (5, 4, 1),
    "finalize": (5, 2, 1),
}


class Progress:
    def __init__(self, *, online, precise, install, now, auto_language=True, percent=100):
        keys = (["download"] if online else []) + ["probe", "decode"]
        if percent < 100:
            keys.append("trim")
        if precise:
            if install:
                keys.append("models")
            keys.extend(["loading", "speakers", "whisper"])
            if auto_language:
                keys.append("language")
            keys.append("transcribe")
        else:
            keys.append("silence")
        keys.extend(["write", "finalize"])
        self.parts = {key: PARTS[key] for key in keys}
        self.started = self.changed = self.step_started = now
        self.part = keys[0]
        self.step = self.parts[self.part][0]
        self.base = self.floor = 0
        self.limit = 100
        self.finished = False

    def _fraction(self, now):
        # Extrapolate only within a known checkpoint interval, never to its end.
        elapsed = max(0, now - self.changed)
        delta = max(0, self.limit - self.base)
        predicted = self.base + 0.9 * delta * elapsed / (elapsed + self.parts[self.part][2])
        return max(self.floor, predicted)

    def receive(self, part, percent, now, limit=None):
        step = self.parts[part][0]
        if step != self.step:
            self.step_started = now
        self.floor = self._fraction(now) if self.part == part else 0
        self.part, self.step, self.changed = part, step, now
        self.base = max(0, min(percent, 100))
        self.limit = min(100, limit) if limit is not None else (100 if percent < 0 else self.base)

    def values(self, now):
        if self.finished:
            return 100, 100

        def ratio(step):
            done = total = 0
            reached = False
            for key, (number, weight, _) in self.parts.items():
                if step and number != step:
                    continue
                total += weight
                if key == self.part:
                    reached = True
                    done += weight * self._fraction(now)
                elif not reached:
                    done += weight * 100
            return min(99.9, done / total)

        return ratio(None), ratio(self.step)

    def complete(self):
        self.finished = True
