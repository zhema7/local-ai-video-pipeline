# 素材目录

素材不入库（见 `.gitignore`）。每个项目目录结构：

```text
output/<project>/
├── assets/                ① 定妆图 / 场景母版（gen_assets.py 产出）
│   ├── hero.png
│   └── scene_arena.png
├── media/                 gen_clips.py 生成的 ref2va 输入清单
├── prompt/                gen_clips.py 读取的分镜提示词（可选）
├── clips/                 ② 分镜视频 s01.mp4 … sNN.mp4
├── audio/
│   ├── narr/              ④ 旁白 wav + cuts.json
│   └── mix.wav
├── subtitles/             ⑤ 字幕
└── final/                 成片
```

参考图要求：

- 建议 832×1216 或 1216×832，人物半身/全身清晰。
- 同一角色的参考图在所有分镜中保持一致，这是角色一致性的唯一来源。
- 分镜 `refs` 路径相对于项目目录，例如 `assets/hero.png`。
