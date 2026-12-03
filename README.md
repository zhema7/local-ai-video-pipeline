# local-ai-video-pipeline

本地短视频生成工作流：**SDXL 定妆/场景 → MiniMax H3 图生视频 → 质检 → 配音 → 对口型（MuseTalk v15） → 合成**。全链路离线（配音可选云端 Edge TTS），RTX 3080 10GB 可跑。

实测环境 i7-12700K / RTX 3080 10GB / 32GB RAM / Windows 11：

| 指标 | 实测 |
|---|---|
| 单镜生成（8~11 秒素材） | 6.5 ~ 12.7 分钟 |
| 单镜对口型（MuseTalk v15, fp16） | 2 ~ 4 分钟 / 10 秒 |
| 90 秒竖屏成片 | 约 110 分钟 GPU 时间（含对口型） |
| 峰值显存 | 视频引擎 10GB，MuseTalk fp16 约 7GB |
| 模型占盘 | 约 55 GB（含 MuseTalk + Whisper + DWPose） |
| 成片规格 | 1080×1920 / 24fps / H.264 + AAC |

> 不是「一句话生成电影」：单镜上限 11~12 秒，长片靠剪辑拼接；角色一致性靠参考图 + 固定外观描述维持；对口型只对有旁白的分镜逐镜处理。

## 工作流

```text
① 定妆/场景        SDXL 系（RealVisXL / SDXL Base / Animagine）
      │             参考图 + 固定外观描述，锁定角色一致性
      ▼
② 分镜脚本         config/project.json：秒数 / seed / 参考图 / prompt
      │
      ▼
③ 图生视频         MiniMax H3 ref2va，768×1344@24，DMD 蒸馏
      │             两段式采样：8 步构图 → latent 上采样 → 3 步补细节
      ▼
④ 质检            黑帧 / 冻结 / 时长 / 分辨率（ffmpeg，CPU）
      │
      ▼
⑤ 配音            Edge TTS 或 CosyVoice3 → 逐句对齐 cuts.json
      │
      ▼
⑥ 对口型          MuseTalk v15 逐镜驱动，旁白音频 → 嘴型同步
      │             仅处理有旁白的分镜，其余原样复制
      ▼
⑦ 合成            concat → 调色 → 混音 → 字幕 → 1080×1920 成片
```

视频链路与音频链路解耦：视频只吃分镜秒数，音频只吃 `cuts.json`，换配音不用重跑画面。MuseTalk 逐镜（8-12 秒）比整段成片更稳：人脸检测不抖、错位只影响单镜。

## 仓库结构

```text
├── config/project.example.json   分镜与旁白配置示例
├── scripts/
│   ├── gen_assets.py             ① SDXL 定妆/场景（diffusers）
│   ├── gen_clips.py              ② MiniMax H3 图生视频（freevideo CLI）
│   ├── qa_clips.py               ③ 黑帧/冻结/时长质检
│   ├── tts.py                    ④ Edge TTS 旁白 + cuts.json
│   ├── lip_sync.py               ⑤ MuseTalk v15 逐镜对口型
│   ├── assemble.py               ⑥ 拼接/调色/混音/字幕（自动读 clips_lip/）
│   └── run_all.ps1               Windows 串联执行（6 阶段）
├── docs/
│   ├── workflow.md               六阶段完整流程与参数（含对口型）
│   ├── optimization.md           优化方案（重点）
│   ├── environment.md            五套 Python 环境隔离
│   ├── performance.md            实测数据与预算
│   └── troubleshooting.md        报错对照表
└── requirements.txt              edge-tts, Pillow, pyyaml
```

## 快速开始

### 1. 环境

按 [docs/environment.md](docs/environment.md) 准备环境，另加 MuseTalk 独立 venv（不要和其它环境混装 CUDA 版本）：

| 环境 | 用途 | Python / CUDA |
|---|---|---|
| unified | MiniMax H3 视频引擎 | 3.12 / CUDA 13 |
| ComfyUI venv | SDXL 生图 | 3.12 / CUDA 12.6 |
| **MuseTalk venv** | 对口型 | **3.11 / CUDA 12.1** |
| facesim | 人脸一致性质检 | CPU |
| 任意 Python 3.10+ | TTS 与合成 | 只需 ffmpeg |

#### MuseTalk 安装

```powershell
# 1. 创建 venv（Python 3.11）
& "C:\Users\roy18\AppData\Roaming\uv\python\cpython-3.11.18-windows-x86_64-none\python.exe" `
  -m venv E:\AI\MuseTalk\venv

# 2. 装 PyTorch 2.4.1 + CUDA 12.1
& E:\AI\MuseTalk\venv\Scripts\pip.exe install torch==2.4.1 torchvision==0.19.1 torchaudio==2.4.1 `
  --index-url https://download.pytorch.org/whl/cu121

# 3. 装 MuseTalk 依赖
& E:\AI\MuseTalk\venv\Scripts\pip.exe install -r E:\AI\MuseTalk\requirements.txt

# 4. 装 mmcv 全家桶（Windows + Python 3.11 用预编译 wheel）
& E:\AI\MuseTalk\venv\Scripts\pip.exe install --no-cache-dir -U openmim
& E:\AI\MuseTalk\venv\Scripts\mim.exe install mmengine
& E:\AI\MuseTalk\venv\Scripts\mim.exe install mmcv==2.2.0
& E:\AI\MuseTalk\venv\Scripts\mim.exe install mmdet==3.4.0
& E:\AI\MuseTalk\venv\Scripts\mim.exe install mmpose==1.3.0

# 5. 下模型权重（MuseTalk v15 + sd-vae-ft-mse + whisper-tiny + DWPose + face-parse-bisent）
$env:HF_ENDPOINT = "https://hf-mirror.com"
cd E:\AI\MuseTalk
.\download_weights.bat
```

### 2. 配置

复制 [config/project.example.json](config/project.example.json)，按分镜填写 `seconds / seed / refs / prompt`，并把参考图放进 `assets/`。旁白 `narration.lines` 的时间戳直接决定哪些分镜会被 MuseTalk 处理。

### 3. 执行

```powershell
# ① 定妆 + 场景（ComfyUI venv）
python scripts/gen_assets.py --config config/project.json --checkpoint-dir models/checkpoints

# ② 分镜视频（视频引擎环境）
python scripts/gen_clips.py --config config/project.json `
  --freevideo "E:\AI\FreeVideo\app\envs\unified\Scripts\freevideo.exe"

# ③ 质检
python scripts/qa_clips.py --config config/project.json

# ④ 旁白
python scripts/tts.py --config config/project.json

# ⑤ 对口型（MuseTalk 专用 venv）
python scripts/lip_sync.py --config config/project.json `
  --musetalk "E:\AI\MuseTalk" `
  --musetalk-python "E:\AI\MuseTalk\venv\Scripts\python.exe" `
  --use-float16

# ⑥ 合成（assemble 自动优先读 clips_lip/，不存在则回退 clips/）
python scripts/assemble.py --config config/project.json
```

或一键：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_all.ps1 `
  -Config config\project.json `
  -FreeVideo "E:\AI\FreeVideo\app\envs\unified\Scripts\freevideo.exe" `
  -MuseTalk "E:\AI\MuseTalk" `
  -MuseTalkPython "E:\AI\MuseTalk\venv\Scripts\python.exe"
```

跳过任何阶段用 `-SkipAssets -SkipClips -SkipQA -SkipTTS -SkipLipSync -SkipAssemble`。
强制重跑用 `-Force`。

产物默认在 `output/<project>/`：`assets/ clips/ clips_lip/ audio/ audio_lip/ final/`。

## 优化方案（摘要）

完整原理、测法与数据见 [docs/optimization.md](docs/optimization.md)。

| # | 优化 | 效果 |
|---|---|---|
| 1 | 两段式采样：低分辨率 8 步构图 → latent 上采样 → 高分辨率 3 步补细节 | 同画质省约 **60%** 时间 |
| 2 | 单镜控制在 **264 帧**以内，避免触发 `low_memory_mode` | 避免 **−35%** 速度 |
| 3 | 动作幅度写进提示词动词，而非找参数 | 幅度 **+36%** |
| 4 | 五套 Python 环境隔离，不合并依赖 | 消除 CUDA / ABI 崩溃 |
| 5 | 旁白单独 loudnorm、BGM 固定衰减，不用侧链/整体 loudnorm | 旁白不再被 BGM 盖住 |
| 6 | 音画总长对齐整帧 + 音频 `apad` 补齐 | 消除音画不同步 |
| 7 | MuseTalk 逐镜 fp16，batch-size=8 | 3080 10GB 可跑，每镜 2-4 分钟 |
| 8 | MuseTalk `bbox_shift` 微调嘴巴开合（负=闭嘴，正=张嘴） | 解决张嘴过度/不足 |
| 9 | `clips_lip/` 回退机制：MuseTalk 输出失败不阻断合成 | 容错 |

## 能力边界

- 单镜 11~12 秒上限，超过靠剪辑拼接。
- MuseTalk 对人脸太小（<256×256）、角度太偏的分镜可能检测失败（自动回退原 clip）。
- MuseTalk 嘴部只改脸部局部区域，融合边缘偶有瑕疵——复杂场景可调高 `--bbox-shift`。
- 角色一致性是「参考图 + 固定描述」级别，不是训练级锁定。

## 文档

| 文档 | 内容 |
|---|---|
| [docs/workflow.md](docs/workflow.md) | 六阶段流程、配置字段、每步命令（含对口型完整参数） |
| [docs/optimization.md](docs/optimization.md) | 采样 / 帧数 / 动作 / 环境 / 音频 / 对口型优化 |
| [docs/environment.md](docs/environment.md) | 五套环境与冲突原因 |
| [docs/performance.md](docs/performance.md) | 实测耗时、显存、带宽 |
| [docs/troubleshooting.md](docs/troubleshooting.md) | 报错对照表 |

## 许可

- 代码：[MIT](LICENSE)
- 模型与素材：各自遵循原始许可证。MuseTalk 代码 MIT、模型可商用但 HDTF 数据集需向原主核实；SDXL 系多为 CreativeML OpenRAIL++-M；**insightface 官方预训练模型仅限非商业研究**；Edge TTS 调用微软服务，商用前请核对服务条款。
