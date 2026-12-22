# Sesli komut test kümesi için Windows Türkçe metin-okuma (TTS) sesiyle WAV üretir.
# Kullanım: powershell -File scripts/tts_generate.ps1 -Json tests/data/voice_commands_heldout.json -Out data/tts/heldout
param([string]$Json, [string]$Out)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.SpeechSynthesis.SpeechSynthesizer, Windows.Media.SpeechSynthesis, ContentType = WindowsRuntime]
$null = [Windows.Storage.Streams.DataReader, Windows.Storage.Streams, ContentType = WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$t) { $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op)); $task.Wait(-1) | Out-Null; $task.Result }

$synth = New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer
$voice = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | Where-Object { $_.Language -eq 'tr-TR' } | Select-Object -First 1
if (-not $voice) { throw "Türkçe ses bulunamadı" }
$synth.Voice = $voice
New-Item -ItemType Directory -Force $Out | Out-Null
$data = Get-Content $Json -Raw -Encoding UTF8 | ConvertFrom-Json
$i = 0
foreach ($c in $data.commands) {
    $stream = Await ($synth.SynthesizeTextToStreamAsync($c.text)) ([Windows.Media.SpeechSynthesis.SpeechSynthesisStream])
    $reader = New-Object Windows.Storage.Streams.DataReader($stream.GetInputStreamAt(0))
    $n = [uint32]$stream.Size
    $null = Await ($reader.LoadAsync($n)) ([uint32])
    $bytes = New-Object byte[] $n
    $reader.ReadBytes($bytes)
    [System.IO.File]::WriteAllBytes((Join-Path $Out ("{0:D3}.wav" -f $i)), $bytes)
    $i++
}
Write-Output "$i dosya: $($voice.DisplayName)"
