# -*- coding: utf-8 -*-
"""Zero-dependency config & story loader (Python 3.11+ stdlib tomllib + json)."""
import json
import os
import tomllib

STUDIO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_toml_or_json(path: str) -> dict:
    if not os.path.isfile(path):
        raise FileNotFoundError(f"File not found: {path}")
    ext = os.path.splitext(path)[1].lower()
    if ext == ".json":
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    with open(path, "rb") as f:
        return tomllib.load(f)


def load_config(config_path: str = None) -> dict:
    path = config_path or os.path.join(STUDIO_ROOT, "config.toml")
    if not os.path.isfile(path):
        example = os.path.join(STUDIO_ROOT, "config.example.toml")
        raise FileNotFoundError(
            f"Missing {path}. Please copy {example} to config.toml and set your ComfyUI paths."
        )
    return load_toml_or_json(path)


def load_story(story_path: str = None) -> dict:
    path = story_path or os.path.join(STUDIO_ROOT, "my_story.toml")
    return load_toml_or_json(path)


def snap_h3_frames(seconds: float) -> int:
    """Snap duration in seconds to nearest valid MiniMax H3 frame count (17n + 5 @ 24fps)."""
    raw = max(5, round(float(seconds) * 24.0))
    rem = (raw - 5) % 17
    down = raw - rem
    up = down + 17
    if down < 5:
        return up
    return down if (raw - down) <= (up - raw) else up
