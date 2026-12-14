"""Stockage par jour en CSV compressé : <racine>/<table>/<AAAA>/<AAAA-MM-JJ>.csv.gz

Tables : courses, partants, cotes (relevés pré-course), paper (signaux en conditions réelles).
Fichiers gzip déterministes (mtime=0) pour éviter les faux changements dans Git.
"""

from __future__ import annotations

import gzip
import io
import os
from datetime import date
from pathlib import Path

import pandas as pd

TABLES = ("courses", "partants", "cotes", "paper", "zeturf", "couples", "sl", "offline", "matrice_cg", "cotes_couples", "cotes_cg")


def racine_par_defaut() -> Path:
    return Path(os.environ.get("TURF_DATA_DIR", "data"))


class Store:
    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root) if root else racine_par_defaut()

    def path(self, table: str, d: date) -> Path:
        return self.root / table / f"{d.year:04d}" / f"{d.isoformat()}.csv.gz"

    def exists(self, table: str, d: date) -> bool:
        return self.path(table, d).exists()

    def write(self, table: str, d: date, df: pd.DataFrame) -> Path:
        p = self.path(table, d)
        p.parent.mkdir(parents=True, exist_ok=True)
        text = df.to_csv(index=False)
        buf = io.BytesIO()
        with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0, compresslevel=9) as gz:
            gz.write(text.encode("utf-8"))
        tmp = p.with_name(f"{p.name}.{os.getpid()}.tmp")  # unique : écritures concurrentes sûres
        tmp.write_bytes(buf.getvalue())
        tmp.replace(p)
        return p

    def append(self, table: str, d: date, df: pd.DataFrame) -> Path:
        old = self.read(table, d)
        if old is not None and not old.empty:
            df = pd.concat([old, df], ignore_index=True)
        return self.write(table, d, df)

    def read(self, table: str, d: date) -> pd.DataFrame | None:
        p = self.path(table, d)
        if not p.exists():
            return None
        return pd.read_csv(p, low_memory=False)

    def days(self, table: str) -> list[date]:
        base = self.root / table
        if not base.exists():
            return []
        out = []
        for f in base.glob("*/*.csv.gz"):
            try:
                out.append(date.fromisoformat(f.name[:10]))
            except ValueError:
                continue
        return sorted(out)

    def read_range(self, table: str, start: date | None = None, end: date | None = None) -> pd.DataFrame:
        frames = []
        for d in self.days(table):
            if (start and d < start) or (end and d > end):
                continue
            df = self.read(table, d)
            if df is not None and not df.empty:
                frames.append(df)
        if not frames:
            return pd.DataFrame()
        return pd.concat(frames, ignore_index=True)
