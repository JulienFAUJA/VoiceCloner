"""Check CPU initialization and teardown without any models, GPU or download."""

import os
import threading
import unittest
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock, patch

from voicecloner import config, cores, media, preload, worker


class OverlapTests(unittest.TestCase):
    def setUp(self):
        self.factory = Mock()
        self.instance = object()
        self.arguments = dict(device="cpu", compute_type="int8", cpu_threads=1,
                              num_workers=4, local_files_only=True)
        self.stamp = ("model-v1",)
        self.identities = self.enterContext(patch.object(preload, "_identities", return_value=self.stamp))
        self.original = preload._load
        self.task = self.enterContext(patch.object(preload, "_load", side_effect=self.loaded))
        self.ready = self.enterContext(patch.object(preload.models, "ready", return_value=True))
        self.enterContext(patch.dict(os.environ, VC_NATIVE_SPEECH="1"))
        self.enterContext(patch.object(config, "SPEECH_THREADS", 4))

    def tearDown(self):
        self.assertIsNone(preload._active.get())

    def loaded(self, stack):
        return preload.Prepared(self.instance, self.factory, "path", self.arguments.copy(), self.stamp)

    def test_once_with_matching_options_per_import(self):
        for _ in range(2):
            with media._prepare_speech(True, True, "cpu", False):
                preload.require("speech")
                self.assertIs(preload.recognizer(self.factory, "path", **self.arguments), self.instance)
        self.assertEqual(self.task.call_count, 2)
        self.factory.assert_not_called()

    def test_no_speculation_outside_scope(self):
        cases = [(False, True, "cpu", False), (True, False, "cpu", False), (True, True, "auto", False),
                 (True, True, "cuda", False), (True, True, "cpu", True)]
        for args in cases:
            with media._prepare_speech(*args):
                self.assertIsNone(preload._active.get())
        with patch.object(config, "SPEECH_THREADS", 2), media._prepare_speech(True, True, "cpu", False):
            self.assertIsNone(preload._active.get())
        with patch.dict(os.environ, VC_NATIVE_SPEECH="0"), media._prepare_speech(True, True, "cpu", False):
            self.assertIsNone(preload._active.get())
        self.ready.return_value = False
        with media._prepare_speech(True, True, "cpu", False):
            self.assertIsNone(preload._active.get())
        self.task.assert_not_called()

    def test_media_error_has_priority_and_loader_joins(self):
        started = threading.Event()
        stopped = threading.Event()
        workers = []
        released = []

        def load(stack):
            workers.append(threading.current_thread())
            stack.callback(released.append, "release")
            started.set()
            stopped.wait(2)
            raise RuntimeError("model error")

        self.task.side_effect = load
        with self.assertRaisesRegex(InterruptedError, "media error"), preload.prepare():
            self.assertTrue(started.wait(2))
            stopped.set()
            raise InterruptedError("media error")
        self.assertFalse(workers[0].is_alive())
        self.assertEqual(released, ["release"])

    def test_failed_background_verification_never_admits_model(self):
        self.task.side_effect = RuntimeError("bad catalog")
        with patch.object(preload.models, "require", side_effect=RuntimeError("hash failure")) as check:
            with self.assertRaisesRegex(RuntimeError, "hash failure"), preload.prepare():
                preload.require("speech")
            check.assert_called_once_with("speech")

    def test_changed_files_rechecked_before_diarization_and_transcription(self):
        for early in (True, False):
            self.identities.return_value = self.stamp
            with patch.object(preload.models, "require", side_effect=RuntimeError("model replaced")):
                with self.assertRaisesRegex(RuntimeError, "model replaced"), preload.prepare():
                    if early:
                        self.identities.return_value = ("other",)
                    preload.require("speech")
                    if not early:
                        self.identities.return_value = ("other",)
                    preload.recognizer(self.factory, "path", **self.arguments)
        self.factory.assert_not_called()

    def test_wrong_lane_count_uses_normal_constructor(self):
        options = dict(self.arguments, num_workers=1, cpu_threads=4)
        with patch.object(preload.models, "require") as require, preload.prepare():
            preload.require("speech")
            self.assertIs(preload.recognizer(self.factory, "path", **options), self.factory.return_value)
            self.factory.assert_called_once_with("path", **options)
            require.assert_called_once_with("speech")

    def test_model_check_precedes_imports(self):
        with patch.object(preload.models, "require", side_effect=RuntimeError("blocked")) as check:
            with self.assertRaisesRegex(RuntimeError, "blocked"):
                self.original(None)
            check.assert_called_once_with("speech")

    def test_borrow_once_then_close_even_on_cancellation(self):
        calls = []

        @contextmanager
        def source():
            calls.append("opened")
            try:
                yield "handle"
            finally:
                calls.append("closed")

        def load(stack):
            result = self.loaded(stack)
            result.sessions = (("s", "v"), stack.enter_context(source()), stack)
            return result

        self.task.side_effect = load
        factory = Mock()
        with preload.prepare():
            preload.require("speech")
            with self.assertRaises(InterruptedError), preload.sessions(factory, "s", "v") as handle:
                self.assertEqual(handle, "handle")
                raise InterruptedError()
            factory.assert_not_called()
            self.assertEqual(calls, ["opened", "closed"])
        self.assertEqual(calls, ["opened", "closed"])


class CpuBudgetTests(unittest.TestCase):
    def test_cache_respects_explicit_limits_and_opt_out(self):
        key = "CT2_CPU_ALLOCATOR_CACHE_MB"
        with patch.dict(os.environ, VC_NATIVE_SPEECH="0"):
            os.environ.pop(key, None)
            preload.configure_cpu()
            self.assertNotIn(key, os.environ)
            os.environ["VC_NATIVE_SPEECH"] = "1"
            preload.configure_cpu()
            self.assertEqual(os.environ[key], "256")
            os.environ[key] = "0"
            preload.configure_cpu()
            self.assertEqual(os.environ[key], "0")

    @unittest.skipUnless(os.name == "nt", "Windows worker affinity")
    def test_process_affinity_is_restored(self):
        import psutil

        process = psutil.Process()
        before = process.cpu_affinity()
        with cores.physical(4):
            self.assertTrue(set(process.cpu_affinity()) <= set(before))
        self.assertEqual(process.cpu_affinity(), before)

    def test_scoped_topology(self):
        rows = [SimpleNamespace(relationship=0, mask=n) for n in (3, 12, 48, 192)]
        rows.append(SimpleNamespace(relationship=2, mask=256))
        self.assertEqual(cores.choose(rows, 511, 4), 85)
        self.assertEqual(cores.choose(rows, 254, 4), 86)
        self.assertEqual(cores.choose(rows, 15, 4), 15)
        log = []
        with patch.object(cores, "topology", return_value=(4095, 1365, log.append)):
            with self.assertRaises(InterruptedError), cores.physical(4):
                raise InterruptedError()
            self.assertEqual(log, [1365, 4095])

    def test_only_dedicated_remote_cpu_import_can_adjust_affinity(self):
        events = []
        request = dict(op="import_batch", source="https://youtu.be/TestLocal01")
        with (patch.dict(os.environ, VC_NATIVE_SPEECH="1"), patch.object(config, "SPEECH_THREADS", 4),
              patch.object(cores, "topology", return_value=(4095, 1365, events.append))):
            for changes in (dict(op="validate"), dict(precise=False), dict(source="file.wav"),
                            dict(device="cuda"), dict(device="auto"), dict(install_speech=True)):
                with worker._import_cores(dict(request, **changes)):
                    self.assertEqual(events, [])
            with worker._import_cores(request):
                self.assertEqual(events, [1365])
            self.assertEqual(events, [1365, 4095])

    def test_affinity_api_unavailable_does_not_prevent_import(self):
        with patch.object(cores, "topology", side_effect=OSError), cores.physical(4):
            self.assertIsNotNone(cores)
