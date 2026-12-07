# -*- coding: utf-8 -*-
"""
Story Compiler for Manju Fanwork Studio.
Compiles a human-friendly my_story.toml (or .json) into:
  - build/stage1_assets_spec.json  (Anima/SDXL reference sheets, auto unarmed negative guards, empty-scene guards)
  - build/stage3_shots_spec.json   (MiniMax H3 6-section prompts, auto 17n+5 snapping, Rule A identity isolation,
                                    auto state-to-ref_image binding, auto first-dialogue voice extraction & locking)
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine.config_loader import STUDIO_ROOT, load_config, load_story, snap_h3_frames

TIER_PRESETS = {
    "fast": {"width": 832, "height": 480, "steps": 20, "use_fp16_vae": False},
    "balanced": {"width": 1024, "height": 576, "steps": 25, "use_fp16_vae": False},
    "maxq": {"width": 1344, "height": 768, "steps": 25, "use_fp16_vae": True},
}

DEFAULT_NEG_STAGE1 = (
    "3d, cgi, photorealistic, chibi, deformed, bad anatomy, extra fingers, missing fingers, "
    "mutated hands, extra limbs, blurry, worst quality, low quality, watermark, signature, "
    "text, letters, logo, jpeg artifacts, nsfw"
)
UNARMED_EXTRA_NEG = "weapon, sword, spear, halberd, blade, knife, dagger, staff, polearm, wand, holding weapon"
EMPTY_SCENE_EXTRA_NEG = "1boy, 1girl, person, people, human, character, crowd, silhouette"


def slugify(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_]+", "_", text.strip()).strip("_").lower()
    return s or "project"


def compile_specs(story: dict, cfg: dict, build_dir: str):
    os.makedirs(build_dir, exist_ok=True)
    proj_slug = slugify(story.get("project_id") or story.get("title") or "fanwork")
    tier = str(story.get("tier", "fast")).lower()
    if tier not in TIER_PRESETS:
        raise ValueError(f"Unknown tier {tier!r}. Choose from: {list(TIER_PRESETS)}")
    preset = TIER_PRESETS[tier]

    language = story.get("language", "Japanese")
    art_style = story.get(
        "art_style",
        "high-budget theatrical Japanese anime film style, razor sharp ink lineart, dramatic cel shading",
    )
    base_seed = int(story.get("base_seed", 20261000))

    m1 = cfg["models"]["stage1"]
    m3 = cfg["models"]["stage3"]

    # ---- Stage 1 Assets Compilation ----
    s1_assets = []
    char_ref_map = {}   # (char_key, state_key) -> h3_filename
    scene_ref_map = {}  # scene_key -> h3_filename
    prop_ref_map = {}   # prop_key -> h3_filename
    seed_cursor = base_seed

    characters = story.get("characters") or {}
    for ckey, cdef in characters.items():
        gender_tag = cdef.get("gender_tag", "1girl, solo")
        identity = cdef["identity"].strip()
        states = cdef.get("states") or {"default": cdef.get("outfit", "")}
        for skey, sdesc in states.items():
            seed_cursor += 1
            asset_id = f"{proj_slug}_char_{ckey}_{skey}"
            h3_fname = f"{proj_slug}_ref_char_{ckey}_{skey}.png"
            char_ref_map[(ckey, skey)] = h3_fname

            is_unarmed = ("unarmed" in skey.lower()) or bool(cdef.get("unarmed_states") and skey in cdef["unarmed_states"])
            stance = "standing martial arts stance, empty bare fists raised" if is_unarmed else "standing pose"
            extra_neg = UNARMED_EXTRA_NEG if is_unarmed else ""
            prompt = (
                f"{gender_tag}, character reference sheet, front view and three-quarter view full body {stance} "
                f"on pure solid white background, flat even studio lighting, {identity}, {sdesc.strip()}, "
                f"clean sharp anime character design sheet, uncluttered pure white background"
            )
            entry = {
                "id": asset_id,
                "category": "character_view",
                "h3_filename": h3_fname,
                "width": 1280,
                "height": 960,
                "seed": seed_cursor,
                "prompt": prompt,
            }
            if extra_neg:
                entry["extra_negative"] = extra_neg
            s1_assets.append(entry)

    props = story.get("props") or {}
    for pkey, pdef in props.items():
        seed_cursor += 1
        asset_id = f"{proj_slug}_prop_{pkey}"
        h3_fname = f"{proj_slug}_ref_prop_{pkey}.png"
        prop_ref_map[pkey] = h3_fname
        category = pdef.get("category", "reference_note")
        entry = {
            "id": asset_id,
            "category": category,
            "h3_filename": h3_fname,
            "width": int(pdef.get("width", 1024)),
            "height": int(pdef.get("height", 1024)),
            "seed": seed_cursor,
            "prompt": f"detailed anime illustration centered on pure solid white background, {pdef['description'].strip()}, crisp ink lineart",
        }
        if category != "local_detail":
            entry["extra_negative"] = EMPTY_SCENE_EXTRA_NEG
        s1_assets.append(entry)

    scenes = story.get("scenes") or {}
    for sckey, scdef in scenes.items():
        seed_cursor += 1
        asset_id = f"{proj_slug}_scene_{sckey}"
        h3_fname = f"{proj_slug}_ref_scene_{sckey}.png"
        scene_ref_map[sckey] = h3_fname
        s1_assets.append({
            "id": asset_id,
            "category": "scene",
            "h3_filename": h3_fname,
            "width": 1344,
            "height": 768,
            "seed": seed_cursor,
            "extra_negative": EMPTY_SCENE_EXTRA_NEG,
            "prompt": f"scenery, no humans, empty area, nobody, wide establishing background art of {scdef['description'].strip()}",
        })

    stage1_spec = {
        "project": proj_slug,
        "chain": m1.get("chain", "anima"),
        "checkpoint_or_unet": m1["checkpoint_or_unet"],
        "text_encoder": m1["text_encoder"],
        "text_encoder_type": m1.get("text_encoder_type", "lumina2"),
        "vae": m1["vae"],
        "sampler": m1.get("sampler", "res_multistep"),
        "scheduler": m1.get("scheduler", "simple"),
        "steps": int(m1.get("steps", 24)),
        "cfg": float(m1.get("cfg", 3.5)),
        "negative_prompt": DEFAULT_NEG_STAGE1,
        "style_suffix": f"{art_style}, masterpiece, best quality, highres",
        "assets": s1_assets,
    }

    # ---- Stage 3 Shots Compilation ----
    voice_extracted = {}  # char_key -> wav_filename
    speaker_index = {}    # char_key -> S1/S2/S3...
    compiled_shots = []

    for idx, shot in enumerate(story.get("shots") or [], start=1):
        sid = shot.get("id") or f"shot_{idx:02d}"
        frames = int(shot["length"]) if "length" in shot else snap_h3_frames(shot.get("seconds", 4.5))
        shot_seed = int(shot.get("seed", base_seed + 500 + idx))

        ref_images = []
        sub_defs = []
        ret_lines = []
        cast_to_subject = {}  # char_key -> "<Subject k>"

        # Bind characters (with state-specific reference sheet!)
        for c_idx, c_item in enumerate(shot.get("cast") or [], start=1):
            if isinstance(c_item, str):
                ckey, skey, role_note = c_item, "default", ""
            else:
                ckey = c_item["char"]
                skey = c_item.get("state") or next(iter(characters[ckey].get("states", {"default": ""}).keys()))
                role_note = c_item.get("role", "").strip()

            if (ckey, skey) not in char_ref_map:
                raise KeyError(f"Shot {sid}: unknown character/state ({ckey!r}, {skey!r})")
            ref_images.append(char_ref_map[(ckey, skey)])
            pic_num = len(ref_images)
            cdef = characters[ckey]
            cname = cdef.get("name", ckey)
            sdesc = (cdef.get("states") or {}).get(skey, cdef.get("outfit", "")).strip()
            subj_tag = f"<Subject {c_idx}>"
            cast_to_subject[ckey] = subj_tag

            extra = f", {role_note}" if role_note else ""
            sub_defs.append(f"{subj_tag} is {cname} in <Picture {pic_num}>, {cdef['identity'].strip()}, {sdesc}{extra}.")
            # Rule A: strictly identity + lineart only (zero clothing/weapon leak!)
            ret_lines.append(f"{subj_tag}: fully_preserved - {cdef['identity'].strip()}, crisp 2D anime ink lineart.")

        # Bind props
        for p_idx, pkey in enumerate(shot.get("props") or [], start=1):
            if pkey not in prop_ref_map:
                raise KeyError(f"Shot {sid}: unknown prop {pkey!r}")
            ref_images.append(prop_ref_map[pkey])
            pic_num = len(ref_images)
            sub_defs.append(f"<Prop {p_idx}> is {props[pkey]['description'].strip()} from <Picture {pic_num}>.")

        # Bind scene(s)
        shot_scenes = shot.get("scenes") or ([shot["scene"]] if shot.get("scene") else [])
        for sc_idx, sckey in enumerate(shot_scenes, start=1):
            if sckey not in scene_ref_map:
                raise KeyError(f"Shot {sid}: unknown scene {sckey!r}")
            ref_images.append(scene_ref_map[sckey])
            pic_num = len(ref_images)
            sub_defs.append(f"<Scene {sc_idx}> is {scenes[sckey]['description'].strip()} from <Picture {pic_num}>.")
            ret_lines.append(f"<Scene {sc_idx}>: fully_preserved - consistent environmental lighting and architecture.")

        # Voice extraction / locking
        ref_audio = None
        extract_voice_to = None
        dialogue_text = ""
        dlg = shot.get("dialogue")
        if dlg and dlg.get("line"):
            spk = dlg["speaker"]
            if spk not in cast_to_subject:
                raise ValueError(f"Shot {sid}: dialogue speaker {spk!r} must be listed in shot.cast")
            if spk not in speaker_index:
                speaker_index[spk] = f"S{len(speaker_index) + 1}"
            s_code = speaker_index[spk]
            spk_tag = cast_to_subject[spk]
            voice_desc = characters[spk].get("voice_style", f"expressive {language} voice")
            if spk not in voice_extracted:
                wav_name = f"{proj_slug}_voice_{spk}.wav"
                voice_extracted[spk] = wav_name
                extract_voice_to = {
                    "filename": wav_name,
                    "ss": float(dlg.get("extract_ss", 0.4)),
                    "duration": float(dlg.get("extract_duration", min(4.0, round(frames / 24.0 - 0.8, 1)))),
                }
                dialogue_text = (
                    f" Speaking in a {voice_desc}: {spk_tag} ({s_code}): "
                    f"<d>[{language}] {dlg['line'].strip()}</d>"
                )
            else:
                ref_audio = voice_extracted[spk]
                sub_defs.append(f"<Audio 1> is the exact {voice_desc} timbre of {spk_tag}.")
                dialogue_text = (
                    f" Speaking in the exact voice timbre of <Audio 1>: {spk_tag} ({s_code}): "
                    f"<d>[{language}] {dlg['line'].strip()}</d>"
                )

        # Build 6-section prompt
        shot_type = shot.get("camera", "dynamic medium action shot")
        summary_text = shot.get("summary") or shot["action"]
        detail_text = shot["action"].strip()
        if dialogue_text:
            detail_text = f"{detail_text}{dialogue_text}"
        soundscape = shot.get("soundscape", "Crisp diegetic action foley and atmospheric environment sound.")

        prompt = (
            "subject_definitions:\n"
            + "\n".join(sub_defs)
            + f"\n\nsummary:\n[{art_style} {shot_type}] {summary_text.strip()}\n\n"
            + "retention_analysis:\n"
            + "\n".join(ret_lines)
            + f"\n\ndetailed_description:\n{art_style}. {shot_type.capitalize()}. {detail_text}\n\n"
            + f"overall_soundscape:\n{soundscape.strip()}\n\n"
            + "non_diegetic_music:\nNone."
        )

        compiled_shots.append({
            "id": sid,
            "length": frames,
            "seed": shot_seed,
            "ref_images": ref_images,
            "ref_audio": ref_audio,
            "extract_voice_to": extract_voice_to,
            "prompt": prompt,
        })

    stage3_spec = {
        "project": proj_slug,
        "tier": tier,
        "width": preset["width"],
        "height": preset["height"],
        "fps": 24,
        "steps": preset["steps"],
        "sampler": m3.get("sampler", "res_multistep"),
        "scheduler": m3.get("scheduler", "simple"),
        "ref_image_size": m3.get("ref_image_size", "match"),
        "crf": float(m3.get("crf", 12.0)),
        "unet": m3["unet"],
        "clip": m3["clip"],
        "video_vae": m3["video_vae_maxq"] if preset["use_fp16_vae"] else m3["video_vae"],
        "audio_vae": m3["audio_vae"],
        "shots": compiled_shots,
    }

    s1_path = os.path.join(build_dir, "stage1_assets_spec.json")
    s3_path = os.path.join(build_dir, "stage3_shots_spec.json")
    with open(s1_path, "w", encoding="utf-8") as f:
        json.dump(stage1_spec, f, indent=2, ensure_ascii=False)
    with open(s3_path, "w", encoding="utf-8") as f:
        json.dump(stage3_spec, f, indent=2, ensure_ascii=False)

    total_frames = sum(s["length"] for s in compiled_shots)
    print(f"[COMPILED] Stage 1 assets: {len(s1_assets)} -> {s1_path}")
    print(f"[COMPILED] Stage 3 shots : {len(compiled_shots)} ({total_frames} frames = {total_frames/24.0:.2f}s @ 24fps, tier={tier} {preset['width']}x{preset['height']}) -> {s3_path}")
    return s1_path, s3_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Compile my_story.toml into Stage 1 & Stage 3 ComfyUI specs.")
    parser.add_argument("--story", default=None)
    parser.add_argument("--config", default=None)
    parser.add_argument("--build-dir", default=os.path.join(STUDIO_ROOT, "build"))
    args = parser.parse_args()

    cfg = load_config(args.config)
    story = load_story(args.story)
    _, s3_path = compile_specs(story, cfg, args.build_dir)

    # Auto-run static auditor gate right after compilation
    from engine.auditor import run_audit
    rc = run_audit(s3_path)
    return rc


if __name__ == "__main__":
    sys.exit(main())
