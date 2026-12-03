#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""③ 分镜质检：时长 / 分辨率 / 黑帧 / 冻结帧（纯 ffmpeg，CPU）。

用法:
    python scripts/qa_clips.py --config config/project.json
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path


def probe(path, ffprobe):
    out = subprocess.check_output(
        [ffprobe, "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,r_frame_rate,nb_frames,duration",
         "-show_entries", "format=duration", "-of", "default=nw=1", str(path)],
        text=True)
    info = {}
    for line in out.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            info[key.strip()] = value.strip()
    return info


def detect(ffmpeg, path, vf, timeout=180):
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-nostats", "-i", str(path),
         "-vf", vf, "-an", "-f", "null", "-"],
        capture_output=True, text=True, timeout=timeout)
    return result.stderr


def main():
    ap = argparse.ArgumentParser(description="分镜质检")
    ap.add_argument("--config", default="config/project.json")
    ap.add_argument("--project-dir", default=None)
    ap.add_argument("--ffmpeg", default=None)
    ap.add_argument("--black-limit", type=float, default=0.5, help="黑帧总时长上限（秒）")
    ap.add_argument("--freeze-ratio", type=float, default=0.5, help="冻结帧占比上限")
    args = ap.parse_args()

    ffmpeg = args.ffmpeg or shutil.which("ffmpeg")
    if not ffmpeg:
        raise SystemExit("找不到 ffmpeg")
    ffprobe = str(Path(ffmpeg).with_name("ffprobe.exe")) \
        if Path(ffmpeg).suffix.lower() == ".exe" else shutil.which("ffprobe")
    if not ffprobe or not Path(ffprobe).exists():
        ffprobe = shutil.which("ffprobe") or ffprobe

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    proj = Path(args.project_dir or f"output/{cfg['project']}")

    print(f"{'shot':<6}{'script':>7}{'actual':>8}{'frames':>8}  {'res':<11}{'fps':<7}{'black':>7}{'freeze':>7}")
    print("-" * 72)

    issues = []
    for shot in cfg["shots"]:
        sid = shot["id"]
        want = float(shot["seconds"])
        clip = proj / "clips" / f"{sid}.mp4"
        if not clip.exists():
            print(f"{sid:<6}{want:>7}{'MISSING':>8}")
            issues.append(f"{sid}: 缺少分镜文件")
            continue

        info = probe(clip, ffprobe)
        dur = float(info.get("duration", 0) or 0)
        res = f"{info.get('width', '?')}x{info.get('height', '?')}"
        fps = info.get("r_frame_rate", "?")
        nf = info.get("nb_frames", "?")

        black = sum(float(x) for x in
                    re.findall(r"black_duration:([\d.]+)",
                               detect(ffmpeg, clip, "blackdetect=d=0.3:pix_th=0.10")))
        freeze = sum(float(x) for x in
                     re.findall(r"freeze_duration:([\d.]+)",
                                detect(ffmpeg, clip, "freezedetect=n=-60dB:d=0.5")))

        flag = ""
        if dur + 0.05 < want:
            issues.append(f"{sid}: 时长不足 {dur:.2f}s < 脚本 {want}s")
            flag += " SHORT"
        if black > args.black_limit:
            issues.append(f"{sid}: 黑帧 {black:.2f}s")
            flag += " BLACK"
        if freeze > want * args.freeze_ratio:
            issues.append(f"{sid}: 冻结 {freeze:.2f}s（超过 {int(args.freeze_ratio * 100)}%）")
            flag += " FREEZE"

        print(f"{sid:<6}{want:>7}{dur:>8.2f}{str(nf):>8}  {res:<11}{fps:<7}{black:>6.2f}s{freeze:>6.2f}s{flag}")

    print()
    if issues:
        print("ISSUES:")
        for item in issues:
            print("  -", item)
        sys.exit(1)
    print("ALL CLIPS PASS QA")


if __name__ == "__main__":
    main()
