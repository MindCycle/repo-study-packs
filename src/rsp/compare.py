"""Rough comparison of a generated pack with a reference pack for the same repository."""

from __future__ import annotations

from rsp.check import check_pack


def _files(pack: dict) -> set[str]:
    return {s[3] for s in pack.get("steps", [])} | {c.get("f") for c in pack.get("cards", [])}


def compare(pack: dict, ref: dict) -> dict:
    a, b = _files(pack), _files(ref)
    ref_steps = {s[3] for s in ref.get("steps", [])}
    return {
        "files_overlap": round(len(a & b) / len(a | b), 3) if a | b else 0.0,
        "step_file_recall": round(len(ref_steps & a) / len(ref_steps), 3) if ref_steps else 0.0,
        "card_count": len(pack.get("cards", [])),
        "step_count": len(pack.get("steps", [])),
        "check_errors": len(check_pack(pack)),
        "shared_files": sorted(a & b),
    }
