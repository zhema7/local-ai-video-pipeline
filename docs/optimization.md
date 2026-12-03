# 优化方案

目标：在 **RTX 3080 10GB** 上把 90 秒成片从「不可用」压到「约 85 分钟」。下面每条都是实测结论，包含失败方案。

---

## 1. 两段式采样：省约 60% 时间

**做法**：把采样拆成两段。

| 阶段 | 分辨率 | 步数 | 作用 |
|---|---|---|---|
| 第一段 | 384×672 | 8 | 建立构图、姿态、运动轨迹 |
| latent 上采样 | → 768×1344 | — | 在潜空间放大，不重新生成 |
| 第二段 | 768×1344 | 3 | 只补高频细节 |

合计 11 步，而不是在目标分辨率上跑 20~30 步。

**收益**：同画质下约省 60% 时间。90 秒成片从 3 小时级降到 85 分钟级。

**注意**：

- 第一段步数低于 8 时运动容易不完整；高于 12 收益递减。
- 第二段 3 步适合人物特写；大场景可加到 5 步。
- 上采样是 latent 级，不是像素级超分，不会引入二次生成的不一致。

---

## 2. 264 帧是分水岭：超过慢 35%

**现象**：单镜超过 264 帧，引擎自动进入 `low_memory_mode`。

| 指标 | ≤ 264 帧 | > 264 帧 |
|---|---|---|
| host pin 内存 | 约 20 GB | 约 13 GB |
| 速度 | 基准 | **约 −35%** |
| 显存 | 10 GB | 10 GB（靠换出） |

**原因**：帧数越多，KV/中间张量越大，引擎改用更保守的显存驻留策略，用带宽换显存。

**策略**：

- 264 帧 ≈ **11 秒 @ 24fps**，正好是单镜上限。
- 需要更长的镜头，拆成两个分镜再拼接，不要硬拉帧数。
- 用 `--frames` 做内存测试时，注意这会改变时长与节奏。

---

## 3. 动作幅度由提示词决定：+36%

引擎**没有**运动强度参数（没有 motion scale / flow strength 之类）。动作完全由文本语义决定。

**反例**：提示词写 `film still`、`a moment frozen in time`、`portrait` —— 模型理解成静态摄影，输出只有呼吸式微动，几乎不动。

**正例**：写明确动词。

```text
爆发 → bursts out / erupts
倒飞 → is sent flying backward
砸下 → slams down
跪下 → drops to his knees
推镜 → camera slowly pushes in / dolly forward
```

实测同一 seed 下，明确动词比静态描述的动作幅度大约 **+36%**。

**副作用**：多人快速交互（打斗、抢夺）更容易出现肢体崩坏。复杂动作建议拆镜，或用「单人 + 暗示结果」的构图。

---

## 4. 四套 Python 环境隔离：消除崩溃

这是「装完跑不起来」的头号原因。**不要合并环境，不要修依赖。**

| 环境 | 用途 | 关键版本 | 冲突点 |
|---|---|---|---|
| unified | 视频引擎 | Python 3.12 + torch 2.13 + CUDA 13 | 引擎按 CUDA 13 编译 |
| ComfyUI venv | SDXL 生图 | torch 2.9 + CUDA 12.6 | 与 CUDA 13 不兼容 |
| facesim | 人脸质检 | 独立 numpy / onnxruntime | numpy ABI 冲突 |
| 通用环境 | TTS / 合成 | Python 3.10+，仅 ffmpeg | 不需要 torch |

典型报错：

```text
RuntimeError: Unrecognized CachingAllocator option: expandable_segments
```
—— 把 ComfyUI 的 torch 塞进视频引擎，CUDA 初始化即崩。

```text
ImportError: numpy.core.multiarray failed to import
```
—— insightface / onnxruntime 与主环境 numpy ABI 不匹配。

细节见 [environment.md](environment.md)。

---

## 5. TTS 选型与稳定性

| 指标 | CosyVoice3（本地） | Edge TTS（云端） |
|---|---|---|
| 中文咬字 | 零样本克隆后易糊 | 稳定清晰 |
| 语速 | 2.7–3.6 字/秒 | 4.2–4.8 字/秒 |
| 稳定性 | 可能截断/重复，需重试 | 一次成功 |
| 依赖 | GPU + 多个兼容 shim | 一次网络请求 |
| 离线 | 是 | 否 |

本项目默认 Edge TTS。必须完全离线时的四条经验：

1. **参考音频 3–5 秒以上，且语言与文本一致**。用 0.6 秒英文/女声参考去克隆中文男声，结果就是「每个字都听不懂」。
2. **限制自回归长度**：

   ```python
   _infer = cv3.model.llm.inference
   def capped(*a, **kw):
       kw.setdefault("max_token_text_ratio", 8.0)
       kw.setdefault("min_token_text_ratio", 1.5)
       return _infer(*a, **kw)
   cv3.model.llm.inference = capped
   ```

   默认 20 会让一句话重复朗读 20~30 秒。
3. **时长校验 + 重试**：正常语速 3.5~5 字/秒，超出区间就重试，取最接近区间中心的一次。
4. **保持 `text_frontend=True`**：关掉会让 token 太少，直接报 `Kernel size can't be greater than input`。

另外，RL 权重（`llm.rl.pt`）在该模型上 zero-shot 会输出 0.04 秒空音频，不要用于克隆。

---

## 6. 混音：三种失败方案与最终方案

### 失败 1：侧链压缩

```text
BGM ──sidechaincompress(旁白)──┐
旁白 ─────────────────────────┴─ amix
```

旁白停顿处 BGM 增益回弹，能量反超旁白段，听感忽大忽小。

### 失败 2：整体 loudnorm

```text
(旁白 + BGM) ── loudnorm I=-15
```

把 BGM-only 空档段的能量拉起来与旁白段对齐，动态被抹平，旁白失去主导。

### 失败 3：BGM 只做 loudnorm

BGM 的鼓点瞬态峰值仍有 −12 dBFS，响度归一压不住瞬态，旁白仍被盖。

### 最终方案

```text
旁白 → highpass 80Hz → loudnorm I=-12 LUFS → adelay 到入点
BGM  → volume=-14dB → 首尾淡入淡出
两者 → amix normalize=0 → apad → alimiter 0.85
```

关键：旁白**单独**做响度归一；BGM 用**固定衰减**；`amix normalize=0`；最后只做峰值限制。

实测旁白段比 BGM-only 段高约 **10 dB**，稳定可闻。

---

## 7. 音画时长对齐

两个动作：

1. 视频总长先对齐整帧：`total = round(total * fps) / fps`；
2. 音频 `apad=whole_dur=total+0.12`，编码时 `-t total` 截断。

不做这两步的典型症状：成片末尾多出黑帧，或声音比画面早结束几十毫秒。

---

## 8. 质检门禁：把返工挡在合成前

```bash
python scripts/qa_clips.py --config config/project.json
```

| 检查 | 阈值 | 为什么 |
|---|---|---|
| 时长 | 实际 ≥ 脚本 −0.05s | 短镜会让字幕和旁白错位 |
| 黑帧 | 累计 ≤ 0.5s | 生成尾部常见黑场 |
| 冻结 | ≤ 时长 50% | 静态提示词的直接后果 |

QA 不通过直接 `exit 1`，避免坏镜头进入 20 分钟的合成。

---

## 9. 断点续跑

各阶段都做了「已存在则跳过」：

- 定妆图 > 50 KB 跳过；
- 分镜已存在且 ≥ 4 秒跳过；
- 旁白 wav 已存在跳过。

**注意**：改了 prompt / seed 后必须加 `--force`，否则会复用旧产物。

---

## 效果汇总

| # | 优化 | 效果 |
|---|---|---|
| 1 | 两段式采样 | 时间 −60% |
| 2 | 单镜 ≤ 264 帧 | 避免 −35% |
| 3 | 动作写动词 | 幅度 +36% |
| 4 | 四环境隔离 | 崩溃归零 |
| 5 | TTS 选型 + 重试 | 旁白可懂、一次通过 |
| 6 | 固定衰减混音 | 旁白比 BGM 高 10 dB |
| 7 | 帧对齐 + apad | 音画等长 |
| 8 | 质检门禁 | 返工提前拦截 |
| 9 | 断点续跑 | 重跑成本可控 |
