"""Compare the optional DLL to the original FFmpeg path, before using it in a worker."""

import hashlib
import json
import os
import random
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from voicecloner import library, media, native_audio
from voicecloner.config import digest
from voicecloner.library import Library, copy_checked


def write_wav(path, rate, channels, raw):
    with wave.open(str(path), "wb") as file:
        file.setparams((channels, 2, rate, 0, "NONE", ""))
        file.writeframes(raw)


def ffmpeg_pcm(path, rate=24000):
    return media.run(media.FF + [
        "-protocol_whitelist", "file,pipe", "-i", str(path), "-map", "0:a:0", "-vn",
        "-ac", "1", "-ar", str(rate), "-f", "s16le", "pipe:1",
    ])


class Fallback(unittest.TestCase):
    def test_waveform_restarts_from_zero_after_partial_native_read(self):
        from voicecloner.passage import _Envelope

        def partial(stream, peaks, cancelled):
            stream.read(1024)
            peaks[:] = 1
            return False

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "silent.wav"
            write_wav(path, 24000, 1, bytes(148000))
            task = _Envelope(path)
            results = []
            task.result.ready.connect(lambda data: results.append(data[1]))
            with patch.object(native_audio, "pcm_peaks", side_effect=partial):
                task.run()
            self.assertEqual(results, [[0.0] * 1600])
            task.cancelled = True
            task.run()
            self.assertEqual(len(results), 1)

    def test_prefetch_errors_are_delivered_in_order_and_workers_join(self):
        import threading

        threads = set()
        second = threading.Event()

        def convert(index):
            threads.add(threading.current_thread())
            if index == 1:
                second.set()
                raise OSError("clip 2")
            if not second.wait(timeout=5):
                raise TimeoutError("no second worker")
            return bytes([index])

        results = native_audio._ordered(convert, range(4), 2)
        self.assertEqual(next(results), b"\x00")
        with self.assertRaisesRegex(OSError, "clip 2"):
            next(results)
        self.assertTrue(all(not thread.is_alive() for thread in threads))

    def test_import_reads_wav_once_and_retains_batch_identity(self):
        import builtins
        import io

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            lib = Library(root / "library")
            source = root / "noise.wav"
            write_wav(source, 44100, 2, bytes(range(256)) * 300)
            expected = hashlib.sha256(os.path.normcase(str(root.resolve())).encode())
            expected.update(source.name.encode())
            expected.update(digest(source).encode())
            with (
                patch.object(builtins, "open", wraps=builtins.open) as direct,
                patch.object(io, "open", wraps=io.open) as via_path,
            ):
                key = lib.import_batch(root)
                reads = [c for c in direct.call_args_list + via_path.call_args_list if c.args[0] == source]
                self.assertEqual(len(reads), 1)
            self.assertEqual(key, expected.hexdigest()[:32])
            self.assertEqual(lib.import_batch(root), key)
            self.assertEqual(lib.load(key)["clips"][0]["duration_s"], 19200 / 44100)
            source.write_bytes(source.read_bytes()[:-2] + b"ab")
            with patch.object(library, "staged_digest", return_value="0" * 64):
                with self.assertRaises(OSError):
                    lib.import_batch(root)
            self.assertEqual([p["id"] for p in lib.projects()], [key])
            self.assertFalse(list(lib.root.glob(".batch-*")))

    def test_pcm24_and_mp3_fall_back_in_a_mixed_selection(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            lib = Library(root / "library")
            person = lib.save("Profil synthétique")
            folder = lib.folder(person) / "WAV"
            source = folder / "1.wav"
            write_wav(source, 44100, 2, random.Random(42).randbytes(4 * 44100))
            for name, codec in (("2.wav", "pcm_s24le"), ("3.mp3", "libmp3lame")):
                media.run(media.FF + ["-i", str(source), "-c:a", codec, str(folder / name)])
            write_wav(folder / "4.wav", 24000, 1, bytes(16000))
            names = ["4.wav", "3.mp3", "2.wav", "1.wav"]
            original = {p.name: digest(p) for p in folder.iterdir()}
            with patch.dict(os.environ, VC_NATIVE_AUDIO="0"):
                lib.assemble(person, names, lambda *_: None)
            first = (folder.parent / lib.people()[person]["reference"]).read_bytes()
            with patch.object(media, "run", wraps=media.run) as fallback:
                lib.assemble(person, names, lambda *_: None)
                files = [Path(c.args[0][c.args[0].index("-i") + 1]).name for c in fallback.call_args_list]
                self.assertEqual(files[-2:], ["2.wav", "3.mp3"])
            self.assertEqual((folder.parent / lib.people()[person]["reference"]).read_bytes(), first)
            key = lib.import_batch(folder)
            rows = lib.load(key)["clips"]
            self.assertEqual([r["source"] for r in rows], names[::-1])
            self.assertEqual(rows[1]["duration_s"], 1.0)
            self.assertEqual(rows[1]["sha256"], original["2.wav"])
            self.assertEqual({p.name: digest(p) for p in folder.iterdir()}, original)

    def test_reference_publication_is_independent_and_rejects_collisions(self):
        with tempfile.TemporaryDirectory() as temp:
            lib = Library(temp)
            person = lib.save("Profil synthétique")
            folder = lib.folder(person)
            first = folder / "WAV" / "first.wav"
            second = folder / "WAV" / "second.wav"
            write_wav(first, 24000, 1, bytes(range(256)) * 300)
            write_wav(second, 24000, 1, bytes(48000))
            original = first.read_bytes()
            with patch.object(library, "_copy_digest", side_effect=AssertionError("second copy")):
                for _ in range(2):
                    lib.assemble(person, [first.name], lambda *_: None)
            profile = lib.people()[person]
            reference = folder / profile["reference"]
            self.assertFalse(reference.samefile(first))
            first.write_bytes(b"modified source")
            self.assertEqual(reference.read_bytes(), original)
            collision = folder / f"reference-{digest(second)[:16]}.wav"
            collision.write_bytes(b"existing file")
            with self.assertRaises(FileExistsError):
                lib.assemble(person, [second.name], lambda *_: None)
            self.assertEqual(collision.read_bytes(), b"existing file")
            self.assertEqual(Library(temp).people()[person], profile)
            self.assertEqual(reference.read_bytes(), original)

    def test_one_transaction_per_decision_and_immediate_reopen(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            lib = Library(root / "library")
            person = lib.save("Profil synthétique")
            write_wav(root / "test.wav", 24000, 1, bytes(48000))
            key = lib.import_batch(root)
            clip = lib.load(key)["clips"][0]
            with patch.object(lib, "db", wraps=lib.db) as transactions:
                saved = lib.edit(key, 0, "assign", person, clip["id"])
            self.assertEqual(transactions.call_count, 1)
            self.assertEqual(Library(lib.root).load(key), saved)

    def test_batch_checksums_use_persisted_bytes_without_reopening_new_wavs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            lib = Library(root / "library")
            folder = root / "incoming"
            folder.mkdir()
            source = folder / "test.wav"
            write_wav(source, 24000, 1, bytes(48000) + struct.pack("<h", 1200) * 24000)
            original = digest(source)
            with patch.object(library, "digest", wraps=digest) as opened:
                imported = lib.import_batch(folder)
                extracted = lib.import_batch(source, precise=False)
                self.assertFalse(any(call.args[0].name.startswith("Phrase-") for call in opened.call_args_list))
            for key in (imported, extracted):
                clip, = lib.load(key)["clips"]
                self.assertEqual(clip["sha256"], digest(lib.project_dir(key) / clip["path"]))
            self.assertEqual(original, digest(source))
            self.assertEqual(original, lib.load(imported)["clips"][0]["sha256"])
            with self.assertRaises(OSError):
                copy_checked(source, root / "wrong.wav", "0" * 64)
            self.assertFalse((root / "wrong.wav").exists())

    def test_missing_disabled_or_wrong_abi(self):
        native_audio._library.cache_clear()
        self.addCleanup(native_audio._library.cache_clear)
        with patch.object(native_audio.ct, "CDLL", side_effect=OSError("unavailable")):
            self.assertIsNone(native_audio._library())
        native_audio._library.cache_clear()
        with patch.object(native_audio.ct, "CDLL") as loader:
            loader.return_value.vc_audio_abi.return_value = -1
            self.assertIsNone(native_audio._library())
        with patch.dict(os.environ, VC_NATIVE_AUDIO="0"), patch.object(native_audio, "_library") as loader:
            self.assertIsNone(native_audio.convert_wav("unused", 24000))
            self.assertIsNone(native_audio.speech_samples("unused"))
            self.assertIsNone(native_audio.silence_ranges("unused", 1))
            loader.assert_not_called()

    def test_disabled_dll_and_failed_conversions_preserve_output(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "noise.wav"
            write_wav(source, 44100, 2, bytes(range(256)) * 300)
            expected = ffmpeg_pcm(source)
            for index, option in enumerate((
                patch.dict(os.environ, VC_NATIVE_AUDIO="0"),
                patch.object(native_audio, "_resampler", return_value=None),
                patch.object(native_audio, "convert_wav", return_value=None),
            )):
                dest = root / f"{index}.wav"
                with option, patch.object(media, "run", wraps=media.run) as fallback:
                    media.concatenate([source], dest, lambda *_: None)
                    fallback.assert_called_once()
                with wave.open(str(dest)) as out:
                    self.assertEqual(out.readframes(out.getnframes()), expected)
                with self.assertRaises(ValueError):
                    media.concatenate([source], dest, lambda *_: None)

    def test_bad_header_and_non_pcm_samples_do_not_enter_dll(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "short.wav"
            write_wav(path, 24000, 1, bytes(144))
            data = path.read_bytes()
            self.assertEqual(native_audio.pcm_duration(path), 72 / 24000)
            for broken in (b"", data[:43], data[:-1], data + b"x", data[:20] + b"\x03" + data[21:],
                           data[:34] + b"\x18" + data[35:], data[:40] + bytes(4)):
                path.write_bytes(broken)
                self.assertIsNone(native_audio.pcm_duration(path))
                self.assertIsNone(native_audio.convert_wav(path, 24000))
                self.assertIsNone(native_audio.silence_ranges(path, 1))
                self.assertIsNone(native_audio.speech_samples(path))

    def test_corrupt_clip_does_not_replace_a_saved_reference(self):
        with tempfile.TemporaryDirectory() as temp:
            lib = Library(temp)
            person = lib.save("Profil synthétique")
            folder = lib.folder(person) / "WAV"
            valid, invalid = folder / "1.wav", folder / "2.wav"
            write_wav(valid, 24000, 1, bytes(range(256)) * 600)
            lib.assemble(person, [valid.name], lambda *_: None)
            before = lib.people()[person]
            invalid.write_bytes(valid.read_bytes()[:-16])
            with self.assertRaises(ValueError):
                lib.assemble(person, [valid.name, invalid.name], lambda *_: None)
            self.assertEqual(before, Library(temp).people()[person])
            self.assertEqual((folder.parent / before["reference"]).read_bytes(), valid.read_bytes())


@unittest.skipUnless(os.environ.get("VC_TEST_NATIVE") == "1", "Opt-in · built DLL and FFmpeg")
class NativeAudio(unittest.TestCase):
    def test_packed_waveform_matches_soundfile_including_int16_min_and_cancellation(self):
        import numpy as np
        import soundfile as sf

        rng = np.random.default_rng(550)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "peaks.wav"
            for frames in (1, 37, 1599, 1600, 65535, 65536, 65537, 207411):
                for channels in (1, 2):
                    with self.subTest(frames=frames, channels=channels):
                        data = rng.integers(-30000, 30000, (frames, channels), dtype="<i2")
                        data[0, 0] = 32767
                        data[-1, -1] = -32768
                        write_wav(path, 24000, channels, data.tobytes())
                        scaled, _ = sf.read(path, dtype="float32", always_2d=True)
                        expected = np.zeros(1600, np.float32)
                        np.maximum.at(expected, np.arange(frames) * 1600 // frames, np.abs(scaled).max(axis=1))
                        actual = np.zeros_like(expected)
                        with path.open("rb") as stream:
                            self.assertTrue(native_audio.pcm_peaks(stream, actual, lambda: False))
                        np.testing.assert_array_equal(actual, expected)
            cancelled = iter([False, True])
            with path.open("rb") as stream:
                self.assertTrue(native_audio.pcm_peaks(stream, actual, lambda: next(cancelled)))
                self.assertEqual(stream.tell(), 44 + 65536 * 4)

    def test_plain_pcm_probe_matches_ffprobe_including_half_microsecond(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "probe.wav"
            for rate, channels, frames in ((16000, 1, 1), (24000, 1, 24015), (44100, 2, 101), (48000, 2, 900001)):
                write_wav(source, rate, channels, bytes(frames * channels * 2))
                with patch.dict(os.environ, VC_NATIVE_AUDIO="0"):
                    expected = media.probe_data(source)
                with patch.object(media, "run", side_effect=AssertionError("unexpected external probe")):
                    self.assertEqual(expected, media.probe_data(source))
                    self.assertEqual(media.probe(source), ["pcm_s16le · —"])

    def test_non_contiguous_or_overlapping_arrays_rejected(self):
        import numpy as np

        data = np.ones((100, 2), dtype="float32")
        for samples, peaks in (
            (data[::2], np.zeros(100, np.float32)), (data, np.zeros(100)),
            (data, data.reshape(-1)), (data.astype("float64"), np.zeros(100, np.float32)),
        ):
            self.assertFalse(native_audio.peak_bins(samples, 0, 100, peaks))
        peaks = np.zeros(100, np.float32)
        self.assertFalse(native_audio.peak_bins(data, -1, 100, peaks))
        self.assertFalse(native_audio.peak_bins(data, 1, 100, peaks))
        peaks.flags.writeable = False
        self.assertFalse(native_audio.peak_bins(data, 0, 100, peaks))

    def test_external_decoder_for_unknown_layout_and_large_clip(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "input.wav"
            write_wav(path, 44100, 2, bytes(64000))
            self.assertIsNone(native_audio.convert_wav(path, 24000, limit=1024))
            self.assertIsNone(native_audio.silence_ranges(path, 1))
            self.assertIsNone(native_audio.speech_samples(path))
            write_wav(path, 24000, 3, bytes(48000))
            self.assertIsNone(native_audio.convert_wav(path, 24000))
            write_wav(path, 24000, 1, bytes(48000))
            self.assertIsNone(native_audio.silence_ranges(path, .5))

    def test_analysis_preserves_modes_and_arguments(self):
        import numpy as np

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "batch.wav"
            write_wav(path, 24000, 1, bytes(48000) + struct.pack("<h", 1000) * 24000 + bytes(48000))
            expected = np.frombuffer(ffmpeg_pcm(path, 16000), "<i2").astype("float32") / 32768
            def report(*_):
                pass

            with (
                patch.object(media, "run", side_effect=AssertionError("unexpected external decoder")),
                patch("voicecloner.speech.precise_ranges", return_value=([], [])) as recognize,
            ):
                rows, skipped = media.analyze(path, 3, False, report)
                self.assertEqual((rows, skipped), ([{"start_us": 1000000, "end_us": 2000000}], []))
                recognize.assert_not_called()
                self.assertEqual(media.analyze(path, 3, True, report, 2, "fr", "cpu"), ([], []))
                recognize.assert_called_once()
                self.assertEqual(recognize.call_args.args[1:], (report, 2, "fr", "cpu"))
                np.testing.assert_array_equal(recognize.call_args.args[0], expected)

    def test_silence_threshold_duration_and_timestamps(self):
        examples = [
            [(0, 14399)], [(0, 14400)], [(0, 14401)], [(800, 1)],
            [(581, 14400), (582, 14400), (-581, 14400), (-582, 14400)],
            [(-32768, 100), (0, 14399), (32767, 1), (0, 14400), (999, 13)],
            [(0, 262143), (1000, 1), (0, 226591), (-582, 31), (0, 24578)],
            [(800, 255999), (0, 14400), (582, 1001), (0, 14399), (-582, 67)],
            [(900, 2401315), (0, 14405), (1000, 17091), (0, 24000), (-800, 13878)],
            [(0, 14400), (32767, 1)] * 41,
        ]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "limites.wav"
            for parts in examples:
                with self.subTest(parts=parts[:3]):
                    raw = b"".join(struct.pack("<h", n) * count for n, count in parts)
                    write_wav(path, 24000, 1, raw)
                    seconds = len(raw) / 48000
                    with patch.dict(os.environ, VC_NATIVE_AUDIO="0"):
                        rows, _ = media.analyze(path, seconds, False, None)
                    expected = [(r["start_us"], r["end_us"]) for r in rows]
                    self.assertEqual(native_audio.silence_ranges(path, seconds), expected)

    def test_speech_input_matches_pcm_then_float32(self):
        import numpy as np

        rng = np.random.default_rng(128)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "speech.wav"
            for frames in (40, 65, 16383, 16384, 16385, 65537, 2400009):
                with self.subTest(frames=frames):
                    raw = rng.integers(-32768, 32768, frames, dtype="<i2")
                    raw[:3] = [-32768, 0, 32767]
                    write_wav(path, 24000, 1, raw.tobytes())
                    reference = ffmpeg_pcm(path, 16000)
                    expected = np.frombuffer(reference, "<i2").astype("float32") / 32768
                    actual = native_audio.speech_samples(path)
                    self.assertEqual(actual.dtype, np.float32)
                    np.testing.assert_array_equal(actual, expected)

    def test_worker_validates_plain_pcm_without_loading_model_or_array_stack(self):
        with tempfile.TemporaryDirectory() as temp:
            lib = Library(temp)
            person = lib.save("Profil synthétique")
            source = lib.folder(person) / "WAV" / "test.wav"
            write_wav(source, 44100, 1, bytes(range(256)) * 300)
            code = """
import json, sys
sys.path.insert(0, sys.argv[1])
from voicecloner.worker import dispatch
result = dispatch(json.loads(sys.stdin.readline()), lambda *_: None)
print(json.dumps([result, sorted(set(sys.modules) & {'voicecloner.models', 'torch', 'numpy', 'soundfile'})]))
"""
            worker = subprocess.run(
                [sys.executable, "-I", "-c", code, str(Path(__file__).resolve().parents[1])],
                input=json.dumps({"op": "assemble", "person": person, "selected": [source.name]}),
                text=True, capture_output=True, timeout=30, check=True, env=dict(os.environ, VC_HOME=temp),
            )
            self.assertEqual(json.loads(worker.stdout), [person, []])
            self.assertTrue((lib.folder(person) / lib.people()[person]["reference"]).is_file())

    def test_batch_is_bounded_ordered_and_cancellable(self):
        import threading

        with tempfile.TemporaryDirectory() as temp:
            lib = Library(temp)
            person = lib.save("Lot synthétique")
            folder = lib.folder(person) / "WAV"
            names = [f"{i}.wav" for i in range(12)]
            for i, name in enumerate(names):
                write_wav(folder / name, 24000, 1, bytes([i, 0]) * 4200)
            calls = []
            converter = native_audio.convert_wav

            def record(path, *args, **kwargs):
                calls.append((path.name, threading.current_thread()))
                return converter(path, *args, **kwargs)

            def cancel(n, msg):
                if msg == "2.wav":
                    raise InterruptedError()

            with patch.object(native_audio, "convert_wav", side_effect=record):
                with self.assertRaises(InterruptedError):
                    lib.assemble(person, names, cancel)
            self.assertTrue(2 <= len(calls) <= 6, calls)
            self.assertTrue(all(thread == threading.current_thread() or not thread.is_alive() for _, thread in calls))
            self.assertFalse(lib.people()[person]["reference"])
            self.assertEqual(list(folder.parent.iterdir()), [folder])
            lib.assemble(person, names[::-1], lambda *_: None)
            with wave.open(str(folder.parent / lib.people()[person]["reference"])) as out:
                self.assertEqual(out.readframes(out.getnframes()), b"".join(bytes([i, 0]) * 4200 for i in range(12)))

    def test_selected_reference_without_subprocess(self):
        from voicecloner.passage import _Envelope

        with tempfile.TemporaryDirectory() as temp:
            lib = Library(temp)
            person = lib.save("Profil synthétique")
            folder = lib.folder(person) / "WAV"
            original = {}
            for name, rate in (("x10.wav", 48000), ("x2.wav", 16000), ("x1.wav", 24000)):
                path = folder / name
                write_wav(path, rate, 1, bytes(range(256)) * (rate // 64))
                original[path] = path.read_bytes()
            expected = ffmpeg_pcm(folder / "x2.wav") + ffmpeg_pcm(folder / "x10.wav")
            callbacks = []
            with patch.object(media, "run", side_effect=AssertionError("unexpected external decoder")):
                lib.assemble(person, ["x10.wav", "x2.wav"], lambda n, text: callbacks.append((n, text)))
            restored = Library(temp)
            reference = restored.folder(person) / restored.people()[person]["reference"]
            with wave.open(str(reference)) as wav:
                self.assertEqual(wav.readframes(wav.getnframes()), expected)
            self.assertEqual(callbacks, [(0, "x2.wav"), (50, "x10.wav")])
            self.assertEqual(original, {p: p.read_bytes() for p in original})
            peaks = []
            task = _Envelope(reference)
            task.result.ready.connect(lambda data: peaks.extend(data[1]))
            with patch.object(native_audio, "peak_bins", wraps=native_audio.peak_bins) as reduce:
                task.run()
            self.assertTrue(reduce.called)
            self.assertEqual(len(peaks), 1600)

    def test_exact_resampling_and_flush(self):
        import numpy as np

        rng = np.random.default_rng(9456)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "Échantillon 2.wav"
            for rate in (8000, 16000, 22050, 24000, 32000, 44100, 48000, 96000):
                for channels in (1, 2):
                    with self.subTest(rate=rate, channels=channels):
                        data = rng.integers(-32768, 32768, (rate * 2 + 17, channels), dtype="<i2")
                        data[0] = -32768
                        data[-1] = 32767
                        write_wav(path, rate, channels, data.tobytes())
                        reference = ffmpeg_pcm(path)
                        actual = native_audio.convert_wav(path, 24000)
                        self.assertIsNotNone(actual)
                        self.assertEqual(len(actual), len(reference))
                        np.testing.assert_array_equal(np.frombuffer(actual, "<i2"), np.frombuffer(reference, "<i2"))

    def test_exact_peak_bins_across_blocks(self):
        import numpy as np

        rng = np.random.default_rng(671)
        for size in (1, 712, 1600, 1601, 65535, 65536, 65537, 427019):
            for channels in (1, 2, 6):
                with self.subTest(size=size, channels=channels):
                    data = rng.standard_normal((size, channels), dtype=np.float32)
                    expected = np.zeros(1600, np.float32)
                    np.maximum.at(expected, np.arange(size) * len(expected) // size, np.abs(data).max(axis=1))
                    actual = np.zeros_like(expected)
                    for offset in range(0, size, 65536):
                        self.assertTrue(native_audio.peak_bins(data[offset:offset + 65536], offset, size, actual))
                    np.testing.assert_array_equal(actual, expected)
