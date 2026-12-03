# 环境隔离：四套 Python，不要合并

## 为什么必须隔离

| 环境 | 用途 | Python | torch | CUDA |
|---|---|---|---|---|
| **unified** | 视频引擎（FreeVideo / VDN） | 3.12 | 2.13 | **13** |
| **ComfyUI venv** | SDXL 定妆 / 场景 | 3.11 | 2.9 | **12.6** |
| **facesim** | insightface 人脸质检 | 独立 | 无 | CPU |
| **通用** | TTS / 合成 | 3.10+ | 无 | 无 |

冲突来自三处：

1. **CUDA 主版本不同**：视频引擎按 CUDA 13 编译，ComfyUI 按 12.6 编译，混用会在 CUDA 初始化阶段直接退出。
2. **numpy ABI 不同**：insightface / onnxruntime 编译时绑定的 numpy 版本与主环境不一致，导入即崩。
3. **扩展二进制与解释器版本不匹配**：例如 cp311 的 `tiktoken` 在 cp312 解释器下加载失败。

## 各环境准备

### unified（由发行包提供）

```powershell
# 安装 FreeVideo 发行包后自检
& "C:\FreeVideo\app\envs\unified\Scripts\freevideo.exe" doctor
```

预期看到 GPU / 显存 / 模型 / 后端逐项 PASS。**不要往这个环境 pip install 任何东西。**

首次需要构建量化缓存（只做一次，耗时较长）：

```powershell
& "C:\FreeVideo\app\envs\unified\Scripts\freevideo.exe" prepare
```

### ComfyUI venv（生图）

```powershell
# ComfyUI 自带 venv
& "C:\ComfyUI\venv\Scripts\pip.exe" install diffusers accelerate safetensors
```

如果只用单文件权重 + diffusers，可以不起 ComfyUI 服务：

```powershell
$env:HF_ENDPOINT = "https://hf-mirror.com"
& "C:\ComfyUI\venv\Scripts\python.exe" scripts\gen_assets.py --config config\project.json
```

### facesim（人脸质检，可选）

```powershell
python -m venv envs\facesim
& envs\facesim\Scripts\pip.exe install insightface onnxruntime opencv-python numpy
```

### 通用（TTS / 合成）

```powershell
python -m venv .venv
.venv\Scripts\pip.exe install -r requirements.txt
```

只需要 `ffmpeg` 在 PATH 里。

## 验证清单

```powershell
# 视频引擎
& "C:\FreeVideo\app\envs\unified\Scripts\freevideo.exe" doctor

# 生图环境
& "C:\ComfyUI\venv\Scripts\python.exe" -c "import torch, diffusers; print(torch.__version__, torch.version.cuda)"

# 通用环境
python -c "import edge_tts; print('tts ok')"
ffmpeg -version
```

## 常见误操作

| 误操作 | 后果 | 处理 |
|---|---|---|
| 往 unified 装 ComfyUI 的 torch | `Unrecognized CachingAllocator option` | 重装发行包，或恢复自带环境 |
| 往主环境装 insightface | `numpy.core.multiarray failed to import` | 移到独立 facesim 环境 |
| 用 ComfyUI 的 python 跑 freevideo | CUDA 版本不匹配 | 用 `app\envs\unified\Scripts\python.exe` |
| 把 TTS 依赖装进 unified | 依赖树被污染 | 用独立通用环境 |
