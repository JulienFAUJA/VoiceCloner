"""One serial, private Chatterbox runtime. Reload voice parameters on every request."""

import os
import re
import textwrap
from datetime import UTC, datetime
from functools import lru_cache
from importlib.metadata import version
from math import ceil, isfinite
from types import SimpleNamespace

from .config import MODELS, THREADS, digest
from .media import decode


def reference_blocks(frames, rate):
    """Partition the full selection into balanced windows of at most 10 s."""
    if frames < rate:
        raise ValueError("Référence trop courte / Reference under one second")
    count = ceil(frames / (10 * rate))
    size, remainder = divmod(frames, count)
    return [size + (i < remainder) for i in range(count)]


def prepare_reference(model, sample, report):
    """Pool speaker embeddings, preserving one coherent prompt for both models."""
    import numpy as np
    import soundfile as sf
    import torch
    from torch.nn.functional import normalize

    best = None
    t3_sum = gen_sum = 0
    best_activity = -1
    used = 0
    window = sample.with_name("window.wav")
    with sf.SoundFile(sample) as wav:
        sizes = reference_blocks(len(wav), wav.samplerate)
        for i, size in enumerate(sizes, 1):
            report(40 + int(55 * (i - 1) / len(sizes)), f"Chatterbox · {i} / {len(sizes)}")
            data = wav.read(size, dtype="float32")
            peak = np.max(np.abs(data))
            if peak < 0.001:
                continue
            if len(sizes) == 1:
                model.prepare_conditionals(str(sample))
                return 1, 1
            sf.write(window, data, wav.samplerate, subtype="PCM_16")
            model.prepare_conditionals(str(window))
            current = model.conds
            # Keep tokens and acoustic features paired. Only average the two
            # fixed-size identity vectors, never variable-length prompt data.
            t3 = normalize(current.t3.speaker_emb, dim=-1)
            gen = normalize(current.gen["embedding"], dim=-1)
            if not torch.isfinite(t3).all() or not torch.isfinite(gen).all():
                raise ValueError("Référence invalide / Invalid reference")
            t3_sum = t3_sum + t3
            gen_sum = gen_sum + gen
            used += 1
            activity = np.mean(np.abs(data) > max(0.001, peak * 0.04))
            if activity > best_activity:
                best_activity = activity
                best = current
    window.unlink(missing_ok=True)
    if best is None:
        raise ValueError("Référence muette / Silent reference")
    best.t3.speaker_emb = normalize(t3_sum, dim=-1)
    best.gen["embedding"] = normalize(gen_sum, dim=-1)
    model.conds = best
    return used, len(sizes)


def segments(text, limit=190):
    pending = ""
    for sentence in re.split(r"(?<=[.!?…])\s+", " ".join(text.split())):
        for word in sentence.split():
            if len(word) > limit:
                raise ValueError("Mot trop long / Word too long")
            if pending and len(pending) + len(word) + 1 > limit:
                yield pending
                pending = ""
            pending = f"{pending} {word}" if pending else word
        if len(pending) >= limit // 2:
            yield pending
            pending = ""
    if pending:
        yield pending


def _short_text_guard():
    # Upstream 0.1.7 reduces an empty attention matrix for very short inputs.
    import inspect
    from hashlib import sha256

    from chatterbox.models.t3.inference.alignment_stream_analyzer import (
        AlignmentStreamAnalyzer,
    )

    step = AlignmentStreamAnalyzer.step
    src = textwrap.dedent(inspect.getsource(step))
    line = "alignment_repetition = self.complete and (A[self.completed_at:, :-5].max"
    upstream = "e3d9d633eaeda2bca729c82487edcf17605b1d0dc4b7c9390d40afa583cd62f2"
    if sha256(src.encode()).hexdigest() == upstream and src.count(line) == 1:
        ns = {}
        exec(  # noqa: S102 - Only the pinned upstream method above, never media or user input.
            compile(
                src.replace(line, line.replace("and (A", "and S > 5 and (A")),
                step.__code__.co_filename,
                "exec",
            ),
            step.__globals__,
            ns,
        )
        AlignmentStreamAnalyzer.step = ns["step"]


class _Runtime:
    """Load shared weights once. Cloning needs T3 configuration, not T3 weights."""

    def __init__(self, device):
        self.device = device
        self.generator = self.encoder = self.converter = self.synth = None
        self.root = MODELS / "chatter"

    def verify(self, *files):
        from .models import CATALOG

        for name in files:
            if digest(self.root / name) != CATALOG["chatter/" + name][2]:
                raise RuntimeError(f"Modèle altéré / Damaged model · {name}")

    def load(self, op, report):
        import torch
        from chatterbox import mtl_tts as tts
        from chatterbox.vc import ChatterboxVC
        from tokenizers import Tokenizer
        from transformers.initialization import no_init_weights

        if self.generator is None:
            report(14, "S3Gen · SHA-256")
            self.verify("s3gen.pt")
            report(19, "S3Gen · " + self.device.upper())
            with no_init_weights():
                gen = tts.S3Gen()
            gen.load_state_dict(
                torch.load(self.root / "s3gen.pt", map_location="cpu", weights_only=True),
                strict=True,
                assign=True,
            )
            self.generator = gen.to(self.device).eval()
        if op == "convert":
            if self.converter is None:
                self.converter = ChatterboxVC(self.generator, self.device)
            return self.converter
        if self.encoder is None:
            report(24, "VoiceEncoder · " + self.device.upper())
            self.verify("ve.pt")
            ve = tts.VoiceEncoder()
            ve.load_state_dict(torch.load(self.root / "ve.pt", map_location="cpu", weights_only=True))
            self.encoder = ve.to(self.device).eval()
        if op == "clone":
            # 0.1.7 prepare_conditionals reads only t3.hp.speech_cond_prompt_len.
            class Reference:
                sr = tts.S3GEN_SR
                ENC_COND_LEN = tts.ChatterboxMultilingualTTS.ENC_COND_LEN
                DEC_COND_LEN = tts.ChatterboxMultilingualTTS.DEC_COND_LEN
                prepare_conditionals = tts.ChatterboxMultilingualTTS.prepare_conditionals

            ref = Reference()
            ref.t3 = SimpleNamespace(hp=tts.T3Config.multilingual())
            ref.s3gen, ref.ve, ref.device = self.generator, self.encoder, self.device
            return ref
        if self.synth is None:
            report(28, "T3 · SHA-256")
            _short_text_guard()
            weights = "t3_mtl23ls_v2.safetensors"
            vocab = "grapheme_mtl_merged_expanded_v1.json"
            self.verify(weights, vocab)
            report(33, "T3 · " + self.device.upper())
            # Adapted from the donor's full-precision loader. Rebuild the
            # non-persistent rotary buffer before installing the checkpoint.
            with torch.device("meta"):
                t3 = tts.T3(tts.T3Config.multilingual())
            rotary = t3.tfmr.rotary_emb
            t3.tfmr.rotary_emb = type(rotary)(config=t3.tfmr.config, device="cpu")
            t3.load_state_dict(tts.load_safetensors(self.root / weights), strict=True, assign=True)
            if any(buf.is_meta for buf in t3.buffers()):
                raise RuntimeError("T3 · buffer")
            t3.to(self.device).eval()

            class LocalTokenizer(tts.MTLTokenizer):
                def __init__(self, path):
                    self.tokenizer = Tokenizer.from_file(str(path))
                    self.check_vocabset_sot_eot()

            self.synth = tts.ChatterboxMultilingualTTS(
                t3, self.generator, self.encoder, LocalTokenizer(self.root / vocab), self.device
            )
        return self.synth


@lru_cache(maxsize=1)
def _runtime(device, revision):
    return _Runtime(device)


def load_model(op, device, report):
    from .models import files

    report(1, "Chatterbox · PyTorch")
    import torch

    if device == "auto":
        device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA indisponible / unavailable. CPU ✓")
    torch.set_num_threads(
        THREADS if device == "cuda" or os.getenv("VC_THREADS") else min(4, os.cpu_count() or 1)
    )
    report(8, "Chatterbox · " + device.upper())
    revision = []
    for name in files("chatter"):
        stat = (MODELS / name).stat()
        revision.append((stat.st_ino, stat.st_size, stat.st_mtime_ns))
    return _runtime(device, tuple(revision)).load(op, report)


def run(
    op,
    folder,
    report,
    *,
    device="cpu",
    reference=None,
    start=0,
    seconds=10,
    conditions=None,
    text="",
    language="fr",
    source=None,
):
    if op == "clone" and (not isfinite(start) or not isfinite(seconds) or start < 0 or seconds < 1):
        raise ValueError("Passage d’au moins 1 s / Select at least 1 s")
    if op == "tts" and language not in {"fr", "en"}:
        raise ValueError(language)
    model = load_model(op, device, report)
    device = model.device
    import numpy as np
    import soundfile as sf
    import torch
    from chatterbox.mtl_tts import Conditionals

    if device == "cuda":
        torch.cuda.reset_peak_memory_stats()
    info = {
        "engine": "chatterbox-tts",
        "version": version("chatterbox-tts"),
        "created": datetime.now(UTC).isoformat(),
        "device": device,
        "operation": op,
    }
    if op == "convert":
        ref = torch.load(conditions, map_location="cpu", weights_only=True)["gen"]
        model.ref_dict = {k: v.to(device) if torch.is_tensor(v) else v for k, v in ref.items()}
    info["sample_rate_hz"] = model.sr
    report(40, "Chatterbox · " + device.upper())
    with torch.inference_mode():
        if op == "clone":
            sample = folder / "sample.wav"
            duration = decode(reference, sample, start=start, seconds=seconds)
            used, windows = prepare_reference(model, sample, report)
            model.conds.to("cpu").save(folder / "conditionals.pt")
            info.update(
                start_s=start,
                duration_s=duration,
                reference_blocks=windows,
                used_blocks=used,
                sample_sha256=digest(sample),
                original_sha256=digest(reference),
                archive_sha256=digest(folder / "conditionals.pt"),
            )
        else:
            parts = list(segments(text)) if op == "tts" else [source]
            if not parts or not parts[0]:
                raise ValueError("Source vide / Empty input")
            if op == "tts":
                info["language"] = language
            else:
                info["source_sha256"] = digest(source)
            with sf.SoundFile(
                folder / "result.wav", mode="x", samplerate=model.sr, channels=1, subtype="PCM_16"
            ) as out:
                for i, part in enumerate(parts):
                    report(45 + i * 50 // len(parts), f"{i + 1} / {len(parts)}")
                    if op == "tts":
                        model.conds = Conditionals.load(conditions, map_location="cpu").to(device)
                        signal = model.generate(part, language_id=language)
                    else:
                        signal = model.generate(str(part))
                    audio = signal.detach().cpu().numpy().reshape(-1)
                    if not len(audio) or not np.isfinite(audio).all() or abs(audio).max() < 0.0001:
                        raise ValueError("Signal invalide / Invalid output")
                    if i:
                        out.write(np.zeros(model.sr // 6))
                    out.write(audio)
                info.update(duration_s=out.tell() / model.sr, watermark="Perth (native)")
            info["sha256"] = digest(folder / "result.wav")
    if op == "tts":
        model.conds = None
    if op == "convert":
        model.ref_dict = None
    if device == "cuda":
        info["peak_mib"] = torch.cuda.max_memory_allocated() // 2**20
    return info
