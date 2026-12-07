# -*- coding: utf-8 -*-
"""Stage 3 MiniMax H3 Runner with single-shot reroll (--only shot_07 --seed 12345)."""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine.auditor import run_audit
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
        raise RuntimeError(f"HTTP {exc.code} on {path}: {exc.read().decode('utf-8', errors='replace')[:1000]}") from exc


def ensure_h3(root, port, lowvram, log_path):
    base_url = f"http://127.0.0.1:{port}"
    try:
        stats = api_get(base_url, "/system_stats", timeout=3)
        print(f"[H3 ONLINE] ComfyUI v{stats['system']['comfyui_version']} on {base_url}", flush=True)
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
    for _ in range(90):
        time.sleep(2)
        try:
            stats = api_get(base_url, "/system_stats", timeout=3)
            print(f"[H3 READY] ComfyUI v{stats['system']['comfyui_version']} on {base_url}", flush=True)
            return base_url, proc
        except Exception:
            continue
    proc.terminate()
    raise TimeoutError(f"ComfyUI H3 failed to start on {base_url}")


def extract_voice(mp4_path, h3_input, ev):
    dst = os.path.join(h3_input, ev["filename"])
    subprocess.check_call([
        "ffmpeg", "-y", "-v", "error", "-i", mp4_path,
        "-ss", str(ev["ss"]), "-t", str(ev["duration"]),
        "-ar", "32000", "-ac", "2", dst,
    ])
    print(f"[VOICE REF] Extracted {ev['filename']}", flush=True)


def build_workflow(spec, shot, seed, h3_input, crf_mode="reencode"):
    wf = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": spec["unet"], "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": spec["clip"], "type": "minimax", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": spec["video_vae"]}},
        "4": {"class_type": "VAELoader", "inputs": {"vae_name": spec["audio_vae"]}},
    }
    ref_inputs = {
        "clip": ["2", 0], "vae": ["3", 0], "audio_vae": ["4", 0],
        "prompt": shot["prompt"], "width": spec["width"], "height": spec["height"],
        "length": shot["length"], "ref_image_size": spec["ref_image_size"],
    }
    nid = 10
    for idx, img_name in enumerate(shot["ref_images"]):
        wf[str(nid)] = {"class_type": "LoadImage", "inputs": {"image": img_name}}
        ref_inputs[f"ref_images.ref_image_{idx}"] = [str(nid), 0]
        nid += 1
    if shot.get("ref_audio") and os.path.isfile(os.path.join(h3_input, shot["ref_audio"])):
        wf[str(nid)] = {"class_type": "LoadAudio", "inputs": {"audio": shot["ref_audio"]}}
        ref_inputs["ref_audios.ref_audio_0"] = [str(nid), 0]
        nid += 1
    ref_id = str(nid)
    wf[ref_id] = {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": ref_inputs}
    g_id, s_id, sch_id, n_id, smp_id, vd_id, ad_id, cv_id, sv_id = [str(nid + k) for k in range(1, 10)]
    wf[g_id] = {"class_type": "BasicGuider", "inputs": {"model": ["1", 0], "conditioning": [ref_id, 0]}}
    wf[s_id] = {"class_type": "KSamplerSelect", "inputs": {"sampler_name": spec["sampler"]}}
    wf[sch_id] = {"class_type": "BasicScheduler", "inputs": {"model": ["1", 0], "scheduler": spec["scheduler"], "steps": spec["steps"], "denoise": 1.0}}
    wf[n_id] = {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}}
    wf[smp_id] = {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": [n_id, 0], "guider": [g_id, 0], "sampler": [s_id, 0], "sigmas": [sch_id, 0], "latent_image": [ref_id, 1]}}
    wf[vd_id] = {"class_type": "VAEDecode", "inputs": {"samples": [smp_id, 0], "vae": ["3", 0]}}
    wf[ad_id] = {"class_type": "VAEDecodeAudio", "inputs": {"samples": [smp_id, 0], "vae": ["4", 0]}}
    wf[cv_id] = {"class_type": "CreateVideo", "inputs": {"images": [vd_id, 0], "audio": [ad_id, 0], "fps": float(spec["fps"])}}
    if crf_mode == "reencode":
        save_inputs = {"video": [cv_id, 0], "filename_prefix": f"studio_s3_{spec['project']}/{shot['id']}", "format": "mp4", "format.codec": "h264", "format.codec.encoding": "re-encode", "format.codec.encoding.crf": float(spec.get("crf", 12.0))}
    else:
        save_inputs = {"video": [cv_id, 0], "filename_prefix": f"studio_s3_{spec['project']}/{shot['id']}", "format": "mp4", "codec": "h264"}
    wf[sv_id] = {"class_type": "SaveVideo", "inputs": save_inputs}
    return wf, sv_id


def wait_prompt(base_url, prompt_id, timeout=3600):
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(5)
        hist = api_get(base_url, f"/history/{prompt_id}", timeout=10)
        if prompt_id not in hist:
            continue
        entry = hist[prompt_id]
        if entry.get("status", {}).get("status_str") == "error":
            raise RuntimeError(f"H3 error: {entry.get('status')}")
        if entry.get("outputs"):
            return entry["outputs"]
    raise TimeoutError(f"Prompt {prompt_id} timed out")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=None)
    parser.add_argument("--spec", default=os.path.join(STUDIO_ROOT, "build", "stage3_shots_spec.json"))
    parser.add_argument("--only", default="", help="Comma-separated shot IDs to reroll (e.g. shot_07)")
    parser.add_argument("--seed", type=int, default=None, help="Override seed when rerolling with --only")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    cfg = load_config(args.config)
    h3_root = os.path.normpath(cfg["paths"]["comfy_h3_root"])
    h3_port = int(cfg["paths"].get("comfy_h3_port", 8189))
    h3_input = os.path.join(h3_root, "ComfyUI", "input")
    h3_output = os.path.join(h3_root, "ComfyUI", "output")

    # Enforce audit gate (structure + rules + ref_images existence)
    if run_audit(args.spec, ref_dir=h3_input) != 0:
        raise RuntimeError("Static audit failed; fix errors or run Stage 1 first.")

    with open(args.spec, "r", encoding="utf-8") as f:
        spec = json.load(f)
    shots_dir = os.path.join(STUDIO_ROOT, "shots", spec["project"])
    state_path = os.path.join(shots_dir, "_state.json")
    os.makedirs(shots_dir, exist_ok=True)
    state = json.load(open(state_path, "r", encoding="utf-8")) if os.path.isfile(state_path) else {"shots": {}}

    only_set = {x.strip() for x in args.only.split(",") if x.strip()}
    base_url, proc = ensure_h3(h3_root, h3_port, bool(cfg["runtime"].get("lowvram", True)), os.path.join(shots_dir, "comfy_h3.log"))
    max_err = int(cfg["runtime"].get("max_consecutive_errors", 2))
    timeout_s = int(cfg["runtime"].get("shot_timeout_sec", 3600))
    consec_err = 0

    try:
        for idx, shot in enumerate(spec["shots"], start=1):
            sid = shot["id"]
            if only_set and sid not in only_set:
                continue
            dst_mp4 = os.path.join(shots_dir, f"{sid}.mp4")
            if not args.force and not only_set and sid in state["shots"] and os.path.isfile(dst_mp4):
                print(f"[SKIP {idx}/{len(spec['shots'])}] {sid}.mp4 exists", flush=True)
                if shot.get("extract_voice_to") and not os.path.isfile(os.path.join(h3_input, shot["extract_voice_to"]["filename"])):
                    extract_voice(dst_mp4, h3_input, shot["extract_voice_to"])
                continue

            seed = args.seed if (args.seed is not None and only_set) else shot["seed"]
            print(f"[START {idx}/{len(spec['shots'])}] {sid} | {spec['width']}x{spec['height']} {shot['length']}f steps={spec['steps']} seed={seed}", flush=True)
            try:
                t0 = time.time()
                wf, sv_id = build_workflow(spec, shot, seed, h3_input, crf_mode="reencode")
                try:
                    res = api_post(base_url, "/prompt", {"prompt": wf})
                except RuntimeError:
                    wf, sv_id = build_workflow(spec, shot, seed, h3_input, crf_mode="default")
                    res = api_post(base_url, "/prompt", {"prompt": wf})
                outputs = wait_prompt(base_url, res["prompt_id"], timeout=timeout_s)
                vid = outputs[sv_id]["images"][0]
                shutil.copy2(os.path.join(h3_output, vid.get("subfolder", ""), vid["filename"]), dst_mp4)
                if shot.get("extract_voice_to"):
                    extract_voice(dst_mp4, h3_input, shot["extract_voice_to"])
                elapsed = round(time.time() - t0, 1)
                state["shots"][sid] = {"file": dst_mp4, "seed": seed, "length": shot["length"], "elapsed_sec": elapsed}
                with open(state_path, "w", encoding="utf-8") as f:
                    json.dump(state, f, indent=2, ensure_ascii=False)
                consec_err = 0
                print(f"[DONE {idx}/{len(spec['shots'])}] {sid}.mp4 in {elapsed}s ({elapsed/60:.2f} min)", flush=True)
            except Exception as exc:
                consec_err += 1
                print(f"[ERR] {sid} failed ({consec_err}/{max_err}): {exc}", flush=True)
                if consec_err >= max_err:
                    raise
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
    print("[STAGE 3 COMPLETE]", flush=True)


if __name__ == "__main__":
    main()
