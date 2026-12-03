# 报错对照表

## 视频生成

| 报错 / 现象 | 原因 | 处理 |
|---|---|---|
| `Unrecognized CachingAllocator option: expandable_segments` | 把 ComfyUI 的 torch（CUDA 12.6）塞进了视频引擎 | 用引擎自带 `unified` 环境，不要 pip install |
| `ModuleNotFoundError: No module named 'comfy'` | 直接调 CLI 时没有设置 `FREEVIDEO_COMFY_ROOT` | 加 `--comfy-root`，并设同名环境变量 |
| `CUDA out of memory` | 分辨率/帧数超了 10GB | 降分辨率或帧数；单镜 ≤ 264 帧 |
| 单镜耗时突然 +35% | 帧数 > 264，触发 `low_memory_mode` | 拆镜，控制在 11 秒内 |
| 画面几乎不动 | 提示词写了 `film still` / `portrait` | 改成明确动词，见 [optimization.md](optimization.md) 第 3 节 |
| 手部崩坏 | 多人快速交互超出模型能力 | 拆镜、减少交互人数、用暗示结果构图 |
| 生成尾部黑场 | 尾帧填充 | QA 的 `blackdetect` 会拦截；必要时裁掉尾部 0.3s |
| 参考图不生效 | `refs` 路径写错或图太小 | 路径相对项目目录；参考图 ≥ 832×1216 |

## 环境

| 报错 | 原因 | 处理 |
|---|---|---|
| `numpy.core.multiarray failed to import` | insightface / onnxruntime 与主环境 numpy ABI 冲突 | 建独立 facesim 环境 |
| `tiktoken` 二进制加载失败 | cp311 扩展跑在 cp312 解释器下 | 环境隔离，或改用兼容版本 |
| `TorchCodec is required` | torchaudio 版本要求 torchcodec | 用 soundfile 读 wav，或安装 torchcodec |
| HuggingFace 下载超时 | 直连不稳定 | `HF_ENDPOINT=https://hf-mirror.com` |

## 音频 / 合成

| 现象 | 原因 | 处理 |
|---|---|---|
| 旁白被 BGM 盖住 | 整体 loudnorm / 侧链压缩 | 改为旁白单独 loudnorm + BGM 固定衰减 14dB |
| 旁白忽大忽小 | 侧链让 BGM 在停顿处回弹 | 去掉 sidechain |
| 音画差几十毫秒 | 总长未对齐整帧、音频未补齐 | `round(total*fps)/fps` + `apad` + `-t total` |
| 成片末尾黑帧 | 视频比音频短，或 tpad 补帧 | 用 `atrim` 精确截取，检查 `total` |
| 字幕不显示 | 字体缺失或字体名不对 | `--subtitles` 时配置正确的 `font`；Windows 用 `Microsoft YaHei` |
| 字幕超出画面 | 字号/边距不适配竖版 | 调 `config.subtitles.size` 与 `margin_v` |

## TTS（CosyVoice3 离线）

| 现象 | 原因 | 处理 |
|---|---|---|
| 中文完全听不懂 | 参考音频语言/性别与目标不符，或只有 0.6 秒 | 用 3~5 秒、同语言、同性别参考 |
| 一句话重复 20~30 秒 | `max_token_text_ratio` 默认 20 | patch 到 8.0，并做时长区间重试 |
| 只输出 0.04 秒 | 使用 RL 权重做 zero-shot | 换回 base 权重，或改用 Edge TTS |
| `Kernel size can't be greater than input` | `text_frontend=False` 导致 token 太少 | 保持 `text_frontend=True` |
| 语速过慢（2.7 字/秒） | 模型默认节奏 | 用 Edge TTS，或后处理 `atempo` |

## 组合技能

- 分镜合格但成片发灰：调 `assemble.py` 里的 `eq=contrast/brightness/saturation`。
- 竖版边缘抖动：保留「先放大 1.66% 再裁切」的做法。
- 长片节奏拖沓：优先拆镜，而不是拉长单镜。
