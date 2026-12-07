# -*- coding: utf-8 -*-
"""Stage 1 Reference Sheet Runner (reads config.toml + build/stage1_assets_spec.json)."""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine.config_loader import STUDIO_ROOT, load_config


def api_get(base_url, path, timeout=10):
    with urllib.request.urlopen(urllib.request.Request(f"{base_url}{path}"), timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def api_post(base_url, path, payload, timeout=30):
    req = urllib.request.Request(
        f"{base_url}{path}",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code} on {path}: {exc.read().decode('utf-8', errors='replace')[:600]}") from exc


def ensure_comfy(root, port, lowvram, log_path):
    base_url = f"http://127.0.0.1:{port}"
    try:
        stats = api_get(base_url, "/system_stats", timeout=3)
        print(f"[ONLINE] ComfyUI v{stats['system']['comfyui_version']} on {base_url}", flush=True)
        return base_url, None
    except Exception:
        pass
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    cmd = [os.path.join(root, "python", "python.exe"), os.path.join(root, "ComfyUI", "main.py"), "--listen", "127.0.0.1", "--port", str(port)]
    if lowvram:
        cmd.append("--lowvram")
    env = os.environ.copy()
    env.update({"PYTORCH_CUDA_ALLOC_CONF": "max_split_size_mb:512", "TQDM_DISABLE": "1", "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"})
    log_f = open(log_path, "w", encoding="utf-8")
    proc = subprocess.Popen(cmd, cwd=os.path.join(root, "ComfyUI"), env=env, stdout=log_f, stderr=subprocess.STDOUT)
    for _ in range(60):
        time.sleep(2)
        try:
            stats = api_get(base_url, "/system_stats", timeout=3)
            print(f"[READY] ComfyUI v{stats['system']['comfyui_version']} on {base_url}", flush=True)
            return base_url, proc
        except Exception:
            continue
    proc.terminate()
    raise TimeoutError(f"ComfyUI failed to start on {base_url}. Check {log_path}")


def wait_prompt(base_url, prompt_id, timeout=300):
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(2)
        hist = api_get(base_url, f"/history/{prompt_id}", timeout=10)
        if prompt_id not in hist:
            continue
        entry = hist[prompt_id]
        if entry.get("status", {}).get("status_str") == "error":
            raise RuntimeError(f"ComfyUI error: {entry.get('status')}")
        if entry.get("outputs"):
            return entry["outputs"]
    raise TimeoutError(f"Prompt {prompt_id} timed out")


def build_overview_sheet(png_paths, out_jpg):
    if not png_paths:
        return
    cols = min(4, len(png_paths))
    rows = math.ceil(len(png_paths) / cols)
    work = os.path.join(os.path.dirname(out_jpg), "_thumbs")
    os.makedirs(work, exist_ok=True)
    thumbs = []
    for idx, p in enumerate(png_paths, start=1):
        t = os.path.join(work, f"t_{idx:02d}.png")
        subprocess.check_call([
            "ffmpeg", "-y", "-v", "error", "-i", p,
            "-vf", "scale=480:360:force_original_aspect_ratio=decrease,pad=480:360:(ow-iw)/2:(oh-ih)/2:color=white",
            t,
        ])
        thumbs.append(t)
    lst = os.path.join(work, "list.txt")
    with open(lst, "w", encoding="utf-8") as f:
        for t in thumbs:
            f.write(f"file '{t.replace(os.sep, '/')}'\n")
    subprocess.check_call([
        "ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst,
        "-vf", f"tile={cols}x{rows}:padding=6:margin=6:color=gray", "-q:v", "2", out_jpg,
    ])
    print(f"[OVERVIEW] Saved Stage 1 pick sheet -> {out_jpg}", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=None)
    parser.add_argument("--spec", default=os.path.join(STUDIO_ROOT, "build", "stage1_assets_spec.json"))
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--only", default="", help="Comma-separated asset IDs to regenerate")
    parser.add_argument("--seed", type=int, default=None, help="Override seed when using --only")
    args = parser.parse_args()

    cfg = load_config(args.config)
    with open(args.spec, "r", encoding="utf-8") as f:
        spec = json.load(f)

    s1_root = os.path.normpath(cfg["paths"]["comfy_stage1_root"])
    s1_port = int(cfg["paths"].get("comfy_stage1_port", 8188))
    h3_input = os.path.join(os.path.normpath(cfg["paths"]["comfy_h3_root"]), "ComfyUI", "input")
    comfy_out = os.path.join(s1_root, "ComfyUI", "output")
    assets_dir = os.path.join(STUDIO_ROOT, "assets", spec["project"])
    os.makedirs(assets_dir, exist_ok=True)
    os.makedirs(h3_input, exist_ok=True)

    # Auto hardlink Anima UNET if needed
    unet_name = spec["checkpoint_or_unet"]
    unet_path = os.path.join(s1_root, "ComfyUI", "models", "diffusion_models", unet_name)
    ckpt_path = os.path.join(s1_root, "ComfyUI", "models", "checkpoints", unet_name)
    if not os.path.isfile(unet_path) and os.path.isfile(ckpt_path):
        os.makedirs(os.path.dirname(unet_path), exist_ok=True)
        os.link(ckpt_path, unet_path)

    only_set = {x.strip() for x in args.only.split(",") if x.strip()}
    base_url, proc = ensure_comfy(s1_root, s1_port, bool(cfg["runtime"].get("lowvram", True)), os.path.join(assets_dir, "comfy_s1.log"))
    rendered_pngs = []
    try:
        for idx, asset in enumerate(spec["assets"], start=1):
            aid = asset["id"]
            local_png = os.path.join(assets_dir, f"{aid}.png")
            h3_png = os.path.join(h3_input, asset["h3_filename"])
            if only_set and aid not in only_set:
                if os.path.isfile(local_png):
                    rendered_pngs.append(local_png)
                continue
            if not args.force and not only_set and os.path.isfile(local_png):
                shutil.copy2(local_png, h3_png)
                rendered_pngs.append(local_png)
                print(f"[SKIP {idx}/{len(spec['assets'])}] {aid} synced -> {asset['h3_filename']}", flush=True)
                continue

            seed = args.seed if (args.seed is not None and only_set) else asset["seed"]
            pos_text = f"{asset['prompt']}, {spec['style_suffix']}"
            neg_text = f"{asset['extra_negative']}, {spec['negative_prompt']}" if asset.get("extra_negative") else spec["negative_prompt"]
            wf = {
                "1": {"class_type": "UNETLoader", "inputs": {"unet_name": spec["checkpoint_or_unet"], "weight_dtype": "default"}},
                "3": {"class_type": "CLIPLoader", "inputs": {"clip_name": spec["text_encoder"], "type": spec["text_encoder_type"], "device": "default"}},
                "4": {"class_type": "CLIPTextEncode", "inputs": {"text": pos_text, "clip": ["3", 0]}},
                "5": {"class_type": "CLIPTextEncode", "inputs": {"text": neg_text, "clip": ["3", 0]}},
                "6": {"class_type": "EmptySD3LatentImage", "inputs": {"width": asset["width"], "height": asset["height"], "batch_size": 1}},
                "7": {"class_type": "KSampler", "inputs": {"seed": seed, "steps": spec["steps"], "cfg": spec["cfg"], "sampler_name": spec["sampler"], "scheduler": spec["scheduler"], "denoise": 1.0, "model": ["1", 0], "positive": ["4", 0], "negative": ["5", 0], "latent_image": ["6", 0]}},
                "8": {"class_type": "VAELoader", "inputs": {"vae_name": spec["vae"]}},
                "9": {"class_type": "VAEDecode", "inputs": {"samples": ["7", 0], "vae": ["8", 0]}},
                "10": {"class_type": "SaveImage", "inputs": {"images": ["9", 0], "filename_prefix": f"studio_s1/{aid}"}},
            }
            t0 = time.time()
            outputs = wait_prompt(base_url, api_post(base_url, "/prompt", {"prompt": wf})["prompt_id"])
            img = outputs["10"]["images"][0]
            src = os.path.join(comfy_out, img.get("subfolder", ""), img["filename"])
            shutil.copy2(src, local_png)
            shutil.copy2(src, h3_png)
            rendered_pngs.append(local_png)
            print(f"[DONE {idx}/{len(spec['assets'])}] {aid} (seed={seed}, {time.time()-t0:.1f}s) -> {asset['h3_filename']}", flush=True)
    finally:
        try:
            api_post(base_url, "/free", {"unload_models": True, "free_memory": True}, timeout=10)
        except Exception:
            pass
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
        time.sleep(2)
    build_overview_sheet(rendered_pngs, os.path.join(assets_dir, "stage1_overview.jpg"))
    print("[STAGE 1 COMPLETE]", flush=True)


if __name__ == "__main__":
    main()
