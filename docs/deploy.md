# 完整本地生成管线（可选）

本仓库的 `build_video.py` 只负责**成片组装**。如果你想连 B-roll 画面也从零本地生成，本页给出一条参考路线。

> 实测环境：i7-12700K / RTX 3080 10GB / 32GB RAM / Windows 11

## 1. 整体链路

```text
剧本（分镜秒数 / seed / 参考图 / 旁白文本）
  │
  ├─ ① 文生图    SDXL 系 → 角色定妆图 + 场景母版
  ├─ ② 图生视频  MiniMax H3 (ref2va) → 9 个分镜 768×1344@24
  ├─ ③ 视频质检  黑帧 / 冻结 / 时长 / 人脸一致性
  ├─ ④ 旁白      Edge TTS（本仓库）或 CosyVoice3（离线）
  └─ ⑤ 合成      本仓库 build_video.py
```

设计要点：**视频链路与音频链路完全解耦**。视频只吃分镜秒数，音频只吃 `cuts.json`，所以换视觉风格不用改配音和字幕时间轴。

## 2. 硬件与耗时

| 项目 | 实测 |
|---|---|
| 单镜生成 | 6.5 ~ 12.7 分钟（8~11 秒素材） |
| 90 秒成片 | 约 85 分钟 GPU 时间 |
| 平均吞吐 | 约 56 秒产出 1 秒视频 |
| 显存占用 | 10GB 够用 |
| 内存占用 | 峰值 19~20 GB / 32 GB |
| 模型占盘 | 约 40 GB |

单镜上限 11~12 秒，长片靠剪辑拼接；没有 lip-sync。

## 3. 四套 Python 环境（不要合并）

| 环境 | 用途 | 关键版本 | 不能混用的原因 |
|---|---|---|---|
| unified | 视频生成 / 合成 / QA | Python 3.12 + torch 2.13 + CUDA 13 | 引擎按 CUDA 13 编译 |
| ComfyUI venv | 文生图 | torch 2.9 + CUDA 12.6 | CUDA 版本不同，混用直接崩 |
| facesim | 人脸一致性 | 独立 numpy / onnxruntime | 与主环境 ABI 冲突 |
| CosyVoice | 离线 TTS | 复用 unified，只加 `sys.path` | 不额外装包 |

典型报错：

```text
RuntimeError: Unrecognized CachingAllocator option: expandable_segments
```

——把 ComfyUI 的 torch 塞进视频引擎时出现，CUDA 初始化阶段就退出。

```text
ImportError: numpy.core.multiarray failed to import
```

——把 insightface 装进主环境后，onnxruntime 加载失败。

**结论：隔离，别修依赖。**

## 4. 模型清单

| 环节 | 模型 | 体积 |
|---|---|---|
| 视频主干 | MiniMax H3 (`h3-base`) | 分目录存放 |
| 视频加速 | DMD 蒸馏权重 (`stage-dmd-step-250`) | 适配器形式 |
| 文本编码 | Qwen3-VL | 数 GB |
| 写实生图 | RealVisXL V4.0 | 6.46 GB |
| 场景生图 | SDXL Base 1.0 | 6.46 GB |
| 动漫生图 | Animagine XL 4.0 | 6.46 GB |
| 人脸检测 | insightface buffalo_l | 约 300 MB |

> 商用前逐个核对许可证：SDXL 系多为 CreativeML OpenRAIL++-M；Animagine 用 Fair AI Public License 1.0-SD；**insightface 官方预训练模型仅限非商业研究用途**。

国内下载建议用镜像：

```bash
set HF_ENDPOINT=https://hf-mirror.com
```

```bash
pip install modelscope
modelscope download --model AI-ModelScope/stable-diffusion-xl-base-1.0 --local_dir ./ckpt/sdxl
```

## 5. 为什么默认用 Edge TTS 而不是本地 CosyVoice3

实测对比：

| 指标 | CosyVoice3 (base) | Edge TTS |
|---|---|---|
| 中文咬字 | 零样本克隆后模糊，字音不清 | 工业级清晰 |
| 语速 | 2.7–3.6 字/秒，偏慢 | 4.2–4.8 字/秒，自然 |
| 稳定性 | 自回归可能截断/重复，需多次重试 | 一次成功 |
| 依赖 | 本地 GPU + 3 个兼容 shim | 一次网络请求 |
| 代价 | 无网络 | 需联网（仅生成旁白时） |

如果你的场景必须完全离线，可以继续用 CosyVoice3，但需要：

- 参考音频 3–5 秒以上，且**语言与目标文本一致**（中文参考配中文文本）；
- 对 `model.llm.inference` 限制 `max_token_text_ratio`（建议 8.0），否则会重复朗读；
- 生成后做时长校验，异常时重试。

## 6. 参数经验

| 项 | 建议 |
|---|---|
| 两步式采样 | 低分辨率 8 步构图 → latent 上采样 → 高分辨率 3 步补细节，省约 60% 时间 |
| 帧数 | 单镜控制在 264 帧以内，超过会触发 low_memory_mode，慢约 35% |
| 动作幅度 | 由提示词动词决定，不是参数；写 `film still` 只会微动 |
| 显存 | 10GB 是底线；实际瓶颈常在内存与 PCIe 带宽 |
