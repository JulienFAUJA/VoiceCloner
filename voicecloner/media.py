"""Local media pipeline. All writes happen in private staging directories."""

import json
import re
import shutil
import sys
import tempfile
import wave
from collections.abc import Iterator
from contextlib import nullcontext
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .config import can_preload, staged_digest
from .progress import stage

AUDIO_SUFFIXES = {".wav", ".mp3"}


def _natural_order(path):
    parts = re.split(r"([0-9]+)", path.name)
    return ([int(part) if index % 2 else part.casefold() for index, part in enumerate(parts)], path.name)


def ordered_audio_files(directory):
    return sorted(
        (
            path
            for path in directory.iterdir()
            if path.is_file() and not path.is_symlink() and path.suffix.lower() in AUDIO_SUFFIXES
        ),
        key=_natural_order,
    )


def scan_exports(directory):
    directory = Path(directory).resolve(strict=True)
    if not directory.is_dir():
        raise ValueError("Dossier requis / Select a folder.")

    excerpts = ordered_audio_files(directory)
    for batch in sorted(directory.glob("Phrases-*"), key=_natural_order):
        if batch.is_dir() and not batch.is_symlink():
            excerpts.extend(ordered_audio_files(batch))
    return excerpts


def youtube_video_id(url: str) -> str:
    parsed = urlsplit(url.strip())
    video_id = ""
    if parsed.scheme in {"http", "https"} and not parsed.username and not parsed.password:
        parts = parsed.path.strip("/").split("/")
        if parsed.hostname == "youtu.be" and len(parts) == 1:
            video_id = parts[0]
        elif parsed.hostname in {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}:
            if parts == ["watch"]:
                video_id = parse_qs(parsed.query).get("v", [""])[0]
            elif len(parts) == 2 and parts[0] in {"shorts", "live", "embed"}:
                video_id = parts[1]
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        raise ValueError("URL YouTube invalide / Invalid YouTube URL")
    return video_id


def _speech_ranges(lines: Iterator[bytes], duration_us: int) -> list[tuple[int, int]]:
    ranges = []
    cursor = 0
    in_pause = False
    decoded_us = 0
    for line in lines:
        key, _, value = line.strip().partition(b"=")
        if key == b"lavfi.silence_start":
            start = min(duration_us, max(0, round(float(value) * 1_000_000)))
            if start > cursor:
                ranges.append((cursor, start))
            in_pause = True
        elif key == b"lavfi.silence_end":
            cursor = min(duration_us, max(cursor, round(float(value) * 1_000_000)))
            in_pause = False
        elif key == b"out_time_us" and value.isdigit():
            decoded_us = max(decoded_us, int(value))
    duration_us = min(duration_us, decoded_us)
    if not in_pause and cursor < duration_us:
        ranges.append((cursor, duration_us))
    return ranges


def run(args):
    import subprocess

    p = subprocess.run(
        args,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        timeout=3600,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if p.returncode:
        raise RuntimeError(p.stderr.decode("utf8", "replace")[-1200:] or str(p.returncode))
    return p.stdout


FF = ["ffmpeg", "-v", "error", "-nostdin", "-n", "-xerror"]


def run_progress(args, consume):
    """Stream tool telemetry without mixing diagnostics into worker stdout."""
    import subprocess
    import threading

    with (
        tempfile.TemporaryFile() as log,
        subprocess.Popen(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=log,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as process,
    ):
        timer = threading.Timer(3600, process.kill)
        timer.start()
        try:
            for line in process.stdout:
                consume(line.decode("utf8", "replace").strip())
            if process.wait():
                log.seek(max(0, log.tell() - 1200))
                raise RuntimeError(log.read().decode("utf8", "replace") or str(process.returncode))
        finally:
            timer.cancel()
            if process.poll() is None:
                process.kill()


def download_progress(report, line):
    fields = line.split("|")
    if len(fields) != 4 or fields[0] != "VC":
        return
    try:
        done, total, estimate = (int(float(v)) if v not in ("NA", "None", "") else 0 for v in fields[1:])
    except (ValueError, OverflowError):
        return
    size = total or estimate
    stage(
        report,
        "download",
        min(99, 100 * done / size) if size else -1,
        done=done,
        total=size,
        estimate=not total,
    )


def download(url, folder, report):
    vid = youtube_video_id(url)
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Node.js 24 requis / required")
    canonical = "https://www.youtube.com/watch?v=" + vid
    try:
        run_progress(
            [
                sys.executable,
                "-I",
                "-m",
                "yt_dlp",
                "--ignore-config",
                "--no-playlist",
                "--no-cache-dir",
                "--progress",
                "--newline",
                "--progress-delta",
                "0.3",
                "--progress-template",
                "download:VC|%(progress.downloaded_bytes)s|%(progress.total_bytes)s|%(progress.total_bytes_estimate)s",
                "--socket-timeout",
                "20",
                "--js-runtimes",
                "node:" + node,
                "-f",
                "bestaudio/best",
                "-o",
                str(folder / "download.%(ext)s"),
                "--",
                canonical,
            ],
            lambda line: download_progress(report, line),
        )
    except RuntimeError as error:
        raise RuntimeError(
            "YouTube · Import impossible / Download failed. "
            "Essayez un média local autorisé / Try an authorized local file.\n" + str(error)
        ) from error
    return next(folder.glob("download.*")), canonical


def probe_data(path):
    if not Path(path).is_file():
        raise FileNotFoundError(str(path))
    if Path(path).suffix.lower() == ".wav":
        from .native_audio import probe_pcm

        info = probe_pcm(path)
        if info is not None:
            return info
    data = json.loads(
        run(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-select_streams",
                "a",
                "-show_entries",
                "stream=codec_name,duration:stream_tags=language:format=duration",
                "-of",
                "json",
                str(path),
            ]
        )
    )
    if not data["streams"]:
        raise ValueError("Aucune piste audio / No audio track")
    return data


def probe(path):
    data = probe_data(path)
    return [s["codec_name"] + " · " + s.get("tags", {}).get("language", "—") for s in data["streams"]]


def decode(source, dest, track=0, start=0, seconds=0, *, report=None, duration=0):
    if not Path(source).is_file() or start < 0 or track < 0 or seconds < 0:
        raise ValueError(str(source))
    filters = "aresample=24000:async=1:first_pts=0"
    if start or seconds:
        filters += f",atrim=start={start}" + (f":duration={seconds}" if seconds else "")
    args = FF + [
        "-protocol_whitelist",
        "file,pipe",
        "-i",
        str(source),
        "-map",
        f"0:a:{track}",
        "-vn",
        "-af",
        filters,
        "-ac",
        "1",
        "-c:a",
        "pcm_s16le",
        str(dest),
    ]
    if report:

        def elapsed(line):
            if line.startswith("out_time_us=") and line[12:].isdigit():
                done = int(line[12:]) / 1e6
                stage(
                    report,
                    "decode",
                    min(99, 100 * done / duration) if duration else -1,
                    done=done,
                    total=duration,
                )

        stage(report, "decode")
        run_progress(args[:1] + ["-progress", "pipe:1", "-nostats"] + args[1:], elapsed)
    else:
        run(args)
    with wave.open(str(dest)) as f:
        if not f.getnframes():
            raise ValueError("Audio vide / Empty audio")
        return f.getnframes() / f.getframerate()


def copy_pcm(path, target, start=0, seconds=0, cancelled=lambda: False):
    """Direct, frame-accurate path for WAV clips already in the studio format."""
    try:
        wav = wave.open(str(path), "rb")  # noqa: SIM115 - context below, only header errors use FFmpeg
    except (wave.Error, EOFError):
        return False
    with wav:
        if wav.getparams()[:3] != (1, 2, 24000):
            return False
        first = round(start * 24000)
        stop = min(wav.getnframes(), first + round(seconds * 24000)) if seconds else wav.getnframes()
        if first < 0 or first >= stop:
            raise ValueError("Audio vide / Empty audio")
        wav.setpos(first)
        while wav.tell() < stop:
            if cancelled():
                raise InterruptedError()
            block = wav.readframes(min(stop - wav.tell(), 262144))
            if not block or len(block) % 2:
                raise ValueError("Piste incomplète / Incomplete track")
            target.writeframesraw(block)
    return True


def pcm_preview(path, dest, start, seconds, cancelled):
    try:
        with wave.open(str(dest), "wb") as target:
            target.setparams((1, 2, 24000, 0, "NONE", ""))
            if copy_pcm(path, target, start, seconds, cancelled):
                return True
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    dest.unlink(missing_ok=True)
    return False


def concatenate(sources, dest, report):
    if not sources or dest.exists():
        raise ValueError("Vérifiez la sélection et la sortie / Check input and output")
    from .native_audio import prepared_clips

    with wave.open(str(dest), "wb") as target, prepared_clips(sources) as prepared:
        target.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        for index, src in enumerate(sources):
            report(index * 100 // len(sources), src.name)
            converted = next(prepared)
            if converted is not None:
                target.writeframesraw(converted)
                continue
            if copy_pcm(src, target):
                continue
            data = run(
                FF
                + [
                    "-protocol_whitelist",
                    "file,pipe",
                    "-i",
                    str(src),
                    "-map",
                    "0:a:0",
                    "-vn",
                    "-ac",
                    "1",
                    "-ar",
                    "24000",
                    "-f",
                    "s16le",
                    "pipe:1",
                ]
            )
            if not data or len(data) % 2:
                raise ValueError(src.name)
            target.writeframesraw(data)


def analyze(path, duration, precise, report, speakers=0, language=None, device="cpu"):
    from .native_audio import silence_ranges, speech_samples

    if precise:
        import numpy as np

        from .speech import precise_ranges

        samples = speech_samples(path)
        if samples is None:
            raw = run(FF + ["-i", str(path), "-ar", "16000", "-f", "s16le", "pipe:1"])
            samples = np.frombuffer(raw, "<i2").astype("float32")
            samples *= 1 / 32768
            del raw
        return precise_ranges(samples, report, speakers, language, device)
    ranges = silence_ranges(path, duration)
    if ranges is None:
        filters = r"silencedetect=n=-35dB:d=0.6,ametadata=mode=print:file='pipe\:1'"
        raw = run(FF + ["-progress", "pipe:1", "-i", str(path), "-af", filters, "-f", "null", "-"])
        ranges = _speech_ranges(iter(raw.splitlines()), round(duration * 1e6))
    return [{"start_us": a, "end_us": b} for a, b in ranges], []


def trim_audio(path, percent, report):
    """Keep the beginning of the private, decoded PCM file, to the nearest frame."""
    clipped = path.with_suffix(".trim.wav")
    with wave.open(str(path)) as src, wave.open(str(clipped), "wb") as target:
        rate = src.getframerate()
        frames = max(1, round(src.getnframes() * percent / 100))
        target.setparams(src.getparams())
        target.setnframes(frames)
        details = {"original": src.getnframes() / rate, "duration": frames / rate}
        stage(report, "trim", 0, **details)
        while src.tell() < frames:
            data = src.readframes(min(frames - src.tell(), 1024 * 1024))
            if not data:
                raise ValueError("Piste incomplète / Incomplete track")
            target.writeframesraw(data)
            stage(report, "trim", 100 * src.tell() / frames, **details)
    clipped.replace(path)
    return frames / rate


def _prepare_speech(online, precise, device, install_speech):
    # Keep model and array imports off the simple PCM and silence paths.
    if can_preload(online, precise, device, install_speech):
        from .preload import prepare

        return prepare()
    return nullcontext()


def extract(
    folder,
    source,
    report,
    *,
    precise=True,
    track=0,
    start=0,
    seconds=0,
    speakers=0,
    language=None,
    install_speech=False,
    percent=100,
    device="cpu",
    fingerprints=None,
):
    if type(percent) is not int or not 1 <= percent <= 100:
        raise ValueError("Pourcentage attendu / Expected percentage (1–100)")
    online = source.startswith(("https://", "http://"))
    with _prepare_speech(online, precise, device, install_speech):
        if online:
            stage(report, "download")
            path, label = download(source, folder, report)
        else:
            path, label = Path(source).resolve(), Path(source).name
        stage(report, "probe")
        info = probe_data(path)
        if track < 0 or track >= len(info["streams"]):
            raise ValueError("Piste invalide / Bad track")
        audio = folder / "Source" / "audio.wav"
        audio.parent.mkdir()
        try:
            length = float(info["streams"][track].get("duration") or info.get("format", {}).get("duration", 0))
        except (TypeError, ValueError):
            length = 0
        expected = max(0, length - start)
        if seconds:
            expected = min(expected or seconds, seconds)
        duration = decode(path, audio, track, start, seconds, report=report, duration=expected)
        if percent < 100:
            duration = trim_audio(audio, percent, report)
        if online:
            path.unlink()
        if precise and install_speech:
            from .models import install

            stage(report, "models")
            install("speech", lambda n, name: stage(report, "models", min(n, 99), file=Path(name).name))
        stage(report, "loading" if precise else "silence", duration=duration)
        rows, overlaps = analyze(audio, duration, precise, report, speakers, language, device)
    # Resampling the 24 kHz WAV to 16 kHz can pad the last analysis frame.
    # Keep both the manifest and excluded intervals inside the selected PCM.
    end_us = round(duration * 1_000_000)
    overlaps = [(a, min(b, duration)) for a, b in overlaps if a < duration]
    stage(report, "write", 0, index=0, count=len(rows))
    with wave.open(str(audio)) as f:
        rate = f.getframerate()
        for i, row in enumerate(rows, 1):
            row["end_us"] = min(row["end_us"], end_us)
            first, last = (round(row[k] * rate / 1e6) for k in ("start_us", "end_us"))
            f.setpos(first)
            data = f.readframes(last - first)
            if not data:
                raise ValueError("Audio vide / Empty audio")
            name = f"Phrase-{i:04d}.wav"
            with (folder / name).open("w+b") as stream:
                with wave.open(stream, "wb") as out:
                    out.setparams((1, 2, rate, 0, "NONE", ""))
                    out.writeframes(data)
                if fingerprints is not None:
                    fingerprints[name] = staged_digest(stream)
            row.update(
                path=name,
                source=label,
                duration_s=len(data) / (2 * rate),
                start_us=row["start_us"] + round(start * 1e6),
                end_us=row["end_us"] + round(start * 1e6),
            )
            if i % max(1, len(rows) // 200) == 0 or i == len(rows):
                stage(report, "write", 100 * i / len(rows), index=i, count=len(rows))
    return rows, [[a + start, b + start] for a, b in overlaps]
