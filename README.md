# local-ai-video-pipeline

把「旁白文案 + B-roll 分镜 + 幻灯片配置」编译成一条 1080P 16:9 解说成片。

旁白用 **Edge TTS**（微软云端，中文咬字清晰、免费），画面用 ffmpeg 合成，字幕自动烧录。整体只需要 Python + ffmpeg，不依赖 GPU。

```text
content/explainer.json ──► Edge TTS ──► n01.wav … n10.wav + cuts.json
                                        │
B-roll 分镜（真人 / 动漫）───────────────┤
                                        ▼
                              build_video.py
       PIL 渲染卡片 ──► ffmpeg 分段合成 ──► concat ──► 混音 ──► 字幕烧录
                                        │
                                        ▼
                          output/final/explainer_16x9_final.mp4
```

## 这不是什么

- 不是「一句话生成电影」。本仓库负责**成片组装**：旁白、分镜、字幕、混音。
- 不生成 B-roll 视频。分镜需要预先准备好（可用 MiniMax H3 / SDXL 等本地管线生成，见 [docs/deploy.md](docs/deploy.md)）。
- 没有口型同步。旁白与画面不做 lip-sync。

## 成片规格（实测）

| 项目 | 值 |
|---|---|
| 分辨率 / 帧率 | 1920×1080 / 24fps |
| 编码 | H.264 (CRF 19) + AAC 192k 48kHz 立体声 |
| 时长 | 约 1 分 50 秒（10 段旁白） |
| 响度 | 约 −17 LUFS / −4 dBTP |
| 合成耗时 | 约 1 分钟（不含旁白生成） |
| GPU | 不需要 |

## 快速开始

### 1. 环境

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

还需要系统里能调用 `ffmpeg`（建议 full build）：

```bash
# Windows
winget install Gyan.FFmpeg
# macOS
brew install ffmpeg
# Ubuntu
sudo apt install ffmpeg
```

### 2. 准备素材

```text
assets/
├── clips/
│   ├── real/     s01.mp4 … s09.mp4    真人分镜
│   └── anime/    s01.mp4 … s09.mp4    动漫分镜
└── bgm.wav                            背景音乐
```

分镜建议 1080P 竖版或横版，单段 ≥ 12 秒（会被循环播放覆盖到段长）。

### 3. 配置文案

编辑 [content/explainer.json](content/explainer.json)：

```json
{
  "video": { "width": 1920, "height": 1080, "fps": 24, "tail": 4.2 },
  "narration": { "voice": "zh-CN-YunxiNeural", "rate": "+5%", "pitch": "+0Hz" },
  "lines": [
    {
      "id": "n01",
      "start": 0.6,
      "text": "不用云端，不开会员，一张十G显存的老显卡，在本机跑出一分钟高清成片。",
      "slide": {
        "kind": "hook",
        "kicker": "本地 · 离线 · 零 API",
        "title": "10G 显卡\n跑出 1080P 成片",
        "sub": "不用云端，不开会员",
        "clip": "s01",
        "clip_kind": "real"
      }
    }
  ]
}
```

`kind` 支持两种：

| kind | 版式 |
|---|---|
| `hook` | 全屏 B-roll + 左侧压暗 + 大标题 |
| `card` | 左侧文字卡片 + 右侧 B-roll 竖条 |

### 4. 一键构建

```powershell
# Windows
powershell -ExecutionPolicy Bypass -File scripts\deploy.ps1 `
  -ClipsReal assets\clips\real `
  -ClipsAnime assets\clips\anime `
  -Bgm assets\bgm.wav
```

```bash
# macOS / Linux
python scripts/gen_narration.py --project output
python scripts/build_video.py --project output \
  --clips-real assets/clips/real \
  --clips-anime assets/clips/anime \
  --bgm assets/bgm.wav
```

产物：

```text
output/
├── audio/narr/n01.wav … n10.wav + cuts.json
├── audio/mix.wav
├── slides/*.png
├── segments/seg01.mp4 … seg10.mp4
├── subtitles/explainer.srt
└── final/explainer_16x9_final.mp4
```

## 换音色

```bash
python scripts/gen_narration.py --voice zh-CN-YunjianNeural --rate "+8%"
```

查看全部中文语音：

```bash
edge-tts --list-voices | findstr zh-
```

常用：`zh-CN-YunxiNeural`（云希）/ `zh-CN-YunjianNeural`（云健）/ `zh-CN-YunxiaNeural`（云夏）/ `zh-CN-YunyangNeural`（云扬）

## 参数说明

`build_video.py` 主要参数：

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--project` | `output` | 产物目录 |
| `--content` | `content/explainer.json` | 文案与幻灯片配置 |
| `--clips-real` | `assets/clips/real` | 真人分镜目录 |
| `--clips-anime` | `assets/clips/anime` | 动漫分镜目录 |
| `--bgm` | 无 | 背景音乐，缺省则不加 BGM |
| `--ffmpeg` | `FFMPEG` 环境变量 / PATH | ffmpeg 可执行文件 |
| `--width` / `--height` | 1920 / 1080 | 输出分辨率 |
| `--fps` | 24 | 输出帧率 |
| `--font-bold` / `--font-regular` | 自动探测系统中文字体 | 卡片字体 |
| `--sub-font` | `Microsoft YaHei` | 字幕字体名 |

## 混音策略

这是踩坑后的结论，**不要改成侧链压缩或整体 loudnorm**：

```text
旁白 → highpass 80Hz → loudnorm I=-12 LUFS → 按 start 时间 adelay
BGM  → volume=-14dB → 首尾淡入淡出
两者 → amix normalize=0（旁白主导）→ apad → alimiter 0.85
```

- 侧链压缩会让旁白停顿处的 BGM 回弹反超旁白，实测听不清。
- 整体 loudnorm 会把 BGM 空档能量拉起来，同样盖住旁白。
- 固定衰减 + 旁白单独增益，实测旁白比 BGM 高约 10 dB，稳定清晰。

详见 [docs/troubleshooting.md](docs/troubleshooting.md)。

## 完整本地生成（可选）

本仓库只做成片组装。如果你想把 B-roll 也用本地模型生成（MiniMax H3 + SDXL + 四套隔离 Python 环境），见 [docs/deploy.md](docs/deploy.md)。

## 依赖许可

- `edge-tts` 调用微软 Edge 朗读服务，使用前请确认符合其服务条款。
- `ffmpeg` 为 LGPL/GPL，取决于构建时的编译选项。
- 分镜素材与模型权重各自遵循其原始许可证。

## License

[MIT](LICENSE)
