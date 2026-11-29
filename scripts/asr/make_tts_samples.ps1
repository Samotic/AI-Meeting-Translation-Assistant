# T04: create synthetic speech samples of the 3 dialogues with the built-in
# Windows voice (System.Speech). Used for a quick end-to-end check of the ASR
# providers before real recordings exist. Results are labelled "tts" in the
# evaluation and are NOT a substitute for human recordings.
#
# Run from the repo root with Windows PowerShell (5.1):
#   powershell -ExecutionPolicy Bypass -File scripts\asr\make_tts_samples.ps1
#
# Output: private\recordings\tts_dialogue_1.wav ... (git-ignored)
# Owner: T04.

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Speech

$repo = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$outDir = Join-Path $repo "private\recordings"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)

Get-ChildItem (Join-Path $PSScriptRoot "dialogues\dialogue_*.txt") | ForEach-Object {
    $lines = Get-Content -Path $_.FullName -Encoding UTF8 |
        Where-Object { $_.Trim() -ne "" -and -not $_.TrimStart().StartsWith("#") } |
        ForEach-Object { $_ -creplace '^\s*[A-Z][A-Za-z]*:\s*', '' }
    $text = $lines -join "`r`n"
    $wav = Join-Path $outDir ("tts_" + $_.BaseName + ".wav")

    $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
    try {
        $synth.Rate = 0
        $synth.SetOutputToWaveFile($wav, $format)
        $synth.Speak($text)
    } finally {
        $synth.Dispose()
    }
    Write-Output ("Created " + $wav)
}
