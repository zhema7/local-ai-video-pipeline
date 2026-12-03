# 素材目录

本目录下的视频/音频文件不入库（见 `.gitignore`）。请按以下结构放置：

```text
assets/
├── clips/
│   ├── real/      真人分镜   s01.mp4 … s09.mp4
│   └── anime/     动漫分镜   s01.mp4 … s09.mp4
└── bgm.wav        背景音乐
```

要求：

- 分镜单段时长 ≥ 12 秒（构建时会循环播放补齐段长）。
- 分辨率建议 1080P 或更高，横竖均可（构建时会裁切）。
- 编码 H.264，帧率不限。
- 文件名与 `content/explainer.json` 中每段的 `clip` 字段对应。

B-roll 可以用任意方式生成（实拍、MiniMax H3、SDXL + 视频模型等），本仓库只负责组装。
