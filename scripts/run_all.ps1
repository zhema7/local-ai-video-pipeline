# 一键串联：定妆 → 分镜 → 质检 → 旁白 → 合成
# 注意：不同阶段需要不同 Python 环境，见 docs/environment.md
#
# 用法:
#   powershell -ExecutionPolicy Bypass -File scripts\run_all.ps1 `
#     -Config config\project.json `
#     -FreeVideo "C:\FreeVideo\app\envs\unified\Scripts\freevideo.exe" `
#     -Cache "C:\FreeVideo\app\prepared\<edge-id>\int8-convrot\cache" `
#     -Base "C:\FreeVideo\app\models\vdn\h3-base" `
#     -Checkpoint "C:\FreeVideo\app\models\vdn\stage-dmd-step-250" `
#     -ComfyRoot "C:\FreeVideo\app\vendor\h3-text-encoder" `
#     -ModelPaths "C:\FreeVideo\app\encoder-paths.yaml" `
#     -AssetsPython "C:\ComfyUI\venv\Scripts\python.exe"

param(
    [string]$Config = "config/project.json",
    [string]$FreeVideo = "",
    [string]$Cache = "",
    [string]$Base = "",
    [string]$Checkpoint = "",
    [string]$ComfyRoot = "",
    [string]$ModelPaths = "",
    [string]$CheckpointDir = "models/checkpoints",
    [string]$AssetsPython = "",
    [string]$Python = "python",
    [switch]$SkipAssets,
    [switch]$SkipClips,
    [switch]$SkipQA,
    [switch]$SkipTTS,
    [switch]$SkipAssemble,
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Push-Location $Root

function Step($name, $block) {
    Write-Host ""
    Write-Host "=== $name ===" -ForegroundColor Cyan
    & $block
    if ($LASTEXITCODE -ne 0) { throw "$name 失败" }
}

try {
    if (-not $SkipAssets) {
        $py = if ($AssetsPython) { $AssetsPython } else { $Python }
        Step "[1/5] 定妆 / 场景" {
            $a = @("scripts/gen_assets.py", "--config", $Config, "--checkpoint-dir", $CheckpointDir)
            if ($Force) { $a += "--force" }
            & $py @a
        }
    }

    if (-not $SkipClips) {
        if (-not $FreeVideo -or -not $Cache -or -not $Base -or -not $Checkpoint) {
            throw "生成分镜需要 -FreeVideo/-Cache/-Base/-Checkpoint"
        }
        Step "[2/5] 分镜视频" {
            $a = @("scripts/gen_clips.py", "--config", $Config,
                   "--freevideo", $FreeVideo, "--cache", $Cache,
                   "--base", $Base, "--checkpoint", $Checkpoint)
            if ($ComfyRoot) { $a += @("--comfy-root", $ComfyRoot) }
            if ($ModelPaths) { $a += @("--model-paths", $ModelPaths) }
            if ($Force) { $a += "--force" }
            & $Python @a
        }
    }

    if (-not $SkipQA) {
        Step "[3/5] 质检" {
            & $Python "scripts/qa_clips.py" --config $Config
        }
    }

    if (-not $SkipTTS) {
        Step "[4/5] 旁白" {
            $a = @("scripts/tts.py", "--config", $Config)
            if ($Force) { $a += "--force" }
            & $Python @a
        }
    }

    if (-not $SkipAssemble) {
        Step "[5/5] 合成" {
            & $Python "scripts/assemble.py" --config $Config
        }
    }

    Write-Host ""
    Write-Host "=== 完成 ===" -ForegroundColor Green
}
finally {
    Pop-Location
}
