#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""② 图生视频：MiniMax H3 ref2va（FreeVideo VDN 引擎）。

要点：
- 768×1344 竖版，24fps，DMD 蒸馏 checkpoint；
- 两段式采样默认开启（8 步构图 + latent 上采样 + 3 步补细节）；
- 单镜帧数尽量 ≤ 264，超过会触发 low_memory_mode，速度约降 35%；
- 参考图路径相对项目目录，例如 assets/hero.png。

用法:
    python scripts/gen_clips.py --config config/project.json \
        --freevideo "C:/FreeVideo/app/envs/unified/Scripts/freevideo.exe" \
        --cache "C:/FreeVideo/app/prepared/<edge-id>/int8-convrot/cache" \
        --base "C:/FreeVideo/app/models/vdn/h3-base" \
        --checkpoint "C:/FreeVideo/app/models/vdn/stage-dmd-step-250" \
        --comfy-root "C:/FreeVideo/app/vendor/h3-text-encoder" \
        --model-paths "C:/FreeVideo/app/encoder-paths.yaml"
"""

import argparse
import json
import os
import shutil
import subprocess
import time
from pathlib import Path


def clip_duration(path, ffprobe):
    if not ffprobe:
        return 0.0
    try:
        out = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(path)],
            capture_output=True, text=True, timeout=20,
        )
        return float(out.stdout.strip() or 0)
    except Exception:
        return 0.0


def main():
    ap = argparse.ArgumentParser(description="MiniMax H3 图生视频")
    ap.add_argument("--config", default="config/project.json")
    ap.add_argument("--project-dir", default=None)
    ap.add_argument("--freevideo", required=True, help="freevideo.exe 路径")
    ap.add_argument("--cache", required=True, help="int8-convrot cache 目录")
    ap.add_argument("--base", required=True, help="h3-base 模型目录")
    ap.add_argument("--checkpoint", required=True, help="DMD 蒸馏 checkpoint 目录")
    ap.add_argument("--comfy-root", default=None, help="h3-text-encoder 目录")
    ap.add_argument("--model-paths", default=None, help="encoder-paths.yaml")
    ap.add_argument("--vdn-root", default=None)
    ap.add_argument("--model-root", default=None)
    ap.add_argument("--width", type=int, default=None)
    ap.add_argument("--height", type=int, default=None)
    ap.add_argument("--fps", type=int, default=None)
    ap.add_argument("--frames", type=int, default=None, help="强制所有分镜统一帧数")
    ap.add_argument("--only", default=None, help="只生成某个分镜 id")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    proj = Path(args.project_dir or f"output/{cfg['project']}")
    video = cfg.get("video", {})
    width = args.width or video.get("width", 768)
    height = args.height or video.get("height", 1344)
    fps = args.fps or video.get("fps", 24)

    (proj / "clips").mkdir(parents=True, exist_ok=True)
    (proj / "media").mkdir(parents=True, exist_ok=True)
    (proj / "prompt").mkdir(parents=True, exist_ok=True)

    ffprobe = shutil.which("ffprobe")

    for shot in cfg["shots"]:
        sid = shot["id"]
        if args.only and sid != args.only:
            continue

        out = proj / "clips" / f"{sid}.mp4"
        existing = clip_duration(out, ffprobe) if out.exists() else 0.0
        if out.exists() and existing >= 4.0 and not args.force:
            print(f"[clips] {sid} 已存在 {existing:.1f}s，跳过")
            continue

        refs = []
        for ref in shot.get("refs", []):
            abs_ref = (proj / ref).resolve()
            if not abs_ref.exists():
                print(f"[clips] {sid} 警告：缺少参考图 {abs_ref}")
            refs.append({"path": abs_ref.as_posix(), "kind": "image"})
        media = {"version": 1, "references": refs}
        (proj / "media" / f"{sid}.json").write_text(
            json.dumps(media, ensure_ascii=False, indent=2), encoding="utf-8")

        prompt_file = proj / "prompt" / f"{sid}.txt"
        prompt_file.write_text(shot["prompt"].strip(), encoding="utf-8")

        frames = args.frames or round(float(shot["seconds"]) * fps)
        if frames > 264:
            print(f"[clips] {sid} 警告：{frames} 帧 > 264，将触发 low_memory_mode（约慢 35%）")

        cmd = [args.freevideo, "generate",
               "--task", "ref2va",
               "--media", str(proj / "media" / f"{sid}.json"),
               "--prompt-file", str(prompt_file),
               "--cache", args.cache,
               "--base", args.base,
               "--checkpoint", args.checkpoint,
               "--seed", str(shot["seed"]),
               "--out", str(out),
               "--width", str(width), "--height", str(height),
               "--frames", str(frames)]
        if args.comfy_root:
            cmd += ["--encoder-root", args.comfy_root]
        if args.model_paths:
            cmd += ["--model-paths", args.model_paths]

        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["HF_ENDPOINT"] = env.get("HF_ENDPOINT", "https://hf-mirror.com")
        if args.comfy_root:
            env["FREEVIDEO_COMFY_ROOT"] = args.comfy_root
        if args.vdn_root:
            env["FREEVIDEO_VDN_ROOT"] = args.vdn_root
        if args.model_root:
            env["FREEVIDEO_MODEL_ROOT"] = args.model_root

        print(f"[clips] {sid} frames={frames} seed={shot['seed']} refs={len(refs)}")
        t0 = time.time()
        rc = subprocess.run(cmd, env=env).returncode
        dt = time.time() - t0
        got = clip_duration(out, ffprobe)
        print(f"[clips] {sid} rc={rc} wall={dt:.0f}s out={got:.1f}s "
              f"({dt / max(got, 1e-6):.1f}s/秒素材)")
        if rc != 0:
            raise SystemExit(f"分镜 {sid} 生成失败")

    print("[clips] ALL DONE")


if __name__ == "__main__":
    main()
