"""Local phrase boundaries from word timings and speaker activity."""

import os
import re
from collections import Counter, defaultdict
from math import isfinite

from .config import MODELS, THREADS
from .models import require
from .progress import stage

_SPEECH_THREADS = THREADS if os.getenv("VC_THREADS") else min(4, os.cpu_count() or 1)
_RATE = 16000
_MIN_SAMPLES = _RATE // 5
_END = re.compile(r"""[.!?…][»"'’”)\]]*$""")
_ABBREVIATION = re.compile(r"^(?:[A-Z]|M(?:me|lle)?|Dr|Pr|St|etc|p|ex)\.$", re.IGNORECASE)


def exclusive_turns(segments, length, excluded=None):
    """Keep the periods covered by exactly one detected speaker."""
    events = defaultdict(Counter)
    for segment in segments:
        begin = max(0, round(segment.start * _RATE))
        end = min(length, round(segment.end * _RATE))
        if end > begin:
            events[begin][segment.speaker] += 1
            events[end][segment.speaker] -= 1
    active = Counter()
    previous = 0
    turns = []
    for position, changes in sorted(events.items()):
        if position > previous and len(active) == 1:
            speaker = next(iter(active))
            if turns and turns[-1][1:] == (previous, speaker):
                turns[-1] = (turns[-1][0], position, speaker)
            else:
                turns.append((previous, position, speaker))
        if excluded is not None and len(active) > 1 and previous < position:
            excluded.append([previous / _RATE, position / _RATE])
        active.update(changes)
        active = +active
        previous = position
    return [(begin, end, speaker) for begin, end, speaker in turns if end - begin >= _MIN_SAMPLES]


def word_ranges(words, duration):
    """Use sentence endings and long word gaps without cutting a word in half."""
    begin = end = None
    tokens = []
    pending_stop = False
    for word in words:
        token = word.word.strip()
        if not token or not isfinite(word.start) or not isfinite(word.end):
            continue
        start = min(duration, max(0, word.start))
        stop = min(duration, max(start, word.end))
        if stop <= start:
            continue
        if end is not None and (pending_stop or start - end >= 0.6):
            # Alignment can place the next word just before the previous end.
            stop_before_next = min(end, start)
            if stop_before_next > begin:
                yield begin, stop_before_next, " ".join(tokens)
                tokens.clear()
                begin = end = None
        if begin is None:
            begin = start
        tokens.append(token)
        end = max(stop, end or 0)
        pending_stop = bool(_END.search(token)) and not _ABBREVIATION.fullmatch(token)
    if end is not None and end > begin:
        yield begin, end, " ".join(tokens)


def _whisper_cuda():
    """Use CUDA DLLs from the isolated Windows runtime, without loading Torch."""
    from importlib.util import find_spec
    from pathlib import Path

    spec = find_spec("torch")
    if os.name != "nt" or not spec or not spec.origin:
        return False
    dll = Path(spec.origin).parent / "lib"
    if not all(
        (dll / name).is_file()
        for name in ("cublas64_12.dll", "cudnn64_9.dll", "cudnn_ops64_9.dll", "cudnn_cnn64_9.dll")
    ):
        return False
    os.environ["PATH"] = str(dll) + os.pathsep + os.environ.get("PATH", "")
    import ctranslate2

    return ctranslate2.get_cuda_device_count() > 0 and "float16" in ctranslate2.get_supported_compute_types(
        "cuda"
    )


def precise_ranges(samples, report, speakers=0, language=None, device="cpu"):
    require("speech")
    import sherpa_onnx as sherpa
    from faster_whisper import WhisperModel

    root = MODELS / "speech"
    excluded = []
    turns = _speaker_turns(
        samples,
        report,
        sherpa,
        root / "segmentation.int8.onnx",
        root / "nemo_en_titanet_small.onnx",
        speakers,
        excluded,
    )
    args = (samples, turns, root / "whisper-base", WhisperModel, report, language)
    if device in ("cuda", "auto"):
        try:
            if _whisper_cuda():
                return _recognize_turns(*args, device="cuda"), excluded
        except (RuntimeError, OSError, ValueError):
            # CTranslate2 may reject the driver or run out of memory mid-turn.
            # Keep diarization and retry the alignment only.
            pass
    return _recognize_turns(*args), excluded


def _speaker_turns(samples, context, sherpa, diarization_model, embedding, speakers, excluded):
    config = sherpa.OfflineSpeakerDiarizationConfig(
        segmentation=sherpa.OfflineSpeakerSegmentationModelConfig(
            pyannote=sherpa.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(diarization_model)),
            num_threads=_SPEECH_THREADS,
        ),
        embedding=sherpa.SpeakerEmbeddingExtractorConfig(model=str(embedding), num_threads=_SPEECH_THREADS),
        clustering=sherpa.FastClusteringConfig(threshold=0.5, num_clusters=max(0, speakers)),
        min_duration_on=0.2,
        min_duration_off=0.15,
    )
    if not config.validate():
        raise RuntimeError("Les modèles de détection des locuteurs sont invalides.")
    diarizer = sherpa.OfflineSpeakerDiarization(config)
    cancellation = None

    def progress(done, total):
        nonlocal cancellation
        try:
            stage(context, "speakers", 100 * done / max(total, 1), done=done, total=total)
            return 0
        except Exception as error:  # noqa: BLE001 - Re-raise outside the native callback.
            cancellation = error
            return 1

    stage(context, "speakers")
    segments = diarizer.process(samples, callback=progress).sort_by_start_time()
    if cancellation is not None:
        raise cancellation

    return exclusive_turns(segments, len(samples), excluded)


def _recognize_turns(samples, turns, whisper, WhisperModel, context, language, device="cpu"):
    if not turns:
        return []
    stage(context, "whisper", speakers=len({t[2] for t in turns}), count=len(turns), device=device)
    recognizer = WhisperModel(
        str(whisper),
        device=device,
        compute_type="float16" if device == "cuda" else "int8",
        cpu_threads=_SPEECH_THREADS,
        local_files_only=True,
    )
    longest = max(turns, key=lambda turn: turn[1] - turn[0])
    sample_for_language = samples[longest[0] : min(longest[1], longest[0] + 30 * _RATE)]
    if not language:
        stage(context, "language")
        _, info = recognizer.transcribe(sample_for_language)
        language = info.language
    total = sum(end - begin for begin, end, _ in turns)
    done = 0
    ranges = []
    for index, (begin, end, _speaker) in enumerate(turns, 1):
        details = {
            "index": index,
            "device": device,
            "count": len(turns),
            "language": language,
            "limit": 100 * (done + end - begin) / total,
        }
        stage(context, "transcribe", 100 * done / total, **details)
        transcript, _ = recognizer.transcribe(
            samples[begin:end],
            language=language,
            beam_size=3,
            word_timestamps=True,
            condition_on_previous_text=False,
        )
        words = []
        for segment in transcript:
            words.extend(segment.words or ())
            processed = min(end - begin, max(0, segment.end * _RATE))
            stage(context, "transcribe", 100 * (done + processed) / total, **details)
        length = (end - begin) / _RATE
        # A failed alignment must not silently drop the edges of a detected
        # turn, or the whole turn. Leave unknown words empty for human review.
        sentences = list(word_ranges(words, length)) or [(0, length, "")]
        for i, (start, stop, text) in enumerate(sentences):
            # Share the unused gap and never extend past an exclusive turn.
            previous = sentences[i - 1][1] if i else None
            following = sentences[i + 1][0] if i + 1 < len(sentences) else None
            start = max(start - 0.09, (previous + start) / 2) if previous is not None else 0
            stop = min(stop + 0.14, (following + stop) / 2) if following is not None else length
            first = round((begin / _RATE + start) * 1_000_000)
            last = min(round(end * 1_000_000 / _RATE), round((begin / _RATE + stop) * 1_000_000))
            if last - first >= 20_000:
                ranges.append(
                    {
                        "start_us": first,
                        "end_us": last,
                        "text": text,
                        "speaker": f"speaker_{int(_speaker) + 1:02d}",
                        "review": bool(start < 0.04 or stop >= (end - begin) / _RATE - 0.04),
                    }
                )
        done += end - begin
    return ranges
