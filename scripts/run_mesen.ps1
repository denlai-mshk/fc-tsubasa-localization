param(
    [string]$Rom = 'Captain Tsubasa (Japan).nes',
    [string]$Output = 'build\mesen-original',
    [string]$Actions = 'Wait:2400,Start:180,A:180,Start:180,A:180',
    [switch]$EngineTrace,
    [switch]$DumpChrRam,
    [switch]$AllJapanSquad,
    [switch]$TracePpuWrites,
    [switch]$TraceText,
    [switch]$TraceMatch,
    [ValidateRange(1, 600)][int]$EmulatorTimeoutSeconds = 90,
    [switch]$WaitForGameBoot,
    [switch]$EnglandBriefing,
    [ValidateRange(-1, 43)][int]$BriefingMessage = -1,
    [ValidateRange(-1, 79)][int]$BriefingOpponentNameId = -1,
    [string]$LuaScript
)

$ErrorActionPreference = 'Stop'
if ($EnglandBriefing) {
    if ($BriefingMessage -ne -1 -or $BriefingOpponentNameId -ne -1) {
        throw 'EnglandBriefing cannot be combined with a custom briefing fixture'
    }
    $BriefingMessage = 0x26
    $BriefingOpponentNameId = 0x47
}
if (($BriefingMessage -ge 0) -ne ($BriefingOpponentNameId -ge 0)) {
    throw 'A briefing fixture requires both BriefingMessage and BriefingOpponentNameId'
}
if ($BriefingOpponentNameId -ge 0 -and $BriefingOpponentNameId -lt 0x3A) {
    throw 'BriefingOpponentNameId must refer to a school or national team (58-79)'
}
$root = Split-Path -Parent $PSScriptRoot
$exe = (Resolve-Path -LiteralPath (Join-Path $root 'build\tools\mesen\Mesen.exe')).Path
$lua = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot 'mesen_trace.lua')).Path
if ($LuaScript) {
    $lua = (Resolve-Path -LiteralPath $LuaScript).Path
}
$romPath = (Resolve-Path -LiteralPath $Rom).Path
$folder = New-Item -ItemType Directory -Force -Path $Output
$runner = New-Item -ItemType Directory -Force -Path (Join-Path $folder.FullName 'runner')
foreach ($name in @('Mesen.exe', 'MesenCore.dll')) {
    $link = Join-Path $runner.FullName $name
    if (-not (Test-Path -LiteralPath $link)) {
        New-Item -ItemType HardLink -Path $link -Target (Join-Path (Split-Path $exe) $name) | Out-Null
    }
}
$encoding = New-Object System.Text.UTF8Encoding($false)
$settings = '{"Debug":{"ScriptWindow":{"AllowIoOsAccess":true,"ScriptTimeout":15}}}'
[System.IO.File]::WriteAllText((Join-Path $runner.FullName 'settings.json'), $settings, $encoding)
$exe = Join-Path $runner.FullName 'Mesen.exe'
$env:CT1_TRACE_DIR = $folder.FullName
$env:CT1_TRACE_ACTIONS = $Actions
$env:CT1_TRACE_ENGINE = '0'
if ($EngineTrace) { $env:CT1_TRACE_ENGINE = '1' }
$env:CT1_DUMP_CHR_RAM = '0'
if ($DumpChrRam) { $env:CT1_DUMP_CHR_RAM = '1' }
$env:CT1_ALL_JAPAN_SQUAD = '0'
if ($AllJapanSquad) { $env:CT1_ALL_JAPAN_SQUAD = '1' }
$env:CT1_TRACE_PPU_WRITES = '0'
if ($TracePpuWrites) { $env:CT1_TRACE_PPU_WRITES = '1' }
$env:CT1_TRACE_TEXT = '0'
if ($TraceText) { $env:CT1_TRACE_TEXT = '1' }
$env:CT1_TRACE_MATCH = '0'
if ($TraceMatch) { $env:CT1_TRACE_MATCH = '1' }
$env:CT1_WAIT_FOR_GAME_BOOT = '0'
if ($WaitForGameBoot) { $env:CT1_WAIT_FOR_GAME_BOOT = '1' }
$env:CT1_BRIEFING_MESSAGE = [string]$BriefingMessage
$env:CT1_BRIEFING_OPPONENT = [string]$BriefingOpponentNameId
$arguments = '--testrunner --timeout=' + $EmulatorTimeoutSeconds + ' --nes.autoConfigureInput=false --nes.port1.type=NesController "' + $lua + '" "' + $romPath + '"'
$manifest = [ordered]@{
    rom_sha1 = (Get-FileHash -Algorithm SHA1 -LiteralPath $romPath).Hash.ToLowerInvariant()
    rom_sha256 = (Get-FileHash -Algorithm SHA256 -LiteralPath $romPath).Hash.ToLowerInvariant()
    emulator_sha256 = (Get-FileHash -Algorithm SHA256 -LiteralPath $exe).Hash.ToLowerInvariant()
    script_sha256 = (Get-FileHash -Algorithm SHA256 -LiteralPath $lua).Hash.ToLowerInvariant()
    actions = $Actions
    boot_frames = 250
    press_frames = 8
    engine_trace = [bool]$EngineTrace
    dump_chr_ram = [bool]$DumpChrRam
    all_japan_squad_fixture = [bool]$AllJapanSquad
    script_timeout_seconds = 15
    trace_ppu_writes = [bool]$TracePpuWrites
    trace_text = [bool]$TraceText
    trace_match = [bool]$TraceMatch
    emulator_timeout_seconds = $EmulatorTimeoutSeconds
    wait_for_game_boot = [bool]$WaitForGameBoot
    england_briefing_fixture = [bool]$EnglandBriefing
    briefing_message_fixture = $BriefingMessage
    briefing_opponent_name_id = $BriefingOpponentNameId
    completed = $false
}
$manifestPath = Join-Path $folder.FullName 'trace_manifest.json'
[System.IO.File]::WriteAllText($manifestPath, ($manifest | ConvertTo-Json), $encoding)
$completionPath = Join-Path $folder.FullName 'completed.txt'
if (Test-Path -LiteralPath $completionPath) {
    Remove-Item -LiteralPath $completionPath
}
$stdout = Join-Path $folder.FullName 'emulator.stdout.log'
$stderr = Join-Path $folder.FullName 'emulator.stderr.log'
$process = Start-Process -FilePath $exe -ArgumentList $arguments -PassThru -RedirectStandardOutput $stdout -RedirectStandardError $stderr
$null = $process.Handle
if (-not $process.WaitForExit(($EmulatorTimeoutSeconds + 30) * 1000)) {
    Stop-Process -Id $process.Id -Force
    throw "Task-local headless Mesen exceeded its $($EmulatorTimeoutSeconds + 30) second limit"
}
$process.WaitForExit()
if ($process.ExitCode -ne 0) {
    Get-Content -LiteralPath $stdout -Tail 30
    Get-Content -LiteralPath $stderr -Tail 30
    throw "Headless Mesen failed with exit code $($process.ExitCode)"
}
if (-not (Test-Path -LiteralPath $completionPath)) {
    throw 'Mesen exited without completing the trace script'
}
$manifest.completed = $true
[System.IO.File]::WriteAllText($manifestPath, ($manifest | ConvertTo-Json), $encoding)
Write-Output "Mesen exited successfully; output: $($folder.FullName)"
