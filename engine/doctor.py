# -*- coding: utf-8 -*-
"""
One-click environment & model doctor for Manju Fanwork Studio.
Checks GPU VRAM, FFmpeg, ComfyUI directories, required model weights,
and creates zero-copy NTFS hardlink for Anima UNET if needed.
"""
import argparse
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine.config_loader import STUDIO_ROOT, load_config


def check_gpu():
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,memory.used,memory.total", "--format=csv,noheader"],
            text=True,
            timeout=5,
        ).strip()
        print(f"[OK]   GPU: {out}")
        return True
    except Exception as exc:
        print(f"[FAIL] GPU check failed (nvidia-smi unavailable): {exc}")
        return False


def check_bin(name: str):
    path = shutil.which(name)
    if path:
        print(f"[OK]   {name}: {path}")
        return True
    print(f"[FAIL] Missing `{name}` in PATH. Please install FFmpeg and add it to PATH.")
    return False


def check_file(label: str, path: str, optional: bool = False):
    if os.path.isfile(path):
        size_mb = os.path.getsize(path) / (1024 * 1024)
        print(f"[OK]   {label}: {path} ({size_mb:.1f} MB)")
        return True
    tag = "[WARN]" if optional else "[FAIL]"
    print(f"{tag} Missing {label}: {path}")
    return optional


def main() -> int:
    parser = argparse.ArgumentParser(description="Check local environment & models for Manju Fanwork Studio.")
    parser.add_argument("--config", default=None)
    parser.add_argument("--fix-hardlink", action="store_true", help="Auto-create NTFS hardlink for Stage 1 Anima UNET")
    args = parser.parse_args()

    print("=== Manju Fanwork Studio Doctor ===")
    ok = True
    ok &= check_gpu()
    ok &= check_bin("ffmpeg")
    ok &= check_bin("ffprobe")

    try:
        cfg = load_config(args.config)
    except Exception as exc:
        print(f"[FAIL] {exc}")
        return 1

    s1_root = os.path.normpath(cfg["paths"]["comfy_stage1_root"])
    h3_root = os.path.normpath(cfg["paths"]["comfy_h3_root"])
    s1_models = os.path.join(s1_root, "ComfyUI", "models")
    h3_models = os.path.join(h3_root, "ComfyUI", "models")

    ok &= check_file("Stage 1 Python", os.path.join(s1_root, "python", "python.exe"))
    ok &= check_file("Stage 1 main.py", os.path.join(s1_root, "ComfyUI", "main.py"))
    ok &= check_file("Stage 3 H3 Python", os.path.join(h3_root, "python", "python.exe"))
    ok &= check_file("Stage 3 H3 main.py", os.path.join(h3_root, "ComfyUI", "main.py"))

    # Stage 1 Anima models
    m1 = cfg["models"]["stage1"]
    unet_name = m1["checkpoint_or_unet"]
    unet_path = os.path.join(s1_models, "diffusion_models", unet_name)
    ckpt_path = os.path.join(s1_models, "checkpoints", unet_name)
    if not os.path.isfile(unet_path) and os.path.isfile(ckpt_path):
        if args.fix_hardlink:
            os.makedirs(os.path.dirname(unet_path), exist_ok=True)
            os.link(ckpt_path, unet_path)
            print(f"[FIX]  Created NTFS hardlink: {unet_path}")
        else:
            print(f"[WARN] {unet_name} is in checkpoints/ but not diffusion_models/. Run with --fix-hardlink.")
    ok &= check_file("Stage 1 UNET", unet_path)
    ok &= check_file("Stage 1 Text Encoder", os.path.join(s1_models, "text_encoders", m1["text_encoder"]))
    ok &= check_file("Stage 1 VAE", os.path.join(s1_models, "vae", m1["vae"]))

    # Stage 3 H3 models
    m3 = cfg["models"]["stage3"]
    ok &= check_file("H3 UNET", os.path.join(h3_models, "diffusion_models", m3["unet"]))
    ok &= check_file("H3 CLIP (Qwen3VL)", os.path.join(h3_models, "text_encoders", m3["clip"]))
    ok &= check_file("H3 Video VAE (int8)", os.path.join(h3_models, "vae", m3["video_vae"]))
    ok &= check_file("H3 Video VAE (fp16 maxq)", os.path.join(h3_models, "vae", m3["video_vae_maxq"]), optional=True)
    ok &= check_file("H3 Audio VAE", os.path.join(h3_models, "vae", m3["audio_vae"]))

    print("-" * 50)
    if ok:
        print("[READY] All required environment checks and model weights passed!")
        return 0
    print("[NOT READY] Please fix the [FAIL] items above before rendering.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
