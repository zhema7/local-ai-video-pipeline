# 一键构建解说视频
# 用法:
#   powershell -ExecutionPolicy Bypass -File scripts\deploy.ps1 `
#       -ClipsReal assets\clips\real -ClipsAnime assets\clips\anime -Bgm assets\bgm.wav

param(
    [string]$Project   = "output",
    [string]$Content   = "content/explainer.json",
    [string]$ClipsReal = "assets/clips/real",
    [string]$ClipsAnime = "assets/clips/anime",
    [string]$Bgm       = "",
    [string]$Python    = "python",
    [string]$Ffmpeg    = "",
    [switch]$SkipNarration,
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Push-Location $Root

try {
    Write-Host ""
    Write-Host "=== [1/2] 生成旁白 ===" -ForegroundColor Cyan
    if ($SkipNarration) {
        Write-Host "  已跳过（使用现有 cuts.json）" -ForegroundColor Yellow
        if (-not (Test-Path "$Project\audio\narr\cuts.json")) {
            throw "缺少 $Project\audio\narr\cuts.json，不能跳过旁白生成"
        }
    } else {
        $narArgs = @("scripts/gen_narration.py", "--project", $Project, "--content", $Content)
        if ($Force) { $narArgs += "--force" }
        if ($Ffmpeg) { $narArgs += @("--ffmpeg", $Ffmpeg) }
        & $Python @narArgs
        if ($LASTEXITCODE -ne 0) { throw "旁白生成失败" }
    }

    Write-Host ""
    Write-Host "=== [2/2] 合成视频 ===" -ForegroundColor Cyan
    $buildArgs = @(
        "scripts/build_video.py",
        "--project", $Project,
        "--content", $Content,
        "--clips-real", $ClipsReal,
        "--clips-anime", $ClipsAnime
    )
    if ($Bgm) { $buildArgs += @("--bgm", $Bgm) }
    if ($Ffmpeg) { $buildArgs += @("--ffmpeg", $Ffmpeg) }
    if ($Force) { $buildArgs += "--force" }

    & $Python @buildArgs
    if ($LASTEXITCODE -ne 0) { throw "视频合成失败" }

    $final = Join-Path $Project "final/explainer_16x9_final.mp4"
    if (Test-Path $final) {
        $mb = [math]::Round((Get-Item $final).Length / 1MB, 1)
        Write-Host ""
        Write-Host "=== 完成 ===" -ForegroundColor Green
        Write-Host "  成片: $final" -ForegroundColor Green
        Write-Host "  大小: $mb MB" -ForegroundColor Green
    }
}
finally {
    Pop-Location
}
