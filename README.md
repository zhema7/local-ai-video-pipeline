# local-ai-video-pipeline

本地短视频生成工作流与优化方案：**SDXL 定妆/场景 → MiniMax H3 图生视频 → 质检 → 配音 → 合成**，全链路离线（配音可选云端 Edge TTS），10GB 显存可跑。

实测环境 i7-12700K / RTX 3080 10GB / 32GB RAM / Windows 11：

| 指标 | 实测 |
|---|---|
| 单镜生成（8~11 秒素材） | 6.5 ~ 12.7 分钟 |
| 90 秒竖屏成片 | 约 85 分钟 GPU 时间 |
| 平均吞吐 | 约 56 秒产出 1 秒视频 |
| 峰值显存 | 10GB 够用 |
| 峰值内存 | 19~20 GB / 32 GB |
| 模型占盘 | 约 40 GB |
| 成片规格 | 1080×1920 / 24fps / H.264 + AAC |

> 不是「一句话生成电影」：单镜上限 11~12 秒，长片靠剪辑拼接；没有口型同步；角色一致性靠参考图 + 固定外观描述维持。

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
⑤ 配音 + 合成     Edge TTS 或 CosyVoice3 → 逐句对齐 → concat → 调色 → 混音 → 字幕
      ▼
   1080×1920 成片
```

视频链路与音频链路解耦：视频只吃分镜秒数，音频只吃 `cuts.json`，换配音不用重跑画面。

## 仓库结构

```text
├── config/project.example.json   分镜与旁白配置示例
├── scripts/
│   ├── gen_assets.py             ① SDXL 定妆/场景（diffusers）
│   ├── gen_clips.py              ② MiniMax H3 图生视频（freevideo CLI）
│   ├── qa_clips.py               ③ 黑帧/冻结/时长质检
│   ├── tts.py                    ④ Edge TTS 旁白 + cuts.json
│   ├── assemble.py               ⑤ 拼接/调色/混音/字幕
│   └── run_all.ps1               Windows 串联执行
├── docs/
│   ├── workflow.md               五阶段完整流程与参数
│   ├── optimization.md           优化方案（重点）
│   ├── environment.md            四套 Python 环境隔离
│   ├── performance.md            实测数据与预算
│   └── troubleshooting.md        报错对照表
└── assets/README.md              素材目录规范
```

## 快速开始

### 1. 环境

按 [docs/environment.md](docs/environment.md) 准备四套隔离环境（不要合并）：

| 环境 | 用途 |
|---|---|
| unified | 视频引擎（CUDA 13） |
| ComfyUI venv | SDXL 生图（CUDA 12.6） |
| facesim | 人脸一致性质检（CPU） |
| 任意 Python 3.10+ | TTS 与合成（只需 ffmpeg） |

```bash
pip install -r requirements.txt
```

### 2. 配置

复制 [config/project.example.json](config/project.example.json)，按分镜填写 `seconds / seed / refs / prompt`，并把参考图放进 `assets/ref/`。

### 3. 执行

```powershell
# ① 定妆 + 场景（ComfyUI venv）
python scripts/gen_assets.py --config config/project.json --checkpoint-dir models/checkpoints

# ② 分镜视频（视频引擎环境）
python scripts/gen_clips.py --config config/project.json `
  --freevideo "C:\FreeVideo\app\envs\unified\Scripts\freevideo.exe"

# ③ 质检
python scripts/qa_clips.py --config config/project.json

# ④ 旁白
python scripts/tts.py --config config/project.json

# ⑤ 合成
python scripts/assemble.py --config config/project.json
```

或一键：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_all.ps1 `
  -Config config\project.json `
  -FreeVideo "C:\FreeVideo\app\envs\unified\Scripts\freevideo.exe"
```

产物默认在 `output/<project>/`：`assets/ clips/ audio/ final/`。

## 优化方案（摘要）

完整原理、测法与数据见 [docs/optimization.md](docs/optimization.md)。

| # | 优化 | 效果 |
|---|---|---|
| 1 | 两段式采样：低分辨率 8 步构图 → latent 上采样 → 高分辨率 3 步补细节 | 同画质省约 **60%** 时间 |
| 2 | 单镜控制在 **264 帧**以内，避免触发 `low_memory_mode` | 避免 **−35%** 速度 |
| 3 | 动作幅度写进提示词动词，而非找参数 | 幅度 **+36%** |
| 4 | 四套 Python 环境隔离，不合并依赖 | 消除 CUDA / ABI 崩溃 |
| 5 | 旁白单独 loudnorm、BGM 固定衰减，不用侧链/整体 loudnorm | 旁白不再被 BGM 盖住 |
| 6 | 音画总长对齐整帧 + 音频 `apad` 补齐 | 消除音画不同步 |

## 能力边界

- 单镜 11~12 秒上限，超过靠剪辑拼接。
- 没有 lip-sync，旁白与口型不对齐。
- 复杂手部动作、快速多人交互容易崩。
- 角色一致性是「参考图 + 固定描述」级别，不是训练级锁定。

## 文档

| 文档 | 内容 |
|---|---|
| [docs/workflow.md](docs/workflow.md) | 五阶段流程、配置字段、每步命令 |
| [docs/optimization.md](docs/optimization.md) | 采样 / 帧数 / 动作 / 环境 / 音频优化 |
| [docs/environment.md](docs/environment.md) | 四套环境与冲突原因 |
| [docs/performance.md](docs/performance.md) | 实测耗时、显存、带宽 |
| [docs/troubleshooting.md](docs/troubleshooting.md) | 15 条报错对照 |

## 许可

- 代码：[MIT](LICENSE)
- 模型与素材：各自遵循原始许可证。SDXL 系多为 CreativeML OpenRAIL++-M；Animagine 为 Fair AI Public License 1.0-SD；**insightface 官方预训练模型仅限非商业研究**；Edge TTS 调用微软服务，商用前请核对服务条款。
