"""CPU speech contracts. All inputs are generated, no network or playback."""

import ctypes
import os
import threading
import unittest
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from voicecloner import fast_diar, speech


class TranscriptTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, VC_NATIVE_SPEECH="1"))

    def test_exact_arguments_and_order_even_when_first_finishes_last(self):
        started = threading.Event()
        locked = threading.Lock()
        calls = []
        completed = []
        turns = [(i, i + 1, i % 2) for i in range(7)]

        def transcribe(sample, **kw):
            with locked:
                calls.append((sample, kw))

            def segments():
                if sample[0] == 0:
                    if not started.wait(3):
                        raise RuntimeError("missing parallel worker")
                with locked:
                    completed.append(sample[0])
                if sample[0] == 1:
                    started.set()
                yield sample[0]

            return segments(), None

        model = SimpleNamespace(transcribe=transcribe)
        results = speech._transcripts(model, list(range(7)), turns, "en", 4)
        self.assertEqual(next(results), [0])
        self.assertLessEqual(len(calls), 4)
        self.assertEqual(list(results), [[i] for i in range(1, 7)])
        self.assertLess(completed.index(1), completed.index(0))
        self.assertEqual(sorted(c[0][0] for c in calls), list(range(7)))
        for _, kwargs in calls:
            self.assertEqual(
                kwargs, dict(language="en", beam_size=3, word_timestamps=True, condition_on_previous_text=False)
            )

    def test_sequential_is_lazy_and_errors_are_in_order(self):
        calls = []

        def transcribe(sample, **kwargs):
            calls.append(sample[0])
            if sample[0] == 1:
                raise RuntimeError("trial marker")
            return iter(sample), None

        turns = [(i, i + 1, i % 2) for i in range(3)]
        model = SimpleNamespace(transcribe=transcribe)
        for threads in (1, 2):
            calls.clear()
            results = speech._transcripts(model, [0, 1, 2], turns, "en", threads)
            self.assertEqual(calls, [])
            self.assertEqual(list(next(results)), [0])
            if threads == 1:
                self.assertEqual(calls, [0])
            with self.assertRaisesRegex(RuntimeError, "trial marker"):
                next(results)

    def test_closing_generator_joins_the_workers(self):
        seen = set()
        lock = threading.Lock()

        def transcribe(sample, **kwargs):
            with lock:
                seen.add(threading.current_thread())
            return iter(sample), None

        turns = [(i, i + 1, i % 2) for i in range(9)]
        results = speech._transcripts(SimpleNamespace(transcribe=transcribe), list(range(9)), turns, "en", 4)
        self.assertEqual(next(results), [0])
        results.close()
        self.assertTrue(seen)
        self.assertFalse(any(thread.is_alive() for thread in seen))

    def test_lane_budget_empty_turns_and_unknown_words(self):
        parameters = []

        def constructor(path, **kw):
            parameters.append(kw)
            return SimpleNamespace(transcribe=lambda *a, **k: ([], None))

        with patch.object(speech, "stage"):
            self.assertEqual(speech._recognize_turns([], [], "", constructor, None, "en"), [])
            self.assertEqual(parameters, [])
            for budget, count in [(1, 3), (2, 1), (2, 2), (4, 3), (4, 9), (8, 6)]:
                with patch.object(speech, "_SPEECH_THREADS", budget):
                    turns = [(i * 4000, (i + 1) * 4000, i % 2) for i in range(count)]
                    clips = speech._recognize_turns(bytes(4000 * count), turns, "", constructor, None, "en")
                    opts = parameters[-1]
                    self.assertLessEqual(opts["num_workers"] * opts["cpu_threads"], budget)
                    self.assertLessEqual(opts["num_workers"], min(count, 4))
                    self.assertEqual(opts["compute_type"], "int8")
                    self.assertEqual(opts["device"], "cpu")
                    self.assertTrue(opts["local_files_only"])
                    self.assertEqual(len(clips), count)
                    self.assertTrue(all(not c["text"] and c["review"] for c in clips))
                    self.assertEqual([c["start_us"] for c in clips], [i * 250000 for i in range(count)])

    def test_serial_cuda_and_disabled_cpu(self):
        turns = [(i * 4000, (i + 1) * 4000, i % 2) for i in range(8)]
        for device, toggle in (("cuda", "1"), ("cpu", "0")):
            factory = Mock()
            factory.return_value.transcribe.return_value = ((), None)
            with patch.dict(os.environ, VC_NATIVE_SPEECH=toggle), patch.object(speech, "stage"):
                speech._recognize_turns(bytes(32000), turns, "base", factory, None, "fr", device=device)
            options = factory.call_args.kwargs
            self.assertEqual(options["cpu_threads"], speech._SPEECH_THREADS)
            self.assertEqual(options.get("num_workers", 1), 1)
            self.assertEqual(options["compute_type"], "float16" if device == "cuda" else "int8")

    def test_cpu_memory_failure_revalidates_models_and_retries_one_decoder(self):
        serial = Mock()
        serial.transcribe.return_value = ((), None)
        factory = Mock(side_effect=[MemoryError(), serial])
        turns = [(i * 4000, (i + 1) * 4000, i % 2) for i in range(4)]
        with (patch.object(speech, "require") as verify, patch.object(speech, "stage"),
              patch.object(speech, "_SPEECH_THREADS", 4)):
            rows = speech._recognize_turns(bytes(16000), turns, "base", factory, None, "en")
        verify.assert_called_once_with("speech")
        self.assertEqual(len(rows), 4)
        self.assertEqual([call.kwargs["num_workers"] for call in factory.call_args_list], [4, 1])
        self.assertEqual(factory.call_args.kwargs["cpu_threads"], 4)

    def test_automatic_language_uses_the_longest_turn_once(self):
        sample = list(range(24000))
        turns = [(0, 4000, 0), (6000, 17000, 1), (18000, 24000, 0)]
        model = Mock()
        model.transcribe.return_value = ((), SimpleNamespace(language="en"))
        with patch.object(speech, "stage"):
            speech._recognize_turns(sample, turns, "base", lambda *a, **k: model, None, None)
        detection, *calls = model.transcribe.call_args_list
        self.assertEqual(detection.args, (sample[6000:17000],))
        self.assertFalse(detection.kwargs)
        self.assertEqual([call.kwargs["language"] for call in calls], ["en"] * len(turns))

    def test_no_concurrent_mel_and_encoder_calls(self):
        lock = threading.Lock()
        trace = []
        waits = [threading.Barrier(size, timeout=5) for size in (4, 4, 2)]

        def transcribe(sample, **kwargs):
            i = sample[0]
            with lock:
                trace.append(("prep", i))

            def decode():
                with lock:
                    trace.append(("start", i))
                waits[i // 4].wait()
                yield i
                with lock:
                    trace.append(("end", i))

            return decode(), None

        turns = [(i, i + 1, i % 2) for i in range(10)]
        model = SimpleNamespace(transcribe=transcribe)
        output = list(speech._transcripts(model, list(range(10)), turns, "en", 4))
        self.assertEqual(output, [[i] for i in range(10)])
        self.assertEqual(len(trace), 30)
        for start, count in ((0, 4), (4, 4), (8, 2)):
            group = trace[3 * start : 3 * (start + count)]
            indices = range(start, start + count)
            self.assertEqual(group[:count], [("prep", i) for i in indices])
            self.assertEqual(sorted(group[count : count * 2]), [("start", i) for i in indices])
            self.assertEqual(sorted(group[2 * count :]), [("end", i) for i in indices])

    def test_earlier_decoder_error_precedes_later_feature_error(self):
        def transcribe(sample, **kwargs):
            if sample[0] == 3:
                raise RuntimeError("later feature")

            def decode():
                if sample[0] == 2:
                    raise RuntimeError("earlier decoder")
                yield sample[0]

            return decode(), None

        values = list(range(7))
        turns = [(i, i + 1, 0) for i in values]
        it = speech._transcripts(SimpleNamespace(transcribe=transcribe), values, turns, "en", 4)
        self.assertEqual(next(it), [0])
        self.assertEqual(next(it), [1])
        with self.assertRaisesRegex(RuntimeError, "earlier decoder"):
            next(it)


class DiarizationTests(unittest.TestCase):
    def test_window_count_including_partial_last_second(self):
        for size, count in [(160001, 2), (176000, 2), (176001, 3), (501920, 23)]:
            plan = fast_diar.schedule(size)
            self.assertEqual(len(plan), count)
            self.assertEqual(plan[-1], 16000 * (count - 1))
            self.assertLessEqual(size, plan[-1] + 160000)

    def test_embedding_windows_omit_overlap_and_short_activity(self):
        labels = np.zeros((20, 3), np.uint8)
        labels[:18, 0] = 1
        labels[12:19, 1] = 1
        items = list(fast_diar.clean_spans(labels, 16000, 220000))
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0][0], 0)
        self.assertEqual(items[0][1].tolist(), [[16000, 112000]])
        for blank in (np.zeros((40, 3), np.uint8), np.ones((9, 1), np.uint8)):
            self.assertEqual(list(fast_diar.clean_spans(blank, 0, 160000)), [])

    def test_frame_center_and_timestamps(self):
        x = np.zeros((30, 2), np.uint8)
        x[2:17, 1] = 1
        segments = fast_diar.spans_to_segments(x)
        expected = (round(2 * 270 + 991 / 2), round(17 * 270 + 991 / 2), 1)
        self.assertEqual(speech.exclusive_turns(segments, 30000), [expected])

    def test_invalid_cluster_indices_do_not_index_the_last_speaker(self):
        with self.assertRaises(fast_diar.Unavailable):
            fast_diar.consolidate(160000, [np.zeros((589, 3))], {(0, 0): 0, (0, 1): -1})

    def test_progress_order_and_cancellation(self):
        calls = []
        threads = set()
        lock = threading.Lock()

        def run(value):
            with lock:
                threads.add(threading.current_thread())
            return value * value

        def stop(done, total):
            if done == 2:
                raise InterruptedError()

        result = fast_diar.ordered(run, range(18), 4, lambda n, m: calls.append((n, m)))
        self.assertEqual(result, [n * n for n in range(18)])
        self.assertEqual(calls, [(n, 18) for n in range(1, 19)])
        with self.assertRaises(InterruptedError):
            fast_diar.ordered(run, range(18), 4, stop)
        self.assertTrue(threads)
        self.assertFalse(any(thread.is_alive() for thread in threads))

    def test_unsupported_pcm_or_budget_does_not_open_models(self):
        pcm = np.zeros(190000, np.float32)
        cases = [(pcm[:160000], 4, 2), (pcm.astype(np.float64), 4, 2), (pcm[None, :], 4, 2),
                 (pcm[::-1], 4, 2), (pcm, 0, 2), (pcm, 5, 2), (pcm, 4, 65)]
        with patch.object(fast_diar, "model") as load:
            for data, threads, count in cases:
                with self.assertRaises(fast_diar.Unavailable):
                    fast_diar.run(data, None, "a", "b", count, None, threads)
            load.assert_not_called()

    def test_unavailable_falls_back_once_and_cancellation_propagates(self):
        sh = Mock()
        result = sh.OfflineSpeakerDiarization.return_value.process.return_value
        result.sort_by_start_time.return_value = [fast_diar.Segment(0, 0.4, 0)]
        pcm = np.zeros(190000, np.float32)
        with patch.dict(os.environ, VC_NATIVE_SPEECH="1"), patch.object(speech, "stage") as stage:
            with patch.object(fast_diar, "run", side_effect=fast_diar.Unavailable):
                self.assertEqual(speech._speaker_turns(pcm, None, sh, "a", "b", 2, []), [(0, 6400, 0)])
            stage.assert_called_once_with(None, "speakers")
            with patch.object(fast_diar, "run", side_effect=InterruptedError):
                with self.assertRaises(InterruptedError):
                    speech._speaker_turns(pcm, None, sh, "a", "b", 2, [])
            sh.OfflineSpeakerDiarization.assert_called_once()

    def test_incomplete_embeddings_never_return_partial_results(self):
        class Classify:
            def vc_classify_window(self, ctx, pcm, count, ptr, size):
                ctypes.memset(ptr, 1, 589)
                return 589

            def vc_embedding(self, *args):
                return -1

        @contextmanager
        def enter(*args):
            yield Classify(), 1

        with patch.object(fast_diar, "model", side_effect=enter):
            with self.assertRaisesRegex(fast_diar.Unavailable, "embedding"):
                fast_diar.run(np.zeros(180000, np.float32), None, "s", "v", 1, None, 2)

    @unittest.skipUnless(os.name == "nt", "Win64 ABI")
    def test_incompatible_runtime_dll_and_session_cleanup(self):
        api = SimpleNamespace(__file__=__file__, __version__="2.0.3", git_sha1="38016c6e",
                              onnxruntime_version="1.28.2")
        with patch.object(ctypes, "CDLL") as open_dll:
            for changed in (dict(__version__="2.1"), dict(git_sha1="unknown"), dict(onnxruntime_version="0")):
                with patch.multiple(api, **changed), self.assertRaises(fast_diar.Unavailable):
                    with fast_diar.model(api, "seg", "emb", 1, 1):
                        self.fail("unsupported version")
            open_dll.assert_not_called()
            open_dll.side_effect = OSError("missing")
            with self.assertRaises(fast_diar.Unavailable), fast_diar.model(api, "seg", "emb", 1, 1):
                self.fail("missing library")
            open_dll.side_effect = None
            lib = open_dll.return_value
            lib.vc_turns_abi.return_value = 2
            with self.assertRaises(fast_diar.Unavailable), fast_diar.model(api, "seg", "emb", 1, 1):
                self.fail("ABI mismatch")
            lib.vc_open_turns.assert_not_called()
            lib.vc_turns_abi.return_value = 1
            lib.vc_open_turns.return_value = 77
            with self.assertRaises(InterruptedError), fast_diar.model(api, "seg", "emb", 1, 1):
                raise InterruptedError()
            lib.vc_close_turns.assert_called_once_with(77)

    @unittest.skipUnless(os.environ.get("VC_TEST_NATIVE") == "1", "Opt-in · Win64 DLL")
    def test_native_guards(self):
        lib = ctypes.CDLL(str(fast_diar._DLL), winmode=0x900)
        ptr, i, size = ctypes.c_void_p, ctypes.c_int, ctypes.c_size_t
        lib.vc_open_turns.argtypes = [ptr, ptr, ctypes.c_wchar_p, ctypes.c_char_p, i, i]
        lib.vc_open_turns.restype = ptr
        self.assertIsNone(lib.vc_open_turns(None, None, None, None, 0, 1))
        lib.vc_close_turns.argtypes = [ptr]
        lib.vc_close_turns.restype = None
        lib.vc_close_turns(None)
        lib.vc_classify_window.argtypes = [ptr, ptr, size, ptr, size]
        lib.vc_classify_window.restype = i
        self.assertLess(lib.vc_classify_window(None, None, 0, None, 0), 0)
        lib.vc_embedding.argtypes = [ptr, ptr, i, ptr, i, ptr, i]
        lib.vc_embedding.restype = i
        self.assertLess(lib.vc_embedding(None, None, 0, None, 0, None, 0), 0)
