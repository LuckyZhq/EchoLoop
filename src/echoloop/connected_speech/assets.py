"""Lazy readers for pronunciation assets bundled with connected speech."""
from __future__ import annotations

import csv
import re
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"
CMU_PATH = DATA_DIR / "cmudict.dict"
BRITISH_PATH = DATA_DIR / "britfone.main.3.0.1.csv"
HOMOGRAPH_PATH = DATA_DIR / "homographs.en"
WEIGHTS_PATH = DATA_DIR / "checkpoint20.npz"
STRONG_CITATION = frozenset("a an and but or of to for from at as than that can could would should must have has had was were do does am are he him his her them us you your some there".split())
_VARIANT = re.compile(r"\(\d+\)$")


def _phones(value: str) -> list[str]:
    return value.strip().split()


@lru_cache(maxsize=1)
def load_assets() -> dict:
    cmu: dict[str, list[list[str]]] = {}
    if CMU_PATH.is_file():
        with CMU_PATH.open(encoding="utf-8", errors="replace") as source:
            for line in source:
                fields = line.strip().split()
                if len(fields) > 1:
                    key = _VARIANT.sub("", fields[0].lower())
                    cmu.setdefault(key, []).append(fields[1:])
    british: dict[str, list[list[str]]] = {}
    if BRITISH_PATH.is_file():
        with BRITISH_PATH.open(encoding="utf-8-sig", newline="", errors="replace") as source:
            for row in csv.reader(source):
                if len(row) >= 2:
                    key = _VARIANT.sub("", row[0].strip().lower())
                    phones = _phones(row[1])
                    if key and phones:
                        british.setdefault(key, []).append(phones)
    homographs: dict[str, list[dict[str, str]]] = {}
    if HOMOGRAPH_PATH.is_file():
        with HOMOGRAPH_PATH.open(encoding="utf-8", errors="replace") as source:
            for line in source:
                fields = line.strip().split("|")
                if len(fields) == 4 and not line.startswith("#"):
                    key, first, second, pos = fields
                    homographs.setdefault(key.lower(), []).append(
                        {"first": first.split(), "second": second.split(), "pos": pos.upper()}
                    )
    return {"cmu": cmu, "british": british, "homographs": homographs,
            "g2p_weights": load_g2p_weights()}


def require_assets(accent: str, loaded: dict | None = None) -> None:
    """Reject missing required dictionaries without requiring the optional model."""
    loaded = load_assets() if loaded is None else loaded
    required = [("cmu", CMU_PATH), ("homographs", HOMOGRAPH_PATH)]
    if accent.lower() == "en-gb":
        required.append(("british", BRITISH_PATH))
    missing = [str(path) for key, path in required if not loaded.get(key)]
    if missing:
        raise FileNotFoundError("语流读音必需资源缺失或不可读取：" + "、".join(missing) +
                                "。请恢复应用数据文件后重启 EchoLoop。")


@lru_cache(maxsize=1)
def load_g2p_weights():
    """Load the optional NumPy checkpoint when available."""
    if not WEIGHTS_PATH.is_file():
        return None
    try:
        import numpy as np

        with np.load(WEIGHTS_PATH, allow_pickle=False) as archive:
            return {name: archive[name] for name in archive.files}
    except (ImportError, OSError, ValueError):
        return None


def citation_pronunciation(word: str, variants: list[list[str]]) -> list[str] | None:
    if not variants:
        return None
    if word.lower() in STRONG_CITATION:
        for phones in variants:
            if any(re.search(r"[12]$", phone) for phone in phones):
                return phones
    return variants[0]
