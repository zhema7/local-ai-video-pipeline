#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""⑤ 合成：拼接分镜 → 统一画幅与调色 → 混音 → 可选字幕 → 成片。

混音默认使用「固定衰减」方案（实测旁白最清晰）：
- 旁白逐句 highpass + loudnorm I=-12 + adelay，amix 后不做整体 loudnorm；
- BGM 固定衰减 14 dB，首尾淡入淡出；
- 最后只做 alimiter 峰值限制。

如确需旧版侧链压缩，可加 --sidechain（不推荐，旁白停顿处 BGM 会回弹）。

用法:
    python scripts/assemble.py --config config/project.json
    python scripts/assemble.py --config config/project.json --subtitles output/demo/final/demo.srt
"""

import argparse
import json
import shutil
import subprocess
from pathlib import Path


def find_ffmpeg(explicit):
    for candidate in (explicit, shutil.which("ffmpeg")):
        if candidate:
            return candidate
    raise SystemExit("找不到 ffmpeg，请安装后加入 PATH，或用 --ffmpeg 指定")


def find_ffprobe(ffmpeg):
    if Path(ffmpeg).suffix.lower() == ".exe":
        candidate = Path(ffmpeg).with_name("ffprobe.exe")
        if candidate.exists():
            return str(candidate)
    return shutil.which("ffprobe") or "ffprobe"


def run(cmd, cwd=None):
    result = subprocess.run(cmd, capture_output=True, text=True,
                            encoding="utf-8", errors="ignore", cwd=cwd)
    if result.returncode != 0:
        raise RuntimeError((result.stderr or "")[-1800:])


def duration(path, ffprobe):
    out = subprocess.check_output(
        [ffprobe, "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)], text=True)
    return float(out.strip() or 0)


def main():
    ap = argparse.ArgumentParser(description="分镜合成")
    ap.add_argument("--config", default="config/project.json")
    ap.add_argument("--project-dir", default=None)
    ap.add_argument("--ffmpeg", default=None)
    ap.add_argument("--bgm", default=None, help="覆盖配置中的 BGM 路径")
    ap.add_argument("--narr-dir", default=None, help="cuts.json 所在目录")
    ap.add_argument("--subtitles", default=None, help="烧录 srt 字幕")
    ap.add_argument("--width", type=int, default=None)
    ap.add_argument("--height", type=int, default=None)
    ap.add_argument("--fps", type=int, default=None)
    ap.add_argument("--crf", type=int, default=None)
    ap.add_argument("--preset", default=None)
    ap.add_argument("--no-bgm", action="store_true")
    ap.add_argument("--sidechain", action="store_true", help="使用旧版侧链压缩（不推荐）")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    proj = Path(args.project_dir or f"output/{cfg['project']}")
    final_cfg = cfg.get("final", {})
    width = args.width or final_cfg.get("width", 1080)
    height = args.height or final_cfg.get("height", 1920)
    fps = args.fps or cfg.get("video", {}).get("fps", 24)
    crf = args.crf or final_cfg.get("crf", 16)
    preset = args.preset or final_cfg.get("preset", "slow")

    ffmpeg = find_ffmpeg(args.ffmpeg)
    ffprobe = find_ffprobe(ffmpeg)

    final_dir = proj / "final"
    final_dir.mkdir(parents=True, exist_ok=True)
    tmp = final_dir / "_tmp"
    tmp.mkdir(exist_ok=True)

    # ---------- 视频：trim + concat + 统一画幅 + 调色 ----------
    # 优先读 clips_lip/（对口型后的），没有则回退 clips/
    clips_dir_lip = proj / "clips_lip"
    clips_dir_raw = proj / "clips"

    def resolve_clip(shot_id):
        lip = clips_dir_lip / f"{shot_id}.mp4"
        return lip if lip.exists() else clips_dir_raw / f"{shot_id}.mp4"

    inputs, chain, labels = [], [], []
    total = 0.0
    for i, shot in enumerate(cfg["shots"]):
        clip = resolve_clip(shot["id"])
        if not clip.exists():
            raise SystemExit(f"缺少分镜: {shot['id']} (尝试 {clips_dir_lip}/{clips_dir_raw})")
        actual = duration(clip, ffprobe)
        use = min(float(shot["seconds"]), actual)
        if actual + 0.05 < float(shot["seconds"]):
            print(f"[assemble] {shot['id']} 警告：实际 {actual:.2f}s 短于脚本 {shot['seconds']}s，按实际截取")
        total += use
        inputs += ["-i", str(clip)]
        chain.append(f"[{i}:v]trim=duration={use:.3f},setpts=PTS-STARTPTS,fps={fps}[v{i}]")
        labels.append(f"[v{i}]")

    merged = "".join(labels)
    scale_w = int(width * 1.0166)
    video_chain = (
        ";".join(chain) + ";" +
        f"{merged}concat=n={len(cfg['shots'])}:v=1:a=0[vraw];"
        f"[vraw]scale={scale_w}:{height}:flags=lanczos,crop={width}:{height},setsar=1,"
        "unsharp=5:5:0.25:5:5:0.0,"
        "eq=contrast=1.025:brightness=0.012:saturation=0.96:gamma=1.015,"
        "noise=alls=3:allf=t,format=yuv420p[vbase]"
    )

    if args.subtitles:
        sub = cfg.get("subtitles", {})
        sub_path = str(Path(args.subtitles).resolve()).replace("\\", "/").replace(":", "\\:")
        style = (f"FontName={sub.get('font', 'Microsoft YaHei')},"
                 f"FontSize={sub.get('size', 34)},PlayResX={width},PlayResY={height},"
                 "PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,"
                 "Outline=2,Shadow=0,Alignment=2,"
                 f"MarginV={sub.get('margin_v', 64)}")
        video_chain += f";[vbase]subtitles='{sub_path}':force_style='{style}'[vout]"
    else:
        video_chain += ";[vbase]null[vout]"

    # ---------- 音频：旁白逐句对齐 ----------
    cuts_path = Path(args.narr_dir) / "cuts.json" if args.narr_dir else proj / "audio" / "narr" / "cuts.json"
    if not cuts_path.exists():
        raise SystemExit(f"缺少 {cuts_path}，请先运行 scripts/tts.py")
    cuts = json.loads(cuts_path.read_text(encoding="utf-8"))

    seg_files = []
    for cut in cuts:
        seg = tmp / f"_seg_{cut['label']}.wav"
        af = (f"atrim=start=0:duration={cut['duration']},asetpts=PTS-STARTPTS,"
              "aresample=48000,aformat=channel_layouts=mono,highpass=f=70,"
              "loudnorm=I=-12:TP=-1.5:LRA=7,"
              f"adelay={cut['delay_ms']}|{cut['delay_ms']}")
        run([ffmpeg, "-y", "-i", cut["file"], "-af", af, "-c:a", "pcm_s16le", str(seg)])
        seg_files.append(seg)

    narr_wav = tmp / "_narr.wav"
    narr_inputs = []
    for seg in seg_files:
        narr_inputs += ["-i", str(seg)]
    narr_labels = "".join(f"[{i}:a]" for i in range(len(seg_files)))
    run([ffmpeg, "-y", *narr_inputs, "-filter_complex",
         f"{narr_labels}amix=inputs={len(seg_files)}:normalize=0,"
         f"apad=whole_dur={total:.3f},"
         f"atrim=duration={total:.3f}",
         "-c:a", "pcm_s16le", str(narr_wav)])

    # ---------- 音频：BGM ----------
    bgm_path = args.bgm or cfg.get("narration", {}).get("bgm")
    use_bgm = bool(bgm_path) and not args.no_bgm and (proj / bgm_path).exists()
    audio_chain = ""
    if use_bgm:
        bgm_wav = tmp / "_bgm.wav"
        run([ffmpeg, "-y", "-i", str(proj / bgm_path),
             "-af", f"atrim=start=0:duration={total:.3f},asetpts=PTS-STARTPTS,"
                    "aresample=48000,aformat=channel_layouts=stereo,highpass=f=45,"
                    "volume=-14dB,"
                    f"afade=t=in:st=0:d=1.5,afade=t=out:st={total - 3:.3f}:d=3",
             "-t", f"{total:.3f}", "-c:a", "pcm_s16le", str(bgm_wav)])
        if args.sidechain:
            audio_chain = (
                f"[{len(cfg['shots'])}:a][{len(cfg['shots']) + 1}:a]"
                "sidechaincompress=threshold=0.02:ratio=4:attack=15:release=450:makeup=1[bgmd];"
                f"[bgmd][{len(cfg['shots']) + 1}:a]amix=inputs=2:normalize=0,"
                "alimiter=limit=0.89:level=false[aout]"
            )
        else:
            audio_chain = (
                f"[{len(cfg['shots'])}:a][{len(cfg['shots']) + 1}:a]"
                "amix=inputs=2:normalize=0,alimiter=limit=0.89:level=false[aout]"
            )
        extra_audio = ["-i", str(bgm_wav), "-i", str(narr_wav)]
    else:
        audio_chain = f"[{len(cfg['shots'])}:a]alimiter=limit=0.89:level=false[aout]"
        extra_audio = ["-i", str(narr_wav)]

    out = Path(args.out) if args.out else final_dir / f"{cfg['project']}.mp4"
    run([ffmpeg, "-y", *inputs, *extra_audio,
         "-filter_complex", video_chain + ";" + audio_chain,
         "-map", "[vout]", "-map", "[aout]",
         "-t", f"{total:.3f}", "-r", str(fps),
         "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-profile:v", "high",
         "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
         "-movflags", "+faststart", str(out)])

    shutil.rmtree(tmp, ignore_errors=True)
    print(f"[assemble] done -> {out}  ({total:.2f}s, {width}x{height}@{fps})")


if __name__ == "__main__":
    main()
