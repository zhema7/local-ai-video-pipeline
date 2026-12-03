#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 Edge TTS 生成旁白，并写出 cuts.json 时间轴。

用法:
    python scripts/gen_narration.py --project output
    python scripts/gen_narration.py --voice zh-CN-YunjianNeural --rate "+8%"
"""

import argparse
import asyncio
import json
import shutil
import subprocess
import sys
import wave
from pathlib import Path


def find_ffmpeg(explicit: str | None) -> str:
    for candidate in (explicit, shutil.which("ffmpeg")):
        if candidate:
            return candidate
    raise SystemExit("找不到 ffmpeg，请安装后加入 PATH，或用 --ffmpeg 指定路径")


async def synthesize(text: str, voice: str, rate: str, pitch: str, mp3: Path) -> None:
    import edge_tts

    communicate = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
    await communicate.save(str(mp3))


def to_wav(ffmpeg: str, mp3: Path, wav: Path) -> float:
    subprocess.run(
        [ffmpeg, "-y", "-i", str(mp3),
         "-af", "aresample=24000,aformat=channel_layouts=mono",
         "-c:a", "pcm_s16le", str(wav)],
        check=True, capture_output=True,
    )
    with wave.open(str(wav), "rb") as w:
        return w.getnframes() / w.getframerate()


def main() -> None:
    ap = argparse.ArgumentParser(description="Edge TTS 旁白生成")
    ap.add_argument("--content", default="content/explainer.json")
    ap.add_argument("--project", default="output")
    ap.add_argument("--voice", default=None, help="覆盖 content 中的 voice")
    ap.add_argument("--rate", default=None, help="语速，如 +5%%")
    ap.add_argument("--pitch", default=None, help="音高，如 +0Hz")
    ap.add_argument("--ffmpeg", default=None)
    ap.add_argument("--force", action="store_true", help="重新生成已存在的旁白")
    args = ap.parse_args()

    content = json.loads(Path(args.content).read_text(encoding="utf-8"))
    narration = content.get("narration", {})
    voice = args.voice or narration.get("voice", "zh-CN-YunxiNeural")
    rate = args.rate or narration.get("rate", "+0%")
    pitch = args.pitch or narration.get("pitch", "+0Hz")
    lines = content["lines"]

    out_dir = Path(args.project) / "audio" / "narr"
    out_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg = find_ffmpeg(args.ffmpeg)

    print(f"[tts] voice={voice} rate={rate} pitch={pitch}")
    print(f"[tts] output={out_dir}")

    cuts = []
    for line in lines:
        label = line["id"]
        text = line["text"]
        wav = out_dir / f"{label}.wav"
        mp3 = out_dir / f"{label}.mp3"

        if wav.exists() and not args.force:
            with wave.open(str(wav), "rb") as w:
                dur = w.getnframes() / w.getframerate()
            print(f"  - {label}: 已存在 {dur:.2f}s，跳过")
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
    total = sum(c["duration"] for c in cuts)
    print(f"[tts] 共 {len(cuts)} 句，总时长 {total:.2f}s")
    print(f"[tts] 时间轴 -> {cuts_path}")


if __name__ == "__main__":
    main()
