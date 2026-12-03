# 工作流：从参考图到成片

五个阶段，每个阶段可单独重跑。所有路径都相对**项目目录** `output/<project>/`。

## 0. 项目目录

```text
output/<project>/
├── assets/        ① 定妆图、场景母版
├── media/         ② 每个分镜的 ref2va 输入清单（脚本生成）
├── prompt/        ② 每个分镜的提示词（脚本生成）
├── clips/         ② 分镜视频
├── audio/narr/    ④ 旁白 wav + cuts.json
├── subtitles/     ⑤ 字幕
└── final/         ⑤ 成片
```

配置示例见 [config/project.example.json](../config/project.example.json)。

---

## 1. 定妆 / 场景

**目的**：先锁死角色外观和场景母版，所有分镜都引用它们，这是角色一致性的唯一来源。

```bash
python scripts/gen_assets.py --config config/project.json \
    --checkpoint-dir D:/models/checkpoints
```

配置字段：

| 字段 | 说明 |
|---|---|
| `name` | 输出文件名，如 `hero.png` |
| `checkpoint` | 权重文件名，如 `RealVisXL_V4.0.safetensors` |
| `prompt` / `negative` | 正负提示词 |
| `width` / `height` | 建议人像 832×1216，场景 1216×832 |
| `steps` / `cfg` | 默认 30 / 7.0 |
| `seed` | 固定 seed，保证可复现 |

**角色一致性技巧**：把主角外观写成一段固定前缀（发型、眼型、服装、年龄），在每个分镜 prompt 里原样复用；不要每镜重新描述。

**风格前缀**同样固定：

```text
cinematic film still, vertical 9:16, dramatic side lighting,
shallow depth of field, teal and orange grade, 35mm anamorphic, film grain
```

---

## 2. 分镜视频

```bash
python scripts/gen_clips.py --config config/project.json \
    --freevideo "C:/FreeVideo/app/envs/unified/Scripts/freevideo.exe" \
    --cache "C:/FreeVideo/app/prepared/<edge-id>/int8-convrot/cache" \
    --base "C:/FreeVideo/app/models/vdn/h3-base" \
    --checkpoint "C:/FreeVideo/app/models/vdn/stage-dmd-step-250" \
    --comfy-root "C:/FreeVideo/app/vendor/h3-text-encoder" \
    --model-paths "C:/FreeVideo/app/encoder-paths.yaml"
```

分镜字段：

| 字段 | 说明 |
|---|---|
| `id` | `s01`…，对应输出 `clips/s01.mp4` |
| `seconds` | 目标时长，帧数 = `seconds × fps` |
| `seed` | 固定 seed，便于复现和重试 |
| `refs` | 参考图，相对项目目录 |
| `prompt` | 画面描述，包含动作动词和镜头运动 |

脚本做的事：

1. 写 `media/<id>.json`（参考图清单）和 `prompt/<id>.txt`；
2. 调用 `freevideo generate --task ref2va`；
3. 已有且时长 ≥ 4 秒的分镜默认跳过（`--force` 重跑）；
4. 输出 `clips/<id>.mp4`，并打印实际耗时与「秒素材耗时」。

引擎参数：

| 参数 | 值 | 说明 |
|---|---|---|
| `--task` | `ref2va` | 参考图 + 文本生成视频 |
| `--base` | `h3-base` | 视频主干 |
| `--checkpoint` | `stage-dmd-step-250` | DMD 蒸馏，少步出片 |
| `--width/--height` | 768×1344 | 竖版；横版改 1344×768 |
| `--frames` | `seconds×24` | **尽量 ≤ 264**，见优化 2 |

---

## 3. 质检

```bash
python scripts/qa_clips.py --config config/project.json
```

检查项与阈值：

| 检查 | 方法 | 判定 |
|---|---|---|
| 时长 | ffprobe | 实际 < 脚本 −0.05s 即失败 |
| 黑帧 | `blackdetect=d=0.3:pix_th=0.10` | 累计 > 0.5s 失败 |
| 冻结 | `freezedetect=n=-60dB:d=0.5` | 超过时长 50% 失败 |
| 分辨率/帧率 | ffprobe | 打印核对 |

不合格的处理顺序：

1. 先看是不是提示词写成了静态描述（见优化 3）；
2. 换 seed 重跑该镜（脚本支持 `--only s03 --force`）；
3. 仍失败就拆成两镜，缩短单镜时长。

---

## 4. 旁白

```bash
python scripts/tts.py --config config/project.json
```

产出 `audio/narr/n01.wav …` 和 `cuts.json`：

```json
{ "label": "n01", "file": "...", "target": 0.6, "delay_ms": 600, "duration": 7.3 }
```

- `target` 是入点秒数，`duration` 是实测时长；
- 视频链路只读分镜秒数，音频链路只读 `cuts.json`，互不影响；
- 换音色：`--voice zh-CN-YunjianNeural --rate "+8%"`。

完全离线可换 CosyVoice3，注意点见 [optimization.md](optimization.md) 第 5 节。

---

## 5. 合成

```bash
# 基础
python scripts/assemble.py --config config/project.json

# 带字幕
python scripts/assemble.py --config config/project.json \
    --subtitles output/demo/final/demo.srt
```

处理顺序：

1. 每个分镜按 `min(脚本时长, 实际时长)` 截取，`fps` 统一；
2. concat 后统一画幅：先放大 1.66% 再裁切，去掉边缘抖动；
3. 调色：`unsharp` + `eq` 微调对比/亮度/饱和 + 轻噪点；
4. 音频：旁白逐句 `highpass → loudnorm −12 → adelay`，BGM 固定衰减 14 dB；
5. 可选字幕烧录；
6. 输出 `final/<project>.mp4`。

音画对齐的两个关键：

- 视频总长 = 各镜实际截取时长之和；
- 音频用 `apad=whole_dur=total` 补齐，最后 `-t total` 截断，避免差几帧。

---

## 完整命令

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_all.ps1 `
  -Config config\project.json `
  -FreeVideo "C:\FreeVideo\app\envs\unified\Scripts\freevideo.exe" `
  -Cache "C:\FreeVideo\app\prepared\<edge-id>\int8-convrot\cache" `
  -Base "C:\FreeVideo\app\models\vdn\h3-base" `
  -Checkpoint "C:\FreeVideo\app\models\vdn\stage-dmd-step-250" `
  -ComfyRoot "C:\FreeVideo\app\vendor\h3-text-encoder" `
  -ModelPaths "C:\FreeVideo\app\encoder-paths.yaml"
```
