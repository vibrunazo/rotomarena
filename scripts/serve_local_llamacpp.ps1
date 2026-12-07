# Starts a llama-server for one local model the way RotomArena served it, from data/local_models.json (written by
# scripts/local_model_manifest.py from the registry and the model catalog). For anyone reproducing our games
# without our private launcher. You provide llama.cpp's llama-server at the runtime's pinned release (the manifest's
# runtime: release and download URL, or the fork's commit) and the model file from its Hugging Face repo.
#
#   powershell -File scripts\serve_local_llamacpp.ps1 -ConfigId gpt_oss_20b -LlamaServer C:\llama.cpp\llama-server.exe
#   (-ModelFile <path to the .gguf>; by default it is looked up in the Hugging Face cache, via `hf download`)
#
# Laya models are not served by llama.cpp (the laya package's own server): the script says so and stops.
param(
    [Parameter(Mandatory = $true)][string]$ConfigId,
    [Parameter(Mandatory = $true)][string]$LlamaServer,
    [string]$ModelFile = "",
    [string]$Manifest = (Join-Path $PSScriptRoot "..\data\local_models.json"),
    [string]$BindHost = "127.0.0.1",
    [int]$GpuLayers = -1  # -1: the manifest's fixed count if it has one, else llama.cpp's --fit
)
$ErrorActionPreference = "Stop"

$data = Get-Content $Manifest -Raw -Encoding utf8 | ConvertFrom-Json
$model = $data.models | Where-Object { $_.config_id -eq $ConfigId }
if (-not $model) { throw "No local model '$ConfigId' in $Manifest" }
if ($model.runtime.name -eq "laya") {
    throw "$ConfigId runs on the laya package's own server (python -m laya.serve, checkpoint '$($model.checkpoint)' of $($model.repo)), not llama.cpp."
}
if (-not $ModelFile) {
    $ModelFile = (& hf download $model.repo $model.file).Trim()  # cached after the first download
}

$arguments = @("-m", $ModelFile, "--host", $BindHost, "--port", "$($model.port)", "--alias", $model.catalog_key)
if ($GpuLayers -ge 0) { $arguments += @("-ngl", "$GpuLayers") }
elseif ($null -ne $model.gpu_layers) { $arguments += @("-ngl", "$($model.gpu_layers)") }
else { $arguments += @("--fit", "on", "--fit-target", "1024") }
$arguments += $model.server_flags

Write-Host "runtime: $($model.runtime.name) $($model.runtime.release) (requests send temperature $($model.temperature_sent))"
Write-Host "$LlamaServer $($arguments -join ' ')"
& $LlamaServer @arguments
