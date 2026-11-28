#!/usr/bin/env python3
"""Backup consistente do SQLite, com verificação e retenção.

Uso manual:  python3 scripts/backup.py
Agendado:    launchd, todo dia às 03:15 (ver scripts/service.sh)
"""
import glob
import json
import os
import sqlite3
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import CFG  # noqa: E402


def main():
    src_path = CFG.db_path
    if not os.path.exists(src_path):
        print(json.dumps({"ok": False, "error": "db_not_found", "path": src_path}))
        return 1

    backup_dir = os.environ.get("BACKUP_DIR") or os.path.join(
        os.path.dirname(src_path), "backups")
    os.makedirs(backup_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    dest = os.path.join(backup_dir, "mila-%s.db" % stamp)

    # API de backup do SQLite: snapshot consistente mesmo com o app escrevendo.
    src = sqlite3.connect(src_path, timeout=30)
    dst = sqlite3.connect(dest)
    try:
        with dst:
            src.backup(dst)
    finally:
        dst.close()
        src.close()

    check = sqlite3.connect(dest)
    try:
        integrity = check.execute("PRAGMA integrity_check").fetchone()[0]
        counts = {
            "companies": check.execute("SELECT COUNT(*) FROM companies").fetchone()[0],
            "people": check.execute("SELECT COUNT(*) FROM people").fetchone()[0],
            "messages": check.execute("SELECT COUNT(*) FROM messages").fetchone()[0],
        }
        # O backup herda o modo WAL do banco de origem. Converte para um arquivo
        # único e autocontido, sem -wal/-shm pendurados.
        check.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        check.execute("PRAGMA journal_mode=DELETE")
    finally:
        check.close()
    for suffix in ("-wal", "-shm"):
        sidecar = dest + suffix
        if os.path.exists(sidecar):
            os.remove(sidecar)

    if integrity != "ok":
        os.remove(dest)
        print(json.dumps({"ok": False, "error": "integrity_check: " + integrity}))
        return 1

    keep = int(os.environ.get("BACKUP_KEEP", "14"))
    files = sorted(glob.glob(os.path.join(backup_dir, "mila-*.db")))
    removed = []
    if keep > 0:
        for old in files[:-keep]:
            for path in (old, old + "-wal", old + "-shm"):
                if os.path.exists(path):
                    os.remove(path)
            removed.append(os.path.basename(old))

    print(json.dumps({
        "ok": True,
        "file": dest,
        "bytes": os.path.getsize(dest),
        "integrity": integrity,
        "counts": counts,
        "kept": len(files) - len(removed),
        "removed": removed,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
