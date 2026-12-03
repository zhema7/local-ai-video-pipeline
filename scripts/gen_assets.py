#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""① 定妆 / 场景生成：SDXL 系单文件权重（diffusers）。

建议在 ComfyUI venv（torch 2.9 + CUDA 12.6）中运行，避免与视频引擎的 CUDA 13 冲突。

用法:
    python scripts/gen_assets.py --config config/project.json \
        --checkpoint-dir D:/models/checkpoints
"""

import argparse
import json
from pathlib import Path


def load_pipeline(ckpt_path, device, dtype):
    from diffusers import DPMSolverMultistepScheduler, StableDiffusionXLPipeline

    pipe = StableDiffusionXLPipeline.from_single_file(
        str(ckpt_path), torch_dtype=dtype, use_safetensors=True
    )
    pipe.scheduler = DPMSolverMultistepScheduler.from_config(pipe.scheduler.config)
    pipe.to(device)
    return pipe


def main():
    ap = argparse.ArgumentParser(description="SDXL 定妆 / 场景生成")
    ap.add_argument("--config", default="config/project.json")
    ap.add_argument("--project-dir", default=None)
    ap.add_argument("--checkpoint-dir", default="models/checkpoints")
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--fp32", action="store_true")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    proj = Path(args.project_dir or f"output/{cfg['project']}")
    out_dir = proj / "assets"
    out_dir.mkdir(parents=True, exist_ok=True)

    if not cfg.get("assets"):
        print("[assets] 配置里没有 assets，跳过")
        return

    import torch

    dtype = torch.float32 if args.fp32 else torch.float16
    cache = {}

    for job in cfg["assets"]:
        out = out_dir / job["name"]
        if out.exists() and out.stat().st_size > 50_000 and not args.force:
            print(f"[assets] skip {job['name']}（已存在）")
            continue

        ckpt = Path(args.checkpoint_dir) / job["checkpoint"]
        if not ckpt.exists():
            raise SystemExit(f"缺少权重: {ckpt}")

        key = str(ckpt.resolve())
        if key not in cache:
            print(f"[assets] load {ckpt.name}")
            cache[key] = load_pipeline(ckpt, args.device, dtype)
        pipe = cache[key]

        seed = int(job.get("seed", 0))
        generator = torch.Generator(device=args.device).manual_seed(seed)
        image = pipe(
            prompt=job["prompt"],
            negative_prompt=job.get("negative", ""),
            width=int(job.get("width", 832)),
            height=int(job.get("height", 1216)),
            num_inference_steps=int(job.get("steps", 30)),
            guidance_scale=float(job.get("cfg", 7.0)),
            generator=generator,
        ).images[0]
        image.save(out)
        print(f"[assets] ok {out}  ({job.get('width', 832)}x{job.get('height', 1216)}, seed={seed})")

    print("[assets] done")


if __name__ == "__main__":
    main()
