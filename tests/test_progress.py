import json
import unittest

from voicecloner.media import download_progress
from voicecloner.progress import Progress


class Tracking(unittest.TestCase):
    def test_download_bytes(self):
        events = []
        for line in ["[download] waiting", "VC|576|1152|NA", "VC|600|NA|1200", "VC|700|NA|NA"]:
            download_progress(lambda n, s: events.append((n, json.loads(s))), line)
        self.assertEqual([n for n, _ in events], [50, 50, -1])
        self.assertFalse(events[0][1]["estimate"])
        self.assertTrue(events[1][1]["estimate"])
        self.assertEqual(events[2][1]["done"], 700)

    def test_online_sequence(self):
        plan = Progress(online=True, precise=True, install=True, now=0)
        self.assertEqual(plan.step, 1)
        last = 0
        for i, (part, step) in enumerate(
            [
                ("download", 1),
                ("probe", 2),
                ("decode", 2),
                ("models", 3),
                ("loading", 3),
                ("speakers", 3),
                ("whisper", 4),
                ("language", 4),
                ("transcribe", 4),
                ("write", 5),
                ("finalize", 5),
            ],
            1,
        ):
            plan.receive(part, 50, i)
            total, current = plan.values(i)
            self.assertEqual(plan.step, step)
            self.assertGreater(total, last)
            self.assertTrue(0 < current < 100)
            last = total
        plan.receive("finalize", 100, 11)
        self.assertLess(plan.values(10000)[0], 100)
        plan.complete()
        self.assertEqual(plan.values(10000), (100, 100))

    def test_local_and_estimates(self):
        plan = Progress(online=False, precise=True, install=False, now=0)
        self.assertEqual(plan.step, 2)
        self.assertNotIn("models", plan.parts)
        self.assertNotIn("download", plan.parts)
        plan.receive("transcribe", 0, 10, limit=30)
        t, s = plan.values(15)
        self.assertGreater(t, plan.values(10)[0])
        self.assertGreater(s, 0)
        plan.receive("transcribe", 30, 16)
        real = plan.values(16)[0]
        self.assertGreater(real, t)
        plan.receive("transcribe", 20, 17)
        self.assertGreaterEqual(plan.values(17)[0], real)

    def test_silence_only(self):
        plan = Progress(online=False, precise=False, install=False, now=0)
        self.assertEqual(list(plan.parts), ["probe", "decode", "silence", "write", "finalize"])
        plan.receive("silence", -1, 3)
        self.assertGreater(plan.values(30)[0], plan.values(4)[0])
        self.assertLess(plan.values(30000)[1], 100)
