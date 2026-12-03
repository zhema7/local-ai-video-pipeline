#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""④ 旁白生成（Edge TTS）+ cuts.json 时间轴。

为什么默认用 Edge TTS 而不是本地 CosyVoice3：
- 零样本克隆中文咬字容易糊，且自回归可能截断/重复；
- Edge TTS 中文发音稳定清晰，一次成功；
- 代价是生成时需要联网。完全离线场景见 docs/optimization.md 第 5 节。

用法:
    python scripts/tts.py --config config/project.json
    python scripts/tts.py --voice zh-CN-YunjianNeural --rate "+8%"
"""

import argparse
import asyncio
import json
import shutil
import subprocess
import wave
from pathlib import Path


def find_ffmpeg(explicit):
    for candidate in (explicit, shutil.which("ffmpeg")):
        if candidate:
            return candidate
    raise SystemExit("找不到 ffmpeg，请安装后加入 PATH，或用 --ffmpeg 指定")


async def synthesize(text, voice, rate, pitch, mp3):
    import edge_tts

    await edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).save(str(mp3))


def to_wav(ffmpeg, mp3, wav):
    subprocess.run(
        [ffmpeg, "-y", "-i", str(mp3),
         "-af", "aresample=24000,aformat=channel_layouts=mono",
         "-c:a", "pcm_s16le", str(wav)],
        check=True, capture_output=True)
    with wave.open(str(wav), "rb") as handle:
        return handle.getnframes() / handle.getframerate()


def main():
    ap = argparse.ArgumentParser(description="Edge TTS 旁白生成")
    ap.add_argument("--config", default="config/project.json")
    ap.add_argument("--project-dir", default=None)
    ap.add_argument("--voice", default=None)
    ap.add_argument("--rate", default=None)
    ap.add_argument("--pitch", default=None)
    ap.add_argument("--ffmpeg", default=None)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    proj = Path(args.project_dir or f"output/{cfg['project']}")
    narration = cfg["narration"]
    voice = args.voice or narration.get("voice", "zh-CN-YunxiNeural")
    rate = args.rate or narration.get("rate", "+0%")
    pitch = args.pitch or narration.get("pitch", "+0Hz")

    out_dir = proj / "audio" / "narr"
    out_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg = find_ffmpeg(args.ffmpeg)

    print(f"[tts] voice={voice} rate={rate} pitch={pitch}")

    cuts = []
    for line in narration["lines"]:
        label, text = line["id"], line["text"]
        wav = out_dir / f"{label}.wav"
        mp3 = out_dir / f"{label}.mp3"

        if wav.exists() and not args.force:
            with wave.open(str(wav), "rb") as handle:
                dur = handle.getnframes() / handle.getframerate()
            print(f"  - {label}: 已存在 {dur:.2f}s")
        else:
            asyncio.run(synthesize(text, voice, rate, pitch, mp3))
            dur = to_wav(ffmpeg, mp3, wav)
            mp3.unlink(missing_ok=True)
            print(f"  + {label}: {dur:.2f}s ({len(text)} 字 → {len(text) / dur:.1f} 字/s)")

        cuts.append({
            "label": label,
            "file": wav.as_posix(),
            "target": line["start"],
            "delay_ms": int(float(line["start"]) * 1000),
            "duration": round(dur, 3),
        })

    cuts_path = out_dir / "cuts.json"
    cuts_path.write_text(json.dumps(cuts, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[tts] {len(cuts)} 句，总时长 {sum(c['duration'] for c in cuts):.2f}s -> {cuts_path}")


if __name__ == "__main__":
    main()
