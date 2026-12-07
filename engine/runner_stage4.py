# -*- coding: utf-8 -*-
"""Stage 4 1080p BT.709 Master Assembler & Dynamic Grid Contact-Sheet Generator."""
import argparse
import json
import math
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine.config_loader import STUDIO_ROOT


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--spec", default=os.path.join(STUDIO_ROOT, "build", "stage3_shots_spec.json"))
    args = parser.parse_args()

    with open(args.spec, "r", encoding="utf-8") as f:
        spec = json.load(f)
    proj = spec["project"]
    shots_dir = os.path.join(STUDIO_ROOT, "shots", proj)
    out_dir = os.path.join(STUDIO_ROOT, "output", proj)
    work_dir = os.path.join(out_dir, "_work")
    os.makedirs(work_dir, exist_ok=True)

    norm_list, thumbs, missing = [], [], []
    for shot in spec["shots"]:
        sid = shot["id"]
        src = os.path.join(shots_dir, f"{sid}.mp4")
        if not os.path.isfile(src):
            missing.append(sid)
            continue
        norm_mp4 = os.path.join(work_dir, f"{sid}_1080p.mp4")
        subprocess.check_call([
            "ffmpeg", "-y", "-v", "error", "-i", src,
            "-vf", "scale=1920:1080:flags=lanczos,cas=0.28,setpts=N/(24*TB)",
            "-af", "aresample=48000,aformat=channel_layouts=stereo",
            "-r", "24", "-video_track_timescale", "24000",
            "-c:v", "libx264", "-preset", "medium", "-crf", "14", "-pix_fmt", "yuv420p",
            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
            "-c:a", "aac", "-b:a", "192k", norm_mp4,
        ])
        norm_list.append(norm_mp4)
        mid_s = round((shot["length"] / 24.0) * 0.5, 2)
        thumb = os.path.join(work_dir, f"{sid}_mid.png")
        subprocess.check_call(["ffmpeg", "-y", "-v", "error", "-ss", str(mid_s), "-i", src, "-frames:v", "1", "-vf", "scale=480:270", thumb])
        thumbs.append(thumb)

    if not norm_list:
        raise RuntimeError(f"No rendered shots found in {shots_dir}")

    concat_txt = os.path.join(work_dir, "concat.txt")
    with open(concat_txt, "w", encoding="utf-8") as f:
        for p in norm_list:
            f.write(f"file '{p.replace(os.sep, '/')}'\n")
    raw_concat = os.path.join(work_dir, "raw_concat.mp4")
    subprocess.check_call(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", concat_txt, "-c", "copy", raw_concat])

    final_mp4 = os.path.join(out_dir, f"{proj}_1080p.mp4")
    subprocess.check_call([
        "ffmpeg", "-y", "-v", "error", "-i", raw_concat,
        "-c:v", "libx264", "-preset", "slow", "-crf", "15", "-maxrate", "12M", "-bufsize", "20M", "-pix_fmt", "yuv420p",
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
        "-x264-params", "colorprim=bt709:transfer=bt709:colormatrix=bt709",
        "-af", "loudnorm=I=-16:TP=-1.5:LRA=6", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", final_mp4,
    ])

    cols = 5 if len(thumbs) >= 15 else min(4, len(thumbs))
    rows = math.ceil(len(thumbs) / cols)
    sheet_jpg = os.path.join(out_dir, f"{proj}_contact_sheet.jpg")
    t_txt = os.path.join(work_dir, "thumbs.txt")
    with open(t_txt, "w", encoding="utf-8") as f:
        for t in thumbs:
            f.write(f"file '{t.replace(os.sep, '/')}'\n")
    subprocess.check_call(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", t_txt, "-vf", f"tile={cols}x{rows}:padding=6:margin=6:color=black", "-q:v", "2", sheet_jpg])

    probe = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,r_frame_rate,bit_rate:format=duration,size", "-of", "json", final_mp4], text=True))
    with open(os.path.join(out_dir, "qa_summary.json"), "w", encoding="utf-8") as f:
        json.dump({"final_mp4": final_mp4, "contact_sheet": sheet_jpg, "rendered_shots": len(norm_list), "missing_shots": missing, "probe": probe}, f, indent=2, ensure_ascii=False)
    print(f"[STAGE 4 COMPLETE] {final_mp4} ({len(norm_list)}/{len(spec['shots'])} shots)", flush=True)


if __name__ == "__main__":
    main()
