#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""③+ 对口型（MuseTalk v15）：逐镜合成音频驱动口型。

在 Stage 2（分镜视频）和 Stage 4（旁白）之后运行。对有旁白的分镜，
用旁白音频驱动 MuseTalk 让人物嘴型对齐；没有旁白的分镜直接原样复制。

核心流程:
  1. 读取 config 中 shots + narration.lines + cuts.json
  2. 为每个有旁白的分镜，把该分镜时段内的旁白音频按时间对齐拼接
  3. 生成 MuseTalk inference YAML（逐镜一个 task）
  4. 调用 MuseTalk scripts/inference.py（subprocess，走 MuseTalk 专用 venv）
  5. 输出到 clips_lip/ 目录；assemble.py 自动优先读这里

为什么 MuseTalk + 逐镜：
  - MuseTalk v15 单步 latent inpainting，30fps+，3080 10GB 够用（fp16）
  - 逐镜（8-12s）比整段成片更稳：人脸检测不抖、错位只影响单镜
  - 音频驱动直接用 Stage 4 已生成的旁白 wav，零额外 TTS

用法:
    python scripts/lip_sync.py --config config/project.json \\
        --musetalk "E:/AI/MuseTalk" \\
        --musetalk-python "E:/AI/MuseTalk/venv/Scripts/python.exe"

    # 可选参数
    --fps 25              MuseTalk 训练 fps（默认 25）
    --version v15         模型版本（默认 v15）
    --use-float16         启 fp16，显存省一半（3080 10GB 必须开）
    --batch-size 8        推理 batch size
    --parsing-mode jaw    融合模式 jaw|mouth（v15 才支持）
    --force               忽略已存在的 clips_lip/ 输出，强制重跑
    --only s03 --only s04 只处理指定分镜
    --dry-run             只生成 YAML 和音频，不调 MuseTalk（调试用）
"""

import argparse
import json
import shutil
import subprocess
import sys
import yaml
from pathlib import Path


def find_ffmpeg(explicit):
    for candidate in (explicit, shutil.which("ffmpeg")):
        if candidate:
            return candidate
    raise SystemExit("找不到 ffmpeg，请安装后加入 PATH，或用 --ffmpeg 指定")


def run(cmd, cwd=None):
    """跑 subprocess，返回 True=成功、False=失败。"""
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True,
            encoding="utf-8", errors="replace", cwd=cwd,
        )
        if result.returncode != 0:
            print(f"  [stderr] {(result.stderr or '')[-1200:]}", file=sys.stderr)
            return False
        return True
    except FileNotFoundError as e:
        print(f"  [error] {e}", file=sys.stderr)
        return False


def run_checked(cmd, cwd=None):
    result = subprocess.run(
        cmd, capture_output=True, text=True,
        encoding="utf-8", errors="replace", cwd=cwd,
    )
    if result.returncode != 0:
        raise RuntimeError((result.stderr or "")[-2000:])


def prepare_clip_audio(ffmpeg, cuts, shot_start, shot_duration, out_wav, total_dur):
    """Build a per-shot driver wav by extracting + aligning narration segments.

    Output is exactly `shot_duration` seconds, mono 16kHz. The output
    time axis starts at 0 = shot_start on the global timeline.

    For each cut that overlaps the shot window [shot_start, shot_start+shot_duration):
      1. Determine overlap (clip cut into window).
      2. Place clipped audio at (cut_start - shot_start) on output axis.
      3. Mix all overlapping cuts + pad with silence to shot_duration.

    No overlap at all -> emit pure silence wav.
    """
    inputs = []  # list of dicts with {path, win_offset, win_dur, delay_ms}
    for cut in cuts:
        cut_start = cut["delay_ms"] / 1000.0
        cut_end = cut_start + cut["duration"]
        if cut_end <= shot_start or cut_start >= shot_start + shot_duration:
            continue
        # How far into this cut should we start reading?
        win_offset = max(0.0, shot_start - cut_start)
        # How long is the overlapping segment?
        win_dur = min(
            cut["duration"] - win_offset,
            shot_start + shot_duration - cut_start,
        )
        # Where on the OUTPUT time axis does this segment begin?
        delay_ms = max(0.0, cut_start - shot_start) * 1000.0
        inputs.append({
            "path": cut["file"],
            "win_offset": win_offset,
            "win_dur": win_dur,
            "delay_ms": delay_ms,
        })

    if not inputs:
        run_checked([
            ffmpeg, "-y",
            "-f", "lavfi", "-t", f"{shot_duration:.3f}",
            "-i", "anullsrc=r=16000:cl=mono",
            "-c:a", "pcm_s16le", "-ar", "16000", "-ac", "1",
            str(out_wav),
        ])
        return

    filter_parts = []
    mix_labels = []
    for i, inp in enumerate(inputs):
        d = inp["delay_ms"]
        filter_parts.append(
            f"[{i}:a]atrim=start={inp['win_offset']:.3f}:duration={inp['win_dur']:.3f},"
            f"asetpts=PTS-STARTPTS,"
            f"aresample=16000,aformat=channel_layouts=mono,"
            f"adelay={d:.3f}|{d:.3f}"
            f"[a{i}]"
        )
        mix_labels.append(f"[a{i}]")

    fc = (
        ";".join(filter_parts) + ";" +
        "".join(mix_labels) +
        f"amix=inputs={len(inputs)}:normalize=0:"
        f"duration=longest,apad=pad_dur={shot_duration:.3f},"
        f"atrim=duration={shot_duration:.3f}[aout]"
    )

    cmd = [ffmpeg, "-y"]
    for inp in inputs:
        cmd += ["-i", inp["path"]]
    cmd += [
        "-filter_complex", fc,
        "-map", "[aout]",
        "-c:a", "pcm_s16le", "-ar", "16000", "-ac", "1",
        str(out_wav),
    ]
    run_checked(cmd)


def copy_non_narr_clips(clips_dir, clips_lip_dir, shot_ids_with_narr):
    """没有旁白的分镜，直接从 clips/ 复制到 clips_lip/。"""
    for clip in clips_dir.glob("*.mp4"):
        shot_id = clip.stem
        if shot_id not in shot_ids_with_narr:
            dst = clips_lip_dir / clip.name
            if not dst.exists():
                shutil.copy2(clip, dst)
                print(f"  [copy] {shot_id} (no narration)")


def main():
    ap = argparse.ArgumentParser(description="MuseTalk 逐镜对口型")
    ap.add_argument("--config", default="config/project.json")
    ap.add_argument("--project-dir", default=None)
    ap.add_argument("--musetalk", required=True,
                    help="MuseTalk 源码根目录，包含 scripts/inference.py")
    ap.add_argument("--musetalk-python", required=True,
                    help="MuseTalk venv 里的 python.exe")
    ap.add_argument("--ffmpeg", default=None)
    ap.add_argument("--fps", type=int, default=25)
    ap.add_argument("--version", default="v15", choices=["v1", "v15"])
    ap.add_argument("--use-float16", action="store_true",
                    help="启 fp16 减半显存，3080 10GB 必须开")
    ap.add_argument("--batch-size", type=int, default=8)
    ap.add_argument("--parsing-mode", default="jaw", choices=["jaw", "mouth"])
    ap.add_argument("--bbox-shift", type=int, default=0)
    ap.add_argument("--unet-model-path", default=None)
    ap.add_argument("--unet-config", default=None)
    ap.add_argument("--whisper-dir", default=None)
    ap.add_argument("--result-dir", default=None)
    ap.add_argument("--extra-margin", type=int, default=10)
    ap.add_argument("--only", action="append", default=None,
                    help="只处理指定分镜 id，可多次指定")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry-run", action="store_true",
                    help="只生成 YAML 和驱动音频，不调 MuseTalk")
    args = ap.parse_args()

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    proj = Path(args.project_dir or f"output/{cfg['project']}")
    ffmpeg = find_ffmpeg(args.ffmpeg)

    clips_dir = proj / "clips"
    clips_lip_dir = proj / "clips_lip"
    audio_dir = proj / "audio" / "narr"
    audio_lip_dir = proj / "audio_lip"
    clips_lip_dir.mkdir(parents=True, exist_ok=True)
    audio_lip_dir.mkdir(parents=True, exist_ok=True)

    if not clips_dir.exists():
        raise SystemExit(f"缺少 {clips_dir}，请先运行 scripts/gen_clips.py")

    cuts_path = audio_dir / "cuts.json"
    if not cuts_path.exists():
        raise SystemExit(f"缺少 {cuts_path}，请先运行 scripts/tts.py")
    cuts = json.loads(cuts_path.read_text(encoding="utf-8"))

    shot_fps = cfg.get("video", {}).get("fps", 24)

    # ---------- 找出有旁白的分镜 ----------
    shot_ids_with_narr = set()
    for cut in cuts:
        start = cut["delay_ms"] / 1000.0
        end = start + cut["duration"]
        cumulative = 0.0
        for shot in cfg["shots"]:
            shot_start = cumulative
            shot_end = cumulative + float(shot["seconds"])
            # 重叠判定
            if end > shot_start and start < shot_end:
                shot_ids_with_narr.add(shot["id"])
            cumulative = shot_end

    only_ids = set(args.only) if args.only else None

    inference_tasks = {}
    task_idx = 0
    cumulative = 0.0

    for shot in cfg["shots"]:
        shot_id = shot["id"]
        shot_start = cumulative
        shot_duration = float(shot["seconds"])
        cumulative += shot_duration

        # only 过滤
        if only_ids and shot_id not in only_ids:
            continue
        # 旁白过滤
        if shot_id not in shot_ids_with_narr:
            continue

        src_clip = clips_dir / f"{shot_id}.mp4"
        if not src_clip.exists():
            print(f"  [skip] {shot_id}: 缺少源分镜 {src_clip}")
            continue

        out_clip = clips_lip_dir / f"{shot_id}.mp4"
        if out_clip.exists() and not args.force:
            print(f"  [skip] {shot_id}: 已存在 {out_clip}")
            continue

        # 1. 生成驱动音频（按分镜窗口从 cuts 里切片拼接）
        driver_wav = audio_lip_dir / f"{shot_id}.wav"
        if args.force or not driver_wav.exists():
            print(f"  [audio] {shot_id}: 生成驱动音频 {driver_wav.name}")
            prepare_clip_audio(ffmpeg, cuts, shot_start, shot_duration,
                               driver_wav, shot_duration)
        else:
            print(f"  [audio] {shot_id}: 已存在")

        # 2. 推理配置 YAML
        task_idx += 1
        inference_tasks[f"task_{task_idx:03d}"] = {
            "video_path": str(src_clip.resolve()),
            "audio_path": str(driver_wav.resolve()),
            "result_name": f"{shot_id}.mp4",
            "bbox_shift": args.bbox_shift,
        }
        print(f"  [musetalk] {shot_id}: video={src_clip.name} audio={driver_wav.name}")

    if not inference_tasks:
        print("[lip_sync] 没有需要对口型的分镜（可能全是旁白为空或 --only 过滤后为空）")
        copy_non_narr_clips(clips_dir, clips_lip_dir, shot_ids_with_narr)
        return

    # ---------- 写 YAML ----------
    yaml_path = proj / "_musetalk_inference.yaml"
    yaml_path.write_text(yaml.safe_dump(inference_tasks, allow_unicode=True),
                         encoding="utf-8")
    print(f"\n[lip_sync] YAML -> {yaml_path}")

    # 把无旁白分镜复制过去
    copy_non_narr_clips(clips_dir, clips_lip_dir, shot_ids_with_narr)

    if args.dry_run:
        print("[lip_sync] --dry-run：跳过 MuseTalk 推理")
        return

    # ---------- 调 MuseTalk inference ----------
    musetalk_root = Path(args.musetalk).resolve()
    musetalk_py = args.musetalk_python

    # 模型路径（相对 MuseTalk 根）
    models_dir = musetalk_root / "models"
    unet_model = Path(args.unet_model_path) if args.unet_model_path else (
        models_dir / "musetalkV15" / "unet.pth"
    )
    unet_cfg = Path(args.unet_config) if args.unet_config else (
        models_dir / "musetalkV15" / "musetalk.json"
    )
    whisper_dir = Path(args.whisper_dir) if args.whisper_dir else (
        models_dir / "whisper"
    )
    result_dir = Path(args.result_dir) if args.result_dir else (
        musetalk_root / "results" / f"{cfg['project']}_lip"
    )
    result_dir.mkdir(parents=True, exist_ok=True)

    inference_cmd = [
        musetalk_py, "-m", "scripts.inference",
        "--inference_config", str(yaml_path),
        "--result_dir", str(result_dir),
        "--unet_model_path", str(unet_model),
        "--unet_config", str(unet_cfg),
        "--whisper_dir", str(whisper_dir),
        "--version", args.version,
        "--batch_size", str(args.batch_size),
        "--parsing_mode", args.parsing_mode,
        "--extra_margin", str(args.extra_margin),
        "--bbox_shift", str(args.bbox_shift),
    ]
    if args.use_float16:
        inference_cmd.append("--use_float16")

    print(f"\n[lip_sync] 调 MuseTalk inference ...")
    print(f"  cwd={musetalk_root}")
    print(f"  python={musetalk_py}")
    print(f"  共 {len(inference_tasks)} 个 task\n")

    ok = run(inference_cmd, cwd=str(musetalk_root))
    if not ok:
        print("[lip_sync] MuseTalk inference 失败，检查上面的 stderr", file=sys.stderr)
        sys.exit(1)

    # ---------- 收集输出 ----------
    # MuseTalk 输出在 result_dir / v15 / 下，命名是 {video_stem}_{audio_stem}.mp4
    # 我们在 result_name 里指定了 {shot_id}.mp4，但 MuseTalk 可能忽略 result_name 的路径部分
    # 保险起见：去 result_dir 下找对应 shot_id 的输出
    print("\n[lip_sync] 收集输出 ...")

    if args.version == "v15":
        out_sub = result_dir / "v15"
    else:
        out_sub = result_dir / "v1"

    for task_key, task_val in inference_tasks.items():
        src_clip = Path(task_val["video_path"])
        driver = Path(task_val["audio_path"])
        expected_stem = f"{src_clip.stem}_{driver.stem}"

        # MuseTalk 实际输出命名
        out_mp4 = out_sub / f"{expected_stem}.mp4"

        if not out_mp4.exists():
            # 也可能用了 result_name
            alt = out_sub / task_val.get("result_name", "")
            if alt.exists():
                out_mp4 = alt
            else:
                print(f"  [warn] 没找到 MuseTalk 输出 for {src_clip.stem}，回退原 clip")
                shutil.copy2(src_clip, clips_lip_dir / src_clip.name)
                continue

        out_clip = clips_lip_dir / src_clip.name
        shutil.copy2(out_mp4, out_clip)
        print(f"  [ok] {src_clip.stem} -> {out_clip.name}")

    print(f"\n[lip_sync] 完成 -> {clips_lip_dir}  (MuseTalk 输出在 {result_dir})")


if __name__ == "__main__":
    main()
