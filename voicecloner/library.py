"""SQLite is authoritative. Manifests and published WAVs can be regenerated."""

import json
import os
import re
import sqlite3
from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory

from . import media
from .config import HOME, digest, safe, staged_digest, uid, write_json
from .progress import stage


def _copy_digest(source, dest, expected=None):
    """Verify the staged bytes against a known hash or the exact stream copied."""
    original = sha256() if expected is None else None
    with dest.open("x+b") as output:
        while block := source.read(1024 * 1024):
            if original is not None:
                original.update(block)
            output.write(block)
        actual = staged_digest(output)
    if actual != (original.hexdigest() if original is not None else expected):
        raise OSError(Path(source.name).name)
    return actual


def _already_published(dest, expected):
    if not dest.exists():
        return False
    if dest.is_symlink() or digest(dest) != expected:
        raise FileExistsError(str(dest))
    return True


def copy_checked(source, dest, expected):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if _already_published(dest, expected):
        return
    with TemporaryDirectory(dir=dest.parent) as tmp:
        staged = Path(tmp) / "copy"
        with open(source, "rb") as stream:
            _copy_digest(stream, staged, expected)
        os.link(staged, dest)


def store_picture(folder, source):
    if not source:
        return ""
    from .pictures import read_picture

    src = Path(source)
    read_picture(src)
    fingerprint = digest(src)
    name = f"avatar-{fingerprint}{src.suffix.lower()}"
    copy_checked(src, folder / name, fingerprint)
    return name


def discard_picture(folder, name):
    if not name or Path(name).name != name or not name.startswith("avatar-"):
        return
    path = folder / name
    if path.is_file() and not path.is_symlink() and path.stem == "avatar-" + digest(path):
        path.unlink()


def wav_duration(source):
    from .native_audio import pcm_duration

    duration = pcm_duration(source)
    if duration is not None:
        return duration
    import soundfile as sf

    if hasattr(source, "seek"):
        source.seek(0)
    return sf.info(source).duration


class Library:
    def __init__(self, root=HOME, *, migrate_profiles=True):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS people(id TEXT PRIMARY KEY, name TEXT, portrait TEXT,
                    reference TEXT, active INTEGER DEFAULT 1, counter INTEGER DEFAULT 0);
                CREATE TABLE IF NOT EXISTS locations(id TEXT PRIMARY KEY, parent TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, name TEXT, state TEXT);
                CREATE TABLE IF NOT EXISTS voice_details(id TEXT PRIMARY KEY, alias TEXT, avatar TEXT);
                CREATE TABLE IF NOT EXISTS voices(id TEXT PRIMARY KEY, person TEXT, version INTEGER,
                    metadata TEXT, UNIQUE(person,version));
            """)
            columns = {r[1] for r in db.execute("PRAGMA table_info(people)")}
            for column in ("directory", "moving_to"):
                if column not in columns:
                    db.execute(f"ALTER TABLE people ADD COLUMN {column} TEXT")
            pending = list(
                db.execute("SELECT id,name FROM people WHERE directory IS NULL OR moving_to IS NOT NULL")
            )
        if migrate_profiles:
            for person, name in pending:
                self._move_profile(person, name)

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.root / "library.sqlite", timeout=3)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            yield db

    def rows(self, sql, *args):
        with self.db() as db:
            return [dict(row) for row in db.execute(sql, args)]

    def people(self):
        return {r["id"]: r for r in self.rows("SELECT * FROM people WHERE active ORDER BY rowid")}

    def folder(self, person):
        with closing(sqlite3.connect(self.root / "library.sqlite")) as db:
            row = db.execute("SELECT directory FROM people WHERE id=?", (person,)).fetchone()
        if not row:
            raise ValueError("Fiche introuvable / Unknown person")
        return self._profile_path(row[0] or person)

    def _profile_path(self, directory):
        parent = self.root / "People"
        path = parent / directory
        if not directory or directory in (".", "..") or path.name != directory or path.resolve() != path:
            raise ValueError("Dossier de personne invalide / Invalid profile folder")
        return path

    def new_folder(self, name):
        """Preserve the display name and reserve Windows device names on every OS."""
        import unicodedata

        clean = (
            re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", unicodedata.normalize("NFC", name)).strip(" .")
            or "Personne"
        )
        if PureWindowsPath(clean).is_reserved():
            clean = "_" + clean
        parent = self.root / "People"
        parent.mkdir(exist_ok=True)
        used = {p.name.casefold() for p in parent.iterdir()}
        used.update(
            row["directory"].casefold()
            for row in self.rows("SELECT directory FROM people WHERE directory IS NOT NULL")
        )
        candidate = clean
        number = 1
        while candidate.casefold() in used:
            number += 1
            candidate = f"{clean} ({number})"
        return self._profile_path(candidate)

    def _move_profile(self, person, name):
        """Journal the destination before renaming. Recover either side of an interrupted move."""
        row = self.people()[person]
        old = self._profile_path(row["directory"] or person)
        target = self._profile_path(row["moving_to"]) if row["moving_to"] else self.new_folder(name)
        if not row["moving_to"]:
            with self.db() as db:
                db.execute("UPDATE people SET moving_to=? WHERE id=?", (target.name, person))
        changed = []
        with self.db() as db:
            if old.exists():
                if target.exists():
                    raise FileExistsError(target)
                old.rename(target)
            (target / "WAV").mkdir(parents=True, exist_ok=True)
            db.execute(
                "UPDATE people SET directory=?, moving_to=NULL, name=? WHERE id=?",
                (target.name, name, person),
            )
            before = f"People/{old.name}/WAV/"
            after = f"People/{target.name}/WAV/"

            def moved(value):
                return after + value[len(before) :] if value and value.startswith(before) else value

            for record in db.execute("SELECT state FROM projects").fetchall():
                state = json.loads(record[0])
                paths = [c["published"] for c in state["clips"]] + (state["plan"] or [])
                if not any(path and path.startswith(before) for path in paths):
                    continue
                for c in state["clips"]:
                    c["published"] = moved(c["published"])
                if state["plan"] is not None:
                    state["plan"] = [moved(path) for path in state["plan"]]
                self._write(db, state)
                changed.append(state)
        for state in changed:
            if self.project_dir(state["id"]).is_dir():
                self.manifest(state)

    def save(self, name, portrait=None, reference=None, person=None):
        import unicodedata

        name = unicodedata.normalize("NFC", name.strip())
        if not name or len(name) > 60:
            raise ValueError("Nom / Name · 1–60")
        if person and person not in self.people():
            raise ValueError(person)
        key = person or uid()
        folder = self.folder(key) if person else self.new_folder(name)
        (folder / "WAV").mkdir(parents=True, exist_ok=True)
        previous = self.people().get(key, {})
        changes = {}
        for field, path in (("portrait", portrait), ("reference", reference)):
            value = previous.get(field, "")
            if path:
                src = Path(path)
                if field == "reference":
                    if src.suffix.lower() != ".wav" or wav_duration(src) <= 0:
                        raise ValueError("WAV ?")
                else:
                    from .pictures import read_picture

                    read_picture(src)
                h = digest(src)
                value = f"{field}-{h[:16]}{src.suffix.lower()}"
                copy_checked(src, folder / value, h)
            elif path == "":
                value = ""
            changes[field] = value
        with self.db() as db:
            db.execute(
                """INSERT INTO people(id,name,portrait,reference,directory) VALUES (?,?,?,?,?)
                        ON CONFLICT(id) DO UPDATE SET name=excluded.name, portrait=excluded.portrait,
                        reference=excluded.reference""",
                (key, name, changes["portrait"], changes["reference"], folder.name),
            )
        if person and previous["name"] != name:
            self._move_profile(key, name)
        return key

    def remove_person(self, key):
        folder = self.folder(key)
        if any(v["person"] == key for v in self.voices()):
            raise ValueError("Retirez ses voix / Remove linked voices first")
        with self.db() as db:
            for row in db.execute("SELECT state FROM projects"):
                s = json.loads(row[0])
                if s["plan"] is not None or any(c["person"] == key for c in s["clips"]):
                    raise ValueError("Corrigez et validez les lots liés / Review linked batches first")
                if key in s["active"]:
                    s["active"].remove(key)
                    self._write(db, s)
            db.execute("DELETE FROM people WHERE id=?", (key,))
        for p in folder.glob("*-*.*"):
            if (
                p.name.startswith(("portrait-", "reference-"))
                and p.is_file()
                and not p.is_symlink()
                and p.stem.split("-")[-1] == digest(p)[:16]
            ):
                p.unlink()

    def projects(self):
        return self.rows("SELECT id,name FROM projects ORDER BY rowid DESC")

    def project_dir(self, key):
        # Validation may already hold a write transaction. This lookup is read-only.
        with closing(sqlite3.connect(self.root / "library.sqlite")) as db:
            row = db.execute("SELECT parent FROM locations WHERE id=?", (key,)).fetchone()
        parent = Path(row[0]) if row else self.root
        return safe(parent, "Phrases-" + key)

    def import_batch(self, source, report=lambda *_: None, *, destination=None, **options):
        direct = not str(source).startswith(("https://", "http://")) and Path(source).is_dir()
        title = Path(source).name if not str(source).startswith("http") else media.youtube_video_id(source)
        parent = Path(destination).resolve() if destination else self.root
        if not parent.is_dir() or (destination and direct):
            raise ValueError("Dossier de sortie invalide / Invalid output folder")
        with TemporaryDirectory(dir=parent, prefix=".batch-") as tmp:
            folder = Path(tmp) / "clips"
            folder.mkdir()
            fingerprints = {}
            if direct:
                items = media.scan_exports(source)
                identity = sha256(os.path.normcase(str(Path(source).resolve())).encode())
                rows, overlaps = [], []
                manifest = Path(source) / "manifest.json"
                meta = {}
                if manifest.is_file():
                    data = json.loads(manifest.read_text(encoding="utf-8-sig"))
                    if isinstance(data, dict) and data.get("schema") == 1:
                        meta = {r["path"]: r for r in data["clips"]}
                        overlaps = data.get("excluded_s", [])
                for i, path in enumerate(items, 1):
                    report(i * 90 // len(items), path.name)
                    identity.update(path.name.encode())
                    name = f"Phrase-{i:04d}.wav"
                    dest = folder / name
                    if path.suffix.lower() == ".wav":
                        with path.open("rb") as stream:
                            length = wav_duration(stream)
                            if length <= 0:
                                raise ValueError(path.name)
                            stream.seek(0)
                            fingerprints[name] = _copy_digest(stream, dest)
                        identity.update(fingerprints[name].encode())
                    else:
                        identity.update(digest(path).encode())
                        length = media.decode(path, dest)
                    extra = meta.get(path.relative_to(source).as_posix(), {})
                    rows.append(
                        dict(
                            path=name,
                            source=extra.get("source", path.name),
                            duration_s=length,
                            **{k: extra.get(k) for k in ("text", "speaker", "start_us", "end_us", "review")},
                        )
                    )
                key = identity.hexdigest()[:32]
            else:
                key = uid()
                rows, overlaps = media.extract(folder, str(source), report, fingerprints=fingerprints, **options)
            if not rows:
                raise ValueError("Aucun extrait / No clips")
            if not direct:
                stage(report, "finalize", 0, count=len(rows))
            for i, clip in enumerate(rows, 1):
                clip.update(
                    id=f"{key}-{i:04d}",
                    batch_id=key,
                    status="pending",
                    person=None,
                    published=None,
                    sha256=fingerprints.get(clip["path"]) or digest(folder / clip["path"]),
                )
                if not direct and (i % 25 == 0 or i == len(rows)):
                    stage(report, "finalize", 90 * i / len(rows), count=len(rows))
            s = {
                "id": key,
                "name": title,
                "revision": 0,
                "cursor": 0,
                "history": [],
                "plan": None,
                "clips": rows,
                "excluded_s": overlaps,
                "active": list(self.people())[:10],
                "validated": False,
                "schema": 1,
            }
            self.manifest(s, folder)
            with self.db() as db:
                if db.execute("SELECT 1 FROM projects WHERE id=?", (key,)).fetchone():
                    return key
                if parent != self.root:
                    db.execute("INSERT INTO locations VALUES(?,?)", (key, str(parent)))
                dest = parent / ("Phrases-" + key)
                if dest.exists():
                    raise FileExistsError(dest)
                folder.rename(dest)
                db.execute("INSERT INTO projects VALUES(?,?,?)", (key, title, json.dumps(s)))
        return key

    def manifest(self, s, folder=None):
        import csv

        folder = folder or self.project_dir(s["id"])
        write_json(folder / "manifest.json", s)
        pending = folder / (uid() + ".tmp")
        fields = [
            "batch_id",
            "id",
            "source",
            "path",
            "start_us",
            "end_us",
            "duration_s",
            "speaker",
            "text",
            "review",
            "person",
            "status",
            "published",
            "sha256",
        ]
        with pending.open("w", newline="", encoding="utf-8-sig") as file:
            table = csv.DictWriter(file, fields, extrasaction="ignore")
            table.writeheader()
            for clip in s["clips"]:
                table.writerow(
                    {
                        k: ("'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v)
                        for k, v in clip.items()
                    }
                )
        pending.replace(folder / "manifest.csv")

    def load(self, key):
        return json.loads(self.rows("SELECT state FROM projects WHERE id=?", key)[0]["state"])

    @staticmethod
    def _write(db, s):
        s["revision"] += 1
        db.execute("UPDATE projects SET state=? WHERE id=?", (json.dumps(s), s["id"]))

    @staticmethod
    def _check(db, key, revision):
        s = json.loads(db.execute("SELECT state FROM projects WHERE id=?", (key,)).fetchone()[0])
        if s["revision"] != revision or s["plan"] is not None:
            raise ValueError("Rechargez ou reprenez la validation / Reload or resume validation")
        return s

    def edit(self, key, revision, action, value=None, heard=None):
        with self.db() as db:
            s = self._check(db, key, revision)
            clips, pos = s["clips"], s["cursor"]
            if action in ("active", "assign"):
                people = {row[0] for row in db.execute("SELECT id FROM people WHERE active")}
            if action == "active":
                if not set(value) <= people or len(value) > 10:
                    raise ValueError("10 maximum")
                s["active"] = value
            elif action == "go":
                if value not in range(len(clips)):
                    raise ValueError(str(value))
                s["cursor"] = value
            else:
                if pos is None:
                    raise ValueError("Fin / End")
                clip = clips[pos]
                if action == "restore" and clip["status"] == "rejected":
                    clip.update(person=None, status="pending")
                elif action in ("assign", "reject") and heard == clip["id"] and clip["status"] != "rejected":
                    if action == "assign" and (value not in s["active"] or value not in people):
                        raise ValueError("Personne inactive / Inactive person")
                    clip.update(
                        person=value if action == "assign" else None,
                        status="assigned" if action == "assign" else "rejected",
                    )
                    order = ((pos + i) % len(clips) for i in range(1, len(clips)))
                    s["cursor"] = next((i for i in order if clips[i]["status"] == "pending"), None)
                else:
                    raise ValueError("Écoute requise / Listen first")
                s["history"].append([revision, pos, action, clip["person"]])
                s["validated"] = False
            self._write(db, s)
        return s

    def validate(self, key, revision, report=lambda *_: None):
        with self.db() as db:
            s = json.loads(db.execute("SELECT state FROM projects WHERE id=?", (key,)).fetchone()[0])
            if s["revision"] != revision:
                raise ValueError("Rechargez le lot / Reload the batch")
            if not any(c["status"] != "pending" or c["published"] for c in s["clips"]):
                raise ValueError("Classez au moins un extrait / Review at least one clip")
            source = self.project_dir(key)
            if s["plan"] is None:
                plan = []
                folders = dict(db.execute("SELECT id,COALESCE(directory,id) FROM people"))
                if not source.is_dir():
                    raise FileNotFoundError(source)
                for c in s["clips"]:
                    target = f"People/{folders[c['person']]}/WAV/{c['id']}.wav" if c["person"] else None
                    if (
                        target
                        and not (source / c["path"]).is_file()
                        and not safe(self.root, target).is_file()
                    ):
                        raise FileNotFoundError(source / c["path"])
                    if target and target != c["published"] and safe(self.root, target).exists():
                        raise FileExistsError(target)
                    plan.append(target)
                s["plan"] = plan
                self._write(db, s)
        for i, (clip, target) in enumerate(zip(s["clips"], s["plan"], strict=True)):
            report(i * 95 // len(s["clips"]), clip["path"])
            if target:
                copy_checked(source / clip["path"], safe(self.root, target), clip["sha256"])
            old = clip["published"]
            if old and old != target:
                p = safe(self.root, old)
                if p.exists():
                    if digest(p) != clip["sha256"]:
                        raise FileExistsError(old)
                    p.unlink()
            clip["published"] = target
        s.update(plan=None, validated=all(c["status"] != "pending" for c in s["clips"]))
        with self.db() as db:
            self._write(db, s)
            self.manifest(s)
        return key

    def assemble(self, person, selected, report):
        folder = self.folder(person)
        selected = set(selected)
        paths = [p for p in media.ordered_audio_files(folder / "WAV") if p.name in selected]
        with TemporaryDirectory(dir=folder) as temp:
            path = Path(temp) / "reference.wav"
            media.concatenate(paths, path, report)
            # The assembled WAV is already private and on the target volume. Link
            # only this verified staging file, never one of the user's originals.
            if wav_duration(path) <= 0:
                raise ValueError("WAV ?")
            fingerprint = digest(path)
            name = f"reference-{fingerprint[:16]}.wav"
            with self.db() as db:
                updated = db.execute(
                    "UPDATE people SET reference=? WHERE id=? AND active AND COALESCE(directory,id)=?",
                    (name, person, folder.name),
                )
                if updated.rowcount != 1:
                    raise ValueError("Fiche introuvable / Unknown person")
                if not _already_published(folder / name, fingerprint):
                    os.link(path, folder / name)
        return person

    def voices(self):
        return self.rows(
            "SELECT v.*, d.alias, d.avatar FROM voices v LEFT JOIN voice_details d ON d.id=v.id ORDER BY v.rowid DESC"
        )

    def update_voice(self, key, alias, portrait=None):
        """None keeps the current picture, an empty string returns to the person's portrait."""
        row = next(v for v in self.voices() if v["id"] == key)
        folder = safe(self.root, f"Voices/{key}")
        previous = row["avatar"] or ""
        avatar = previous if portrait is None else store_picture(folder, portrait)
        with self.db() as db:
            db.execute(
                "INSERT OR REPLACE INTO voice_details VALUES (?,?,?)", (key, alias.strip()[:60], avatar)
            )
        if previous != avatar:
            discard_picture(folder, previous)

    def clone(self, person, start, seconds, authorized, device, report, alias="", portrait=None):
        from .engine import run

        if not authorized:
            raise ValueError("Consentement requis / Consent required")
        p = self.people()[person]
        ref = safe(self.folder(person), p["reference"])
        key = uid()
        parent = self.root / "Voices"
        parent.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=parent) as tmp:
            dst = Path(tmp) / key
            dst.mkdir()
            avatar = store_picture(dst, portrait)
            info = run("clone", dst, report, reference=ref, start=start, seconds=seconds, device=device)
            with self.db() as db:
                n = db.execute("SELECT counter FROM people WHERE id=?", (person,)).fetchone()[0] + 1
                info.update(person=person, reference=p["reference"], authorized=True, voice=key, revision=n)
                write_json(dst / "metadata.json", info)
                db.execute("INSERT INTO voice_details VALUES (?,?,?)", (key, alias.strip()[:60], avatar))
                dst.rename(parent / key)
                db.execute("UPDATE people SET counter=? WHERE id=?", (n, person))
                db.execute("INSERT INTO voices VALUES(?,?,?,?)", (key, person, n, json.dumps(info)))
        return key

    def remove_voice(self, key):
        voice = next(v for v in self.voices() if v["id"] == key)
        folder = safe(self.root / "Voices", voice["id"])
        discard_picture(folder, voice["avatar"])
        for name in ("conditionals.pt", "sample.wav", "metadata.json"):
            (folder / name).unlink(missing_ok=True)
        with self.db() as db:
            db.execute("DELETE FROM voice_details WHERE id=?", (key,))
            db.execute("DELETE FROM voices WHERE id=?", (key,))

    def render(self, op, voice, report, **kwargs):
        from .engine import run

        row = next(v for v in self.voices() if v["id"] == voice)
        conds = self.root / "Voices" / voice / "conditionals.pt"
        if digest(conds) != json.loads(row["metadata"])["archive_sha256"]:
            raise ValueError("Archive altérée / Damaged archive")
        out = self.root / "Studio"
        out.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=out) as tmp:
            folder = Path(tmp) / uid()
            folder.mkdir()
            info = run(op, folder, report, conditions=conds, **kwargs)
            info.update(voice=voice, voice_version=row["version"], person=row["person"])
            write_json(folder / "result.json", info)
            folder.rename(out / folder.name)
            return str(out / folder.name / "result.wav")
