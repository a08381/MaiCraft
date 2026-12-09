param(
    [Parameter(Mandatory)][ValidateSet('Prepare', 'Start', 'Status', 'Stop')][string]$Action,
    [Parameter(Mandatory)][string]$Root,
    [int]$WebPort = 18001
)
$ErrorActionPreference = 'Stop'
$Root = [IO.Path]::GetFullPath($Root)
$Project = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
if ($Root -eq $Project -or $Root.StartsWith($Project + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
    throw 'The acceptance root must be outside the plugin checkout.'
}
$env:PYTHONUTF8 = '1'
$env:PYTHONUNBUFFERED = '1'
$env:UV_PROJECT_ENVIRONMENT = Join-Path $Root '.venv'
$Cli = Join-Path $Root '.venv/Scripts/maibot.exe'
$Workspace = Join-Path $Root 'workspace'
$Evidence = Join-Path $Root 'evidence'
if ($Action -eq 'Start') {
    $StdinFile = Join-Path $Root 'empty-stdin.txt'
    [IO.File]::WriteAllText($StdinFile, '')
    $process = Start-Process $Cli -ArgumentList @('run', '--directory', ('"' + $Workspace + '"')) -WindowStyle Hidden -PassThru -WorkingDirectory $Root -RedirectStandardInput $StdinFile -RedirectStandardOutput (Join-Path $Evidence 'host-stdout.log') -RedirectStandardError (Join-Path $Evidence 'host-stderr.log')
    $process.Id | Set-Content (Join-Path $Root 'host-launcher.pid')
    Write-Output "MaiBot launcher PID=$($process.Id); logs: $Evidence"
    exit
}
if ($Action -eq 'Stop') {
    & $Cli host shutdown --directory $Workspace
    exit $LASTEXITCODE
}
if ($Action -eq 'Status') {
    & $Cli host status --directory $Workspace
    exit $LASTEXITCODE
}
# Prepare only operates on a workspace created by the official CLI in this root.
$bots = @((& $Cli host list --directory $Workspace | ConvertFrom-Json) | Where-Object name -eq 'MaiCraft-Acceptance')
if ($LASTEXITCODE -ne 0 -or $bots.Count -ne 1) {
    throw 'Create one Bot named MaiCraft-Acceptance with the official CLI before Prepare.'
}
$Bot = $bots[0].directory
$env:MAIBOT_INSTANCE_DIR = $Bot
$env:MAICRAFT_ACCEPTANCE_ROOT = $Root
$env:MAICRAFT_ACCEPTANCE_BOT = $Bot
$env:MAICRAFT_ACCEPTANCE_WEB_PORT = "$WebPort"
$configure = @'
from pathlib import Path
import os
import tomlkit

root = Path(os.environ['MAICRAFT_ACCEPTANCE_ROOT'])
bot = Path(os.environ['MAICRAFT_ACCEPTANCE_BOT'])
from src.host.layout import open_workspace
workspace = open_workspace(root / 'workspace')
for record in workspace.registry.list_bots():
    workspace.registry.set_desired_state(record.bot_id, 'running' if record.directory == bot else 'stopped')
path = root / 'workspace/host/config.toml'
host = tomlkit.parse(path.read_text(encoding='utf-8'))
host['webui']['port'] = int(os.environ['MAICRAFT_ACCEPTANCE_WEB_PORT'])
path.write_text(tomlkit.dumps(host), encoding='utf-8')
path = bot / 'config/bot_config.toml'
config = tomlkit.parse(path.read_text(encoding='utf-8'))
config['telemetry']['enable'] = False
config['a_memorix']['plugin']['enabled'] = False
config['maim_message']['enabled'] = False
config['mcp']['enable'] = False
config['plugin_runtime']['render']['enabled'] = False
config['plugin_runtime']['render']['auto_download_chromium'] = False
config['debug']['enable_console_input'] = False
config['chat']['reply_timing']['talk_value'] = 0.0
path.write_text(tomlkit.dumps(config), encoding='utf-8')
path = root / 'workspace/host/model_catalog.toml'
catalog = tomlkit.parse(path.read_text(encoding='utf-8'))
catalog['api_providers'] = []
catalog['models'] = []
path.write_text(tomlkit.dumps(catalog), encoding='utf-8')
path = bot / 'config/model_config.toml'
model = tomlkit.parse(path.read_text(encoding='utf-8'))
for task in model['model_task_config'].values():
    task['model_list'] = []
path.write_text(tomlkit.dumps(model), encoding='utf-8')
print(f'Prepared isolated Bot: {bot}')
'@
$SetupScript = Join-Path $Root 'configure-acceptance.py'
$configure | Set-Content -LiteralPath $SetupScript -Encoding utf8
uv run --no-sync --project (Join-Path $Root 'maibot-source') python $SetupScript
if ($LASTEXITCODE -ne 0) { throw 'Acceptance configuration failed.' }
$Plugin = Join-Path $Bot 'plugins/maicraft'
# The official catalog rejects junctions; install a real runtime copy.
if ((Test-Path -LiteralPath $Plugin) -and (Get-Item -LiteralPath $Plugin).LinkType -eq 'Junction') {
    [IO.Directory]::Delete($Plugin)
}
New-Item -ItemType Directory -Path (Join-Path $Plugin 'worker') -Force | Out-Null
Copy-Item (Join-Path $Project '_manifest.json'), (Join-Path $Project 'plugin.py') $Plugin -Force
foreach ($folder in @('plugin', 'protocol', 'blueprints', 'worker/src', 'worker/scripts', 'worker/vendor')) {
    & robocopy (Join-Path $Project $folder) (Join-Path $Plugin $folder) /E /XD __pycache__ /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "Runtime copy failed: $folder" }
}
foreach ($file in @('package.json', 'package-lock.json', '.npmrc', 'tsconfig.json')) {
    Copy-Item (Join-Path $Project "worker/$file") (Join-Path $Plugin "worker/$file") -Force
}
$Probe = Join-Path $Bot 'plugins/maicraft-acceptance-probe'
New-Item -ItemType Directory -Path $Probe -Force | Out-Null
Copy-Item (Join-Path $PSScriptRoot 'probe_plugin.py') (Join-Path $Probe 'plugin.py')
Copy-Item (Join-Path $PSScriptRoot 'probe_manifest.json') (Join-Path $Probe '_manifest.json')
Write-Output 'Prepared plugin and local-only command probe; Minecraft remains disabled by default.'
exit 0
