"""Session folders for FeltPulse. Does not write the live spin CSV."""

from __future__ import annotations

import csv
import json
import os
from datetime import datetime


def save_session(folder: str, spins: list[int], suggestion: dict | None, scores: list[dict]) -> str:
    os.makedirs(folder, exist_ok=True)
    spins_path = os.path.join(folder, "spins.csv")
    with open(spins_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["spin_index", "number"])
        for index, number in enumerate(spins, start=1):
            writer.writerow([index, int(number)])
    with open(os.path.join(folder, "prediction.json"), "w", encoding="utf-8") as handle:
        json.dump(suggestion or {"action": "SKIP"}, handle, indent=2)
    with open(os.path.join(folder, "results.json"), "w", encoding="utf-8") as handle:
        json.dump(scores, handle, indent=2)
    with open(os.path.join(folder, "meta.json"), "w", encoding="utf-8") as handle:
        json.dump({
            "saved": datetime.now().isoformat(timespec="seconds"),
            "spins": len(spins),
            "note": "Display-only session. Not a forecast.",
        }, handle, indent=2)
    return folder


def list_sessions(root: str) -> list[str]:
    if not os.path.isdir(root):
        return []
    names = []
    for name in os.listdir(root):
        if os.path.isdir(os.path.join(root, name)):
            names.append(name)
    names.sort()
    return names
