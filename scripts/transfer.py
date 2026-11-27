#!/usr/bin/env python3
"""Move Jobx to another computer, or keep a full copy: everything that is yours in one .zip file.

  python3 scripts/jobx.py export                          # -> applications/exports/jobx-export-<time>.zip
  python3 scripts/jobx.py import --file jobx-export-....zip [--force]

Inside: the tracker (applications, rounds, your decisions and reasons, ignored senders, recruiter emails,
scheduled emails...), profile.md, resume/, positions/, samples/, examples/, learning/ and the application folders.
Never inside: .env (your Gmail App Password). On the new computer, make .env again from .env.example.

Reading Gmail again also rebuilds most of the tracker, but not what you decided by hand
(tracked portal emails, Not selected / Not relevant, edits, ignored senders). An export keeps all of it.
"""
import shutil
import sqlite3
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

import jobx_db as db

ITEMS = ("profile.md", "resume", "positions", "samples", "examples", "learning", "applications")
SKIP_DIRS = {"__pycache__", "backups", "exports"}
DB_NAME = "applications/jobx.db"


def _skip(rel):
    """Files that never go into an export: secrets, caches, backups, the live database files, logs."""
    name = rel.name
    if any(p in SKIP_DIRS for p in rel.parts) or name == ".env" or name.endswith(".env"):
        return True
    return rel.parts[0] == "applications" and (name.startswith("jobx.db") or name == "dashboard.log")


def _count_apps(path):
    con = sqlite3.connect(path)
    try:
        return con.execute("SELECT count(*) FROM applications").fetchone()[0]
    except sqlite3.Error:
        return 0
    finally:
        con.close()


def export(out=None):
    out = Path(out) if out else db.ROOT / "applications" / "exports" / f"jobx-export-{db.now().replace(':', '-')}.zip"
    out.parent.mkdir(parents=True, exist_ok=True)
    tmpdir = Path(tempfile.mkdtemp())
    try:
        snap = tmpdir / "jobx.db"
        src, dst = db.connect(), sqlite3.connect(snap)
        src.backup(dst)  # consistent copy, even while the dashboard or the daily check is running
        dst.close(), src.close()
        n = 0
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(snap, DB_NAME)
            for item in ITEMS:
                p = db.ROOT / item
                files = [p] if p.is_file() else sorted(x for x in p.rglob("*") if x.is_file()) if p.is_dir() else []
                for f in files:
                    rel = PurePosixPath(f.relative_to(db.ROOT).as_posix())
                    if not _skip(rel) and f.resolve() != out.resolve():
                        z.write(f, str(rel))
                        n += 1
        return {"file": str(out), "applications": _count_apps(snap), "other_files": n,
                "size_kb": out.stat().st_size // 1024,
                "next": "Copy this file to the other computer (USB / your own cloud drive). It holds your personal data, "
                        "so keep it private. Your Gmail password (.env) is NOT inside."}
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def _check_names(names):
    for n in names:
        p = PurePosixPath(n)
        if n == DB_NAME or n.endswith("/"):
            continue
        if p.is_absolute() or ".." in p.parts or not p.parts or p.parts[0] not in ITEMS or _skip(p):
            raise ValueError(f"Not a Jobx export, or it was changed: unexpected file '{n}'.")
    if DB_NAME not in names:
        raise ValueError("Not a Jobx export: there is no tracker inside.")


def import_(file, force=False):
    file = Path(file).expanduser()
    if not file.exists():
        raise ValueError(f"File not found: {file}")
    have = _count_apps(db.DB_PATH) if db.DB_PATH.exists() else 0
    if have and not force:
        raise ValueError(f"The tracker on this computer already has {have} applications. Importing replaces it. "
                         f"Add --force to go ahead (a backup is made first).")
    stamp = db.now().replace(":", "-")
    with zipfile.ZipFile(file) as z:
        names = z.namelist()
        _check_names(names)
        backup = db.backup() if db.DB_PATH.exists() else None
        keep = db.ROOT / "applications" / "backups" / f"before-import-{stamp}"
        written = kept = 0
        for n in names:
            if n == DB_NAME or n.endswith("/"):
                continue
            data, dest = z.read(n), db.ROOT / n
            if dest.exists():
                if dest.read_bytes() == data:
                    continue
                (keep / n).parent.mkdir(parents=True, exist_ok=True)  # your version on this computer is kept
                shutil.copy2(dest, keep / n)
                kept += 1
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            written += 1
        tmpdir = Path(tempfile.mkdtemp())
        try:
            snap = tmpdir / "jobx.db"
            snap.write_bytes(z.read(DB_NAME))
            src, dst = sqlite3.connect(snap), db.connect()
            src.backup(dst)  # through SQLite, so it is safe even while the dashboard is open
            src.close(), dst.close()
            db.connect().close()  # adds columns that newer versions of Jobx need
            apps = _count_apps(snap)
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
    return {"applications": apps, "files_written": written, "tracker_backup": backup,
            "replaced_files_kept_in": str(keep) if kept else None,
            "next": "Make .env from .env.example (Gmail App Password), then open the dashboard."}
