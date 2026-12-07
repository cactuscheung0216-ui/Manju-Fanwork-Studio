# -*- coding: utf-8 -*-
"""
Static Spec & Prompt Auditor for Manju Fanwork Studio.
Enforces 17n+5 frames, ref_images <= 9, <Picture N>/<Audio 1> bindings,
Rule A (identity-only retention), Rule B (state-lock conflicts),
Rule C (negation density cap), Rule D (single speaker per shot).
"""
import argparse
import json
import os
import re
import sys
from typing import Dict, List, Optional, Tuple

SECTION_HEADERS = (
    "subject_definitions",
    "summary",
    "retention_analysis",
    "detailed_description",
    "overall_soundscape",
    "non_diegetic_music",
)

RULE_A_EN_TERMS = [
    "hoodie", "vest", "coat", "jacket", "shirt", "t-shirt", "sweater", "cardigan",
    "skirt", "dress", "trousers", "pants", "shorts", "jeans", "uniform", "robe",
    "hat", "cap", "ribbon", "bow", "bows", "sash", "belt", "scarf", "tie", "apron",
    "shoes", "boots", "sandals", "socks", "gloves", "bag", "backpack",
    "sword", "katana", "katanas", "spear", "halberd", "rapier", "wearing", "holding",
]
RULE_A_ZH_TERMS = [
    "外套", "卫衣", "马甲", "衬衣", "衬衫", "裙子", "长裤", "短裤", "校服", "制服",
    "帽子", "蝴蝶结", "腰带", "围巾", "鞋子", "靴子", "背包", "长剑", "长枪", "穿着", "手持",
]
RULE_B_PERSIST_RE = re.compile(
    r"(全程|始终|一直保持|\bthroughout\b|\bentire\s+shot\b|\bwhole\s+shot\b|\bremains?\s+wearing\b)",
    re.IGNORECASE,
)
RULE_B_CHANGE_RE = re.compile(
    r"(脱下|换装|换上|摘下|撕破|\btakes?\s+off\b|\bremoves?\b|\bchanges?\s+into\b|\btears?\b)",
    re.IGNORECASE,
)
RULE_C_EN_RE = re.compile(
    r"\b(no|not|never|without|nobody|none|zero|neither|nor|don't|doesn't|can't|cannot)\b",
    re.IGNORECASE,
)
RULE_C_ZH_RE = re.compile(r"(无(?![比论缝疑])|没有|不要|不可|禁止|不得|并非)")
CLOSEUP_RE = re.compile(r"(\bclose[- ]?up\b|\becu\b|\bmacro\b|特写|微距)", re.IGNORECASE)


def parse_sections(prompt: str) -> Dict[str, str]:
    sections: Dict[str, List[str]] = {"_preamble": []}
    current = "_preamble"
    header_re = re.compile(r"^\s*(" + "|".join(SECTION_HEADERS) + r")\s*:\s*(.*)$", re.IGNORECASE)
    for line in prompt.splitlines():
        m = header_re.match(line)
        if m:
            current = m.group(1).lower()
            sections.setdefault(current, [])
            if m.group(2).strip():
                sections[current].append(m.group(2).strip())
        else:
            sections.setdefault(current, []).append(line)
    return {k: "\n".join(v).strip() for k, v in sections.items()}


def audit_shot(shot: dict, ref_dir: Optional[str] = None) -> dict:
    sid = str(shot.get("id", "<missing>"))
    errors, warnings = [], []
    length = shot.get("length")
    if not isinstance(length, int) or length < 5 or (length - 5) % 17 != 0:
        errors.append(f"Frames {length!r} violates H3 formula 17n+5")

    ref_images = shot.get("ref_images") or []
    if len(ref_images) > 9:
        errors.append(f"ref_images count={len(ref_images)} > max 9")

    prompt = shot.get("prompt") or ""
    pic_nums = sorted({int(n) for n in re.findall(r"<Picture\s+(\d+)>", prompt, re.IGNORECASE)})
    if pic_nums and max(pic_nums) > len(ref_images):
        errors.append(f"References <Picture {max(pic_nums)}> but only {len(ref_images)} ref_images")

    if ref_dir:
        for fn in ref_images:
            if not os.path.isfile(os.path.join(ref_dir, fn)):
                errors.append(f"Missing ref_image: {fn}")

    sections = parse_sections(prompt)
    # Rule A
    for line in sections.get("retention_analysis", "").splitlines():
        if not re.search(r"<Subject\s+\d+>", line, re.IGNORECASE):
            continue
        found = [t for t in RULE_A_EN_TERMS if re.search(rf"\b{re.escape(t)}\b", line, re.IGNORECASE)]
        found += [t for t in RULE_A_ZH_TERMS if t in line]
        if found:
            errors.append(f"Rule A (retention leak): {sorted(set(found))}")

    # Rule B
    if RULE_B_PERSIST_RE.search(prompt) and RULE_B_CHANGE_RE.search(prompt):
        errors.append("Rule B (state-lock conflict): persistent assertion co-occurs with change verb")

    # Rule C
    body = "\n".join(
        sections.get(k, "")
        for k in ("_preamble", "subject_definitions", "summary", "retention_analysis", "detailed_description", "overall_soundscape")
    )
    body_no_dlg = re.sub(r"<d>.*?</d>", "", body, flags=re.DOTALL | re.IGNORECASE)
    neg_hits = [m.group(0) for m in RULE_C_EN_RE.finditer(body_no_dlg)] + [m.group(0) for m in RULE_C_ZH_RE.finditer(body_no_dlg)]
    is_cu = bool(CLOSEUP_RE.search(sections.get("summary", "") + "\n" + sections.get("detailed_description", "")))
    neg_limit = 1 if is_cu else 3
    if len(neg_hits) > neg_limit:
        errors.append(f"Rule C (negation): {len(neg_hits)} > {neg_limit} ({neg_hits})")

    # Rule D
    dlg_blocks = re.findall(r"<d>.*?</d>", prompt, flags=re.DOTALL | re.IGNORECASE)
    if len(dlg_blocks) > 1:
        errors.append(f"Rule D (dialogue): {len(dlg_blocks)} speaking blocks > max 1 per shot")

    return {"id": sid, "length": length, "refs": len(ref_images), "neg": len(neg_hits), "neg_limit": neg_limit, "errors": errors, "warnings": warnings}


def run_audit(spec_path: str, ref_dir: Optional[str] = None) -> int:
    with open(spec_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    results = [audit_shot(s, ref_dir) for s in data.get("shots") or []]
    total_err = sum(len(r["errors"]) for r in results)
    total_frames = sum(r["length"] for r in results if isinstance(r["length"], int))
    print(f"=== Static Audit: {os.path.basename(spec_path)} ===")
    print(f"Shots: {len(results)} | Total Frames: {total_frames} | Errors: {total_err}")
    for r in results:
        st = "PASS" if not r["errors"] else "FAIL"
        print(f"[{st}] {r['id']} | frames={r['length']} | refs={r['refs']}/9 | neg={r['neg']}/{r['neg_limit']}")
        for e in r["errors"]:
            print(f"   [ERR] {e}")
    return 1 if total_err > 0 else 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("spec_path")
    parser.add_argument("--ref-dir", default=None)
    args = parser.parse_args()
    return run_audit(args.spec_path, args.ref_dir)


if __name__ == "__main__":
    sys.exit(main())
