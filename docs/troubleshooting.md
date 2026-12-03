# 常见问题与排查

## 音频：旁白听不见 / 被 BGM 盖住

这是最容易踩的坑。以下是实测失败的方案和最终方案。

### 失败方案 1：侧链压缩（sidechaincompress）

```text
BGM ──► sidechaincompress(旁白) ──► 与旁白 amix
```

问题：旁白停顿处 BGM 增益回弹，能量反超旁白期，整体听感忽大忽小，旁白反而更不清楚。

### 失败方案 2：整体 loudnorm

```text
(旁白 + BGM) ──► loudnorm I=-15
```

问题：loudnorm 会把 BGM-only 空档段的能量拉起来，与旁白段拉齐，动态被抹平，旁白失去主导地位。

### 失败方案 3：BGM 只做 loudnorm

```text
BGM ──► loudnorm I=-27
```

问题：BGM 的鼓点瞬态峰值仍在 −12 dBFS 左右，loudnorm 压不住瞬态，旁白仍被盖。

### 最终方案

```text
旁白 → highpass 80Hz → loudnorm I=-12 LUFS → adelay 到入点
BGM  → volume=-14dB → 首尾淡入淡出
两者 → amix normalize=0 → apad → alimiter 0.85
```

关键点：

1. 旁白单独 loudnorm 到 −12 LUFS，而不是整体。
2. BGM 用**固定衰减**，不用 loudnorm、不用侧链。
3. `amix normalize=0` 关闭自动归一化，避免旁白被平均掉。
4. 最后只做 peak 限制，不再做响度归一。

实测旁白期比 BGM-only 期高约 10 dB，稳定可闻。

## 字幕不显示 / 乱码

- 缺少中文字体：用 `--font-bold` / `--font-regular` 指定 `.ttf/.ttc` 路径。
- Linux/macOS 上字幕字体名不同：用 `--sub-font "Noto Sans CJK SC"` 或对应系统字体名。
- Windows 自带微软雅黑：`C:\Windows\Fonts\msyh.ttc`。

## `缺少分镜: .../sXX.mp4`

`clip` 字段要和 `--clips-real` / `--clips-anime` 目录下的文件名对应（默认 `s01.mp4` 起）。`clip_kind` 决定走哪个目录。

## 分段时长与旁白对不上

`cuts.json` 的 `target` 是入点，构建时会做两件事：

1. 保证上一句结束到下一句开始至少 0.55 秒间隔；
2. 总时长对齐到整帧。

如果改过文案但没重新生成旁白，`cuts.json` 的 `duration` 会和文本不匹配。重新运行 `gen_narration.py --force` 即可。

## Edge TTS 报网络错误

`edge-tts` 需要访问微软服务。失败时：

```bash
pip install --upgrade edge-tts
```

若持续失败，检查代理设置；或改用本地 TTS（见 [deploy.md](deploy.md) 第 5 节）。

## 输出视频比音频长/短几帧

构建脚本会把总时长对齐到 `round(total * fps) / fps`，并给音频 `apad` 补到 `total + 0.12`，最后用 `-t total` 截断。若仍出现偏差，检查 `--fps` 与素材帧率是否一致。

## 视频编码很慢

`build_video.py` 最终一步用 `preset slow`、`crf 19`。调试阶段可以临时改成 `medium` / `crf 21` 加快出片。

## CosyVoice3 相关（仅在改用本地 TTS 时）

| 现象 | 原因 | 处理 |
|---|---|---|
| 中文听不懂 | 参考音频是英文/女声，或时长太短 | 用 3–5 秒以上、与目标语言一致的中文男声参考 |
| 一句话重复朗读 20 秒 | `max_token_text_ratio` 默认 20，自回归失控 | patch 到 8.0，并做时长上下界重试 |
| 只输出 0.04 秒 | 换 RL 权重后 zero-shot 不稳定 | 用 base 权重，或改用 Edge TTS |
| `Kernel size can't be greater than input` | `text_frontend=False` 导致 token 太少 | 保持 `text_frontend=True` |
| `TorchCodec is required` | torchaudio 版本变化 | 用 soundfile 读 wav 并 monkey-patch `load_wav` |
| `tiktoken` 二进制不匹配 | CP311 扩展在 CP312 解释器下运行 | 单独 venv，不要合并环境 |
