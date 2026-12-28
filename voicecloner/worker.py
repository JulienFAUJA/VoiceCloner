import json
import sys
from contextlib import nullcontext, redirect_stdout
from pathlib import Path

from . import config, media
from .config import HOME, uid
from .library import Library, copy_checked


def dispatch(request, report):
    if request.get("op") == "warmup":
        from .engine import load_model

        model = load_model("clone", request["device"], report)
        # Initialize librosa's lazy audio module before the first reference.
        from librosa import load  # noqa: F401 - force the lazy import without opening any audio

        return model.device
    # Only the desktop which owns the session may rename legacy folders.
    # A worker can be launched by a still-open desktop from a previous build.
    lib = Library(migrate_profiles=False)
    op = request.pop("op")
    if op in {"import_voice", "export_voice"}:
        from .exchange import export_voice, import_voice

        report(10, "VoiceCloner · .vcln")
        return (import_voice if op == "import_voice" else export_voice)(lib, **request)
    if op == "probe":
        return media.probe(**request)
    if op == "install":
        from . import models

        return models.install(report=report, **request)
    if op in {"import_batch", "validate", "assemble", "clone"}:
        return getattr(lib, op)(report=report, **request)
    if op in {"convert", "tts"}:
        return lib.render(op, report=report, **request)
    if op == "preview":
        out = HOME / "temp" / (uid() + ".wav")
        media.decode(dest=out, **request)
        return str(out)
    if op == "export":
        src = Path(request["source"])
        dest = Path(request["destination"]).with_suffix(".wav")
        side = dest.with_suffix(".json")
        if dest.exists() or side.exists():
            raise FileExistsError(str(dest))
        info = json.loads(src.with_suffix(".json").read_text(encoding="utf-8"))
        copy_checked(src, dest, info["sha256"])
        try:
            with side.open("x", encoding="utf-8") as file:
                json.dump(info, file, indent=2)
        except Exception:
            dest.unlink()
            raise
        return str(dest)
    if op == "audit":
        import site

        return {"executable": sys.executable, "paths": sys.path, "user": site.ENABLE_USER_SITE}
    raise ValueError(op)


def _import_cores(request):
    """Affinity belongs to the single-use worker, never the desktop or a Library caller."""
    if request.get("op") == "import_batch" and config.can_preload(
        str(request.get("source", "")).startswith(("https://", "http://")),
        request.get("precise", True),
        request.get("device", "cpu"),
        request.get("install_speech", False),
    ):
        from .cores import physical

        return physical(config.SPEECH_THREADS)
    return nullcontext()


def main(persistent=False):
    def event(**fields):
        print(json.dumps(fields), file=sys.__stdout__, flush=True)

    with redirect_stdout(sys.stderr):
        for line in sys.stdin:
            try:
                request = json.loads(line)
                if persistent and request.get("op") not in {"warmup", "clone", "convert", "tts"}:
                    raise ValueError("Invalid voice operation")
                with _import_cores(request):
                    result = dispatch(request, lambda n, msg: event(progress=int(n), message=msg))
                event(result=result)
            except Exception as exc:  # noqa: BLE001 - Serialize every library error at the process boundary.
                import traceback

                traceback.print_exc()
                event(error=str(exc) or type(exc).__name__)
                return 1
            if not persistent:
                break
    return 0
