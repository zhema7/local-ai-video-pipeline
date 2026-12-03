# One-click pipeline: assets -> clips -> QA -> narration -> lip-sync -> assemble
# Note: each stage may need a different Python env, see docs/environment.md
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File scripts\run_all.ps1 `
#     -Config config\project.json `
#     -FreeVideo "E:\AI\FreeVideo\app\envs\unified\Scripts\freevideo.exe" `
#     -Cache "E:\AI\FreeVideo\app\prepared\<edge-id>\int8-convrot\cache" `
#     -Base "E:\AI\FreeVideo\app\models\vdn\h3-base" `
#     -Checkpoint "E:\AI\FreeVideo\app\models\vdn\stage-dmd-step-250" `
#     -ComfyRoot "E:\AI\FreeVideo\app\vendor\h3-text-encoder" `
#     -ModelPaths "E:\AI\FreeVideo\app\encoder-paths.yaml" `
#     -AssetsPython "D:\AI\ComfyUI\venv\Scripts\python.exe" `
#     -MuseTalk "E:\AI\MuseTalk" `
#     -MuseTalkPython "E:\AI\MuseTalk\venv\Scripts\python.exe"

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
    [string]$MuseTalk = "",
    [string]$MuseTalkPython = "",
    [switch]$SkipAssets,
    [switch]$SkipClips,
    [switch]$SkipQA,
    [switch]$SkipTTS,
    [switch]$SkipLipSync,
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
    if ($LASTEXITCODE -ne 0) { throw "$name failed" }
}

try {
    if (-not $SkipAssets) {
        $py = if ($AssetsPython) { $AssetsPython } else { $Python }
        Step "[1/6] Assets" {
            $a = @("scripts/gen_assets.py", "--config", $Config, "--checkpoint-dir", $CheckpointDir)
            if ($Force) { $a += "--force" }
            & $py @a
        }
    }

    if (-not $SkipClips) {
        if (-not $FreeVideo -or -not $Cache -or -not $Base -or -not $Checkpoint) {
            throw "Clip generation requires -FreeVideo/-Cache/-Base/-Checkpoint"
        }
        Step "[2/6] Clips" {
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
        Step "[3/6] QA" {
            & $Python "scripts/qa_clips.py" --config $Config
        }
    }

    if (-not $SkipTTS) {
        Step "[4/6] Narration (Edge TTS)" {
            $a = @("scripts/tts.py", "--config", $Config)
            if ($Force) { $a += "--force" }
            & $Python @a
        }
    }

    if (-not $SkipLipSync) {
        if (-not $MuseTalk -or -not $MuseTalkPython) {
            throw "Lip-sync requires -MuseTalk/-MuseTalkPython"
        }
        Step "[5/6] Lip-Sync (MuseTalk v15)" {
            $a = @("scripts/lip_sync.py", "--config", $Config,
                   "--musetalk", $MuseTalk,
                   "--musetalk-python", $MuseTalkPython,
                   "--use-float16")
            if ($Force) { $a += "--force" }
            & $Python @a
        }
    }

    if (-not $SkipAssemble) {
        Step "[6/6] Assemble" {
            & $Python "scripts/assemble.py" --config $Config
        }
    }

    Write-Host ""
    Write-Host "=== Done ===" -ForegroundColor Green
}
finally {
    Pop-Location
}
