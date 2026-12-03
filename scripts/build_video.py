#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把旁白、B-roll 分镜和幻灯片配置合成为 16:9 解说成片。

流程: PIL 渲染卡片 -> ffmpeg 分段合成 -> concat -> 混音 -> 字幕烧录

用法:
    python scripts/build_video.py --project output \
        --clips-real assets/clips/real \
        --clips-anime assets/clips/anime \
        --bgm assets/bgm.wav
"""

import argparse
import json
import shutil
import subprocess
import sys
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

GOLD = (245, 210, 122)
WHITE = (238, 242, 247)
BODY = (198, 207, 219)
MUTED = (96, 106, 120)


# ---------------------------------------------------------------- 基础工具

def find_ffmpeg(explicit):
    for candidate in (explicit, shutil.which("ffmpeg")):
        if candidate:
            return candidate
    raise SystemExit("找不到 ffmpeg，请安装后加入 PATH，或用 --ffmpeg 指定路径")


def resolve_font(explicit, bold):
    candidates = []
    if explicit:
        candidates.append(explicit)
    if bold:
        candidates += [
            r"C:\Windows\Fonts\msyhbd.ttc",
            r"C:\Windows\Fonts\msyh.ttc",
            "/System/Library/Fonts/PingFang.ttc",
            "/System/Library/Fonts/STHeiti Medium.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        ]
    else:
        candidates += [
            r"C:\Windows\Fonts\msyh.ttc",
            "/System/Library/Fonts/PingFang.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        ]
    for path in candidates:
        if path and Path(path).exists():
            return path
    print(f"[warn] 未找到{'粗体' if bold else '常规'}中文字体，文字可能无法显示", file=sys.stderr)
    return None


def make_font(path, size):
    if path:
        return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def run(cmd, cwd=None):
    result = subprocess.run(cmd, capture_output=True, text=True,
                            encoding="utf-8", errors="ignore", cwd=cwd)
    if result.returncode != 0:
        raise RuntimeError((result.stderr or "")[-1800:])


# ---------------------------------------------------------------- 时间轴

def build_timeline(cuts, lines, fps, tail):
    if len(cuts) != len(lines):
        raise SystemExit(f"cuts.json 有 {len(cuts)} 句，配置有 {len(lines)} 句，数量必须一致")

    for cut, line in zip(cuts, lines):
        cut["text"] = line["text"]

    prev_end = 0.0
    for i, cut in enumerate(cuts):
        start = max(cut["target"], prev_end + 0.55 if i else cut["target"])
        cut["start"] = round(start, 3)
        cut["end"] = round(start + cut["duration"], 3)
        prev_end = cut["end"]

    total = round(prev_end + tail, 3)
    total = round(total * fps) / fps
    return cuts, total


# ---------------------------------------------------------------- 渲染

def render_card(slide, idx, ctx):
    W, H = ctx["W"], ctx["H"]
    sc = ctx["sc"]
    px = ctx["panel_x"]
    img = Image.new("RGB", (W, H), (10, 12, 16))
    d = ImageDraw.Draw(img)

    step = max(1, int(4 * sc))
    for y in range(0, H, step):
        t = y / H
        d.rectangle([0, y, W, y + step],
                    fill=(int(12 + 6 * (1 - t)), int(14 + 7 * (1 - t)), int(19 + 9 * (1 - t))))
    d.rectangle([px, 0, W, H], fill=(7, 8, 11))
    d.rectangle([px - 1, 0, px, H], fill=(28, 31, 38))

    x = int(110 * sc)
    d.rectangle([x, int(232 * sc), x + int(54 * sc), int(236 * sc)], fill=GOLD)
    d.text((x, int(258 * sc)), slide["kicker"], font=ctx["font_b"](int(28 * sc)), fill=GOLD)

    title = slide["title"]
    d.multiline_text((x, int(306 * sc)), title, font=ctx["font_b"](int(88 * sc)),
                     fill=WHITE, spacing=int(16 * sc))

    y = int(306 * sc) + int(88 * sc) * (title.count("\n") + 1) + int(30 * sc) \
        + int(16 * sc) * title.count("\n")
    for bullet in slide.get("bullets", []):
        d.ellipse([x + int(2 * sc), y + int(14 * sc), x + int(13 * sc), y + int(25 * sc)], fill=GOLD)
        d.text((x + int(34 * sc), y), bullet, font=ctx["font_r"](int(36 * sc)), fill=BODY)
        y += int(62 * sc)

    if slide.get("stat"):
        d.text((x, y + int(26 * sc)), slide["stat"], font=ctx["font_b"](int(96 * sc)), fill=GOLD)

    d.text((x, H - int(86 * sc)), ctx["footer"], font=ctx["font_r"](int(24 * sc)), fill=MUTED)
    d.text((W - int(190 * sc), H - int(86 * sc)), f"{idx + 1:02d} / {ctx['total']:02d}",
           font=ctx["font_r"](int(24 * sc)), fill=MUTED)

    out = ctx["proj"] / "slides" / f"card{idx + 1:02d}.png"
    img.save(out)
    return out


def render_hook(slide, idx, ctx):
    W, H = ctx["W"], ctx["H"]
    sc = ctx["sc"]
    px = ctx["panel_x"]
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    step = max(1, int(4 * sc))
    for x in range(0, px, step):
        t = x / px
        alpha = int(248 * max(0.0, 1 - t ** 1.9))
        d.rectangle([x, 0, x + step, H], fill=(6, 7, 10, alpha))
    d.rectangle([0, 0, W, H], fill=(6, 7, 10, 40))

    x = int(110 * sc)
    d.rectangle([x, int(300 * sc), x + int(54 * sc), int(304 * sc)], fill=GOLD + (255,))
    d.text((x, int(326 * sc)), slide["kicker"], font=ctx["font_b"](int(28 * sc)), fill=GOLD + (255,))

    title = slide["title"]
    d.multiline_text((x, int(374 * sc)), title, font=ctx["font_b"](int(100 * sc)),
                     fill=WHITE + (255,), spacing=int(18 * sc))
    ty = int(374 * sc) + int(100 * sc) * (title.count("\n") + 1) + int(18 * sc) * title.count("\n") \
        + int(34 * sc)
    d.text((x, ty), slide["sub"], font=ctx["font_r"](int(40 * sc)), fill=(206, 214, 226, 255))

    out = ctx["proj"] / "slides" / f"hook{idx + 1:02d}.png"
    img.save(out)
    return out


# ---------------------------------------------------------------- 分段

def clip_path(slide, args):
    pool = Path(args.clips_real if slide.get("clip_kind") == "real" else args.clips_anime)
    return pool / f"{slide['clip']}.mp4"


def build_segment(idx, slide, dur, out, ctx, args, ffmpeg):
    clip = clip_path(slide, args)
    if not clip.exists():
        raise FileNotFoundError(f"缺少分镜: {clip}")

    W, H, fps = ctx["W"], ctx["H"], ctx["fps"]
    px = ctx["panel_x"]
    panel_w = W - px

    if slide["kind"] == "card":
        png = render_card(slide, idx, ctx)
        fc = (f"[1:v]scale={panel_w}:{H}:force_original_aspect_ratio=increase,"
              f"crop={panel_w}:{H},setsar=1[p];"
              f"[0:v][p]overlay={px}:0:shortest=0,fade=t=in:st=0:d=0.22[v]")
    else:
        png = render_hook(slide, idx, ctx)
        fc = (f"[1:v]scale={W}:{H}:force_original_aspect_ratio=increase,"
              f"crop={W}:{H},gblur=sigma=42,eq=brightness=-0.16:saturation=0.85[bg];"
              f"[1:v]scale={panel_w}:{H}:force_original_aspect_ratio=increase,"
              f"crop={panel_w}:{H},setsar=1[fg];"
              f"[bg][fg]overlay=W-w:0[tmp];"
              f"[tmp][0:v]overlay=0:0:format=auto,fade=t=in:st=0:d=0.22[v]")

    run([ffmpeg, "-y", "-loop", "1", "-i", str(png),
         "-stream_loop", "-1", "-i", str(clip),
         "-filter_complex", fc, "-map", "[v]",
         "-t", f"{dur:.3f}", "-r", str(fps),
         "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
         str(out)])


# ---------------------------------------------------------------- 音频

def build_audio(cuts, total, proj, bgm, ffmpeg):
    mix = proj / "audio" / "mix.wav"
    inputs = []
    filters = []
    base = 0
    if bgm:
        inputs += ["-i", str(bgm)]
        base = 1

    for i, cut in enumerate(cuts):
        inputs += ["-i", cut["file"]]
        delay = int(cut["start"] * 1000)
        filters.append(
            f"[{base + i}:a]aresample=48000,aformat=channel_layouts=mono,"
            f"highpass=f=80,loudnorm=I=-12:TP=-1.5:LRA=5,"
            f"adelay={delay}|{delay}[n{i}]"
        )

    labels = "".join(f"[n{i}]" for i in range(len(cuts)))
    voice_mix = f"{labels}amix=inputs={len(cuts)}:normalize=0[na]"

    if bgm:
        fc = (";".join(filters) + ";" +
              f"[0:a]aresample=48000,volume=-14dB,"
              f"afade=t=in:st=0:d=1.5,afade=t=out:st={total - 4:.2f}:d=4[bg];" +
              voice_mix + ";" +
              f"[bg][na]amix=inputs=2:normalize=0,"
              f"apad=whole_dur={total + 0.12:.3f},"
              f"alimiter=limit=0.85:level=false[a]")
    else:
        fc = (";".join(filters) + ";" +
              voice_mix + "," +
              f"apad=whole_dur={total + 0.12:.3f},"
              f"alimiter=limit=0.85:level=false[a]")

    run([ffmpeg, "-y", *inputs, "-filter_complex", fc, "-map", "[a]",
         "-t", f"{total:.3f}", "-ar", "48000", "-ac", "2", str(mix)])
    return mix


# ---------------------------------------------------------------- 字幕

def build_subtitles(cuts, proj):
    lines, n = [], 1

    def tc(t):
        h, rest = divmod(t, 3600)
        m, s = divmod(rest, 60)
        return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int(round((s - int(s)) * 1000)):03d}"

    for cut in cuts:
        lines.append(f"{n}\n{tc(cut['start'] + 0.05)} --> {tc(cut['end'])}\n{cut['text']}\n")
        n += 1

    srt = proj / "subtitles" / "explainer.srt"
    srt.parent.mkdir(parents=True, exist_ok=True)
    srt.write_text("\n".join(lines), encoding="utf-8")
    return srt


# ---------------------------------------------------------------- 主流程

def main():
    ap = argparse.ArgumentParser(description="16:9 解说视频构建器")
    ap.add_argument("--project", default="output")
    ap.add_argument("--content", default="content/explainer.json")
    ap.add_argument("--clips-real", default="assets/clips/real")
    ap.add_argument("--clips-anime", default="assets/clips/anime")
    ap.add_argument("--bgm", default=None)
    ap.add_argument("--ffmpeg", default=None)
    ap.add_argument("--width", type=int, default=None)
    ap.add_argument("--height", type=int, default=None)
    ap.add_argument("--fps", type=int, default=None)
    ap.add_argument("--font-bold", default=None)
    ap.add_argument("--font-regular", default=None)
    ap.add_argument("--sub-font", default="Microsoft YaHei")
    ap.add_argument("--force", action="store_true", help="重建已存在的分段")
    args = ap.parse_args()

    proj = Path(args.project)
    content = json.loads(Path(args.content).read_text(encoding="utf-8"))
    video = content.get("video", {})
    lines = content["lines"]

    W = args.width or video.get("width", 1920)
    H = args.height or video.get("height", 1080)
    fps = args.fps or video.get("fps", 24)
    tail = video.get("tail", 4.2)

    cuts_path = proj / "audio" / "narr" / "cuts.json"
    if not cuts_path.exists():
        raise SystemExit(f"缺少 {cuts_path}，请先运行 scripts/gen_narration.py")
    cuts = json.loads(cuts_path.read_text(encoding="utf-8"))

    ffmpeg = find_ffmpeg(args.ffmpeg)
    for sub in ("slides", "segments", "final", "audio", "subtitles"):
        (proj / sub).mkdir(parents=True, exist_ok=True)

    bold_path = resolve_font(args.font_bold, bold=True)
    reg_path = resolve_font(args.font_regular, bold=False)
    sc = H / 1080

    ctx = {
        "W": W, "H": H, "fps": fps, "sc": sc,
        "panel_x": int(W * 0.675),
        "proj": proj,
        "footer": content.get("footer", ""),
        "total": len(lines),
        "font_b": lambda size: make_font(bold_path, size),
        "font_r": lambda size: make_font(reg_path, size),
    }

    cuts, total = build_timeline(cuts, lines, fps, tail)
    print(f"[build] {W}x{H} @ {fps}fps, total={total:.3f}s")
    for cut in cuts:
        print(f"  {cut['label']} {cut['start']:>6.2f} → {cut['end']:>6.2f}  ({cut['duration']:.2f}s)")

    segs = []
    for i, cut in enumerate(cuts):
        end = cuts[i + 1]["start"] if i + 1 < len(cuts) else total
        segs.append((i, lines[i]["slide"], round(end - cut["start"], 3)))

    for i, slide, dur in segs:
        out = proj / "segments" / f"seg{i + 1:02d}.mp4"
        if out.exists() and out.stat().st_size > 100_000 and not args.force:
            print(f"[seg] {i + 1:02d} 已存在，跳过")
            continue
        print(f"[seg] {i + 1:02d} {slide['clip']} {dur:.2f}s")
        build_segment(i, slide, dur, out, ctx, args, ffmpeg)

    lst = proj / "segments" / "list.txt"
    lst.write_text(
        "".join(f"file '{(proj / 'segments' / f'seg{i + 1:02d}.mp4').as_posix()}'\n"
                for i, _, _ in segs),
        encoding="utf-8",
    )
    concat = proj / "segments" / "concat.mp4"
    run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(concat)])
    print("[build] concat ok")

    mix = build_audio(cuts, total, proj, args.bgm, ffmpeg)
    print("[build] mix ok")

    srt = build_subtitles(cuts, proj)

    final = proj / "final" / "explainer_16x9_final.mp4"
    style = (f"FontName={args.sub_font},FontSize={max(18, int(34 * sc))},"
             f"PlayResX={W},PlayResY={H},"
             "PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,"
             f"Outline={max(1, int(2 * sc))},Shadow=0,Alignment=2,MarginV={int(64 * sc)}")
    run([ffmpeg, "-y", "-i", str(concat), "-i", str(mix),
         "-vf", f"tpad=stop_mode=clone:stop_duration=1.2,"
                f"subtitles={srt.name}:force_style='{style}'",
         "-map", "0:v", "-map", "1:a", "-r", str(fps),
         "-c:v", "libx264", "-preset", "slow", "-crf", "19", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
         "-t", f"{total:.3f}", "-movflags", "+faststart", str(final)],
        cwd=str(srt.parent))
    print(f"[build] final -> {final}")


if __name__ == "__main__":
    main()
