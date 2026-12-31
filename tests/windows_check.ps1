# Starts LIBERATOR+.exe in the given folder and runs one short song through it: extract, jump, tune, split, clip, export.
param([string]$folder)
$ErrorActionPreference = "Stop"
$root = Resolve-Path $folder
$u = "http://127.0.0.1:7861"
Start-Process "$root\LIBERATOR+.exe" -WorkingDirectory $root
$up = $false
foreach ($i in 1..60) { try { $m = Invoke-RestMethod "$u/api/modes" -TimeoutSec 3; $up = $true; break } catch { Start-Sleep 2 } }
if (-not $up) { throw "the app did not start" }
"device: $($m.device.name), window: $((Get-Process pythonw | ? MainWindowTitle | select -First 1).MainWindowTitle)"
$song = Join-Path $env:TEMP "a song feat. x.mp3"
Copy-Item "$root\docs\samples\thick.mp3" $song
$id = (Invoke-RestMethod "$u/api/jobs" -Method Post -Form @{ file = Get-Item $song; mode = "QUICK"; options = "" }).id
$t = Get-Date
do { Start-Sleep 3; $j = Invoke-RestMethod "$u/api/jobs/$id" } while ($j.status -in "queued", "running" -and ((Get-Date) - $t).TotalMinutes -lt 12)
if ($j.status -ne "done") { throw "extraction: $($j.status) $($j.message)" }
"extracted in $([int]((Get-Date) - $t).TotalSeconds) s"
$r = Invoke-WebRequest "$u/api/jobs/$id/audio/final_vocal" -Headers @{ Range = "bytes=100000-100099" }
if ($r.StatusCode -ne 206) { throw "no byte ranges" }
$tune = Invoke-RestMethod "$u/api/jobs/$id/tune" -Method Post -Form @{ strength = 50; key = "auto"; curve = "[[0,0],[2,100],[6,30]]" }
"tuned: $($tune | ConvertTo-Json -Compress)"
foreach ($k in "lead", "reverb") { Invoke-RestMethod "$u/api/jobs/$id/split" -Method Post -Form @{ kind = $k } | Out-Null }
$t = Get-Date
do { Start-Sleep 3; $l = (Invoke-RestMethod "$u/api/jobs/$id").layers } while (($l.lead.status, $l.reverb.status | ? { $_ -in "queued", "running" }) -and ((Get-Date) - $t).TotalMinutes -lt 12)
foreach ($k in "lead", "reverb") { if ($l.$k.status -ne "done") { throw "split ${k}: $($l.$k.status) $($l.$k.message)" }; "split ${k}: $($l.$k.info | ConvertTo-Json -Compress)" }
$clip = Invoke-RestMethod "$u/api/jobs/$id/clip" -Method Post -Form @{ version = "tuned_vocal"; start = 1; end = 3 }
$e = Invoke-RestMethod "$u/api/jobs/$id/export" -Method Post -Form @{ fmt = "wav24"; versions = "final_vocal,tuned_vocal,raw_vocal,instrumental,lead_vocal,backing_vocals,dry_vocal,reverb_only" }
$files = Get-ChildItem $e.folder -Recurse -File
$files | % { "$($_.Name)  $($_.Length)" }
if ($files.Count -lt 10) { throw "files are missing" }
Remove-Item $e.folder -Recurse
Get-CimInstance Win32_Process -Filter "Name like 'python%'" | ? { $_.CommandLine -like "*liberator.desktop*" } | % { Stop-Process $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep 3
"ok: $root"
