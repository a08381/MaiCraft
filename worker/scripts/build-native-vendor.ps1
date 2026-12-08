param(
    [string]$Proxy,
    [string]$Cache = (Join-Path ([IO.Path]::GetTempPath()) 'maicraft-native26.3')
)

$ErrorActionPreference = 'Stop'
$vendor = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../vendor'))
$sources = Get-Content (Join-Path $vendor 'sources.json') -Raw | ConvertFrom-Json -AsHashtable
$downloadOptions = if ($Proxy) { @{ Proxy = $Proxy } } else { @{} }
New-Item -ItemType Directory -Force $Cache | Out-Null
foreach ($name in $sources.Keys) {
    $file = Join-Path $Cache $name
    if (-not (Test-Path $file)) {
        Invoke-WebRequest @downloadOptions -Uri $sources[$name].url -OutFile $file -TimeoutSec 180
    }
    if ((Get-FileHash $file -Algorithm SHA256).Hash.ToLowerInvariant() -ne $sources[$name].sha256) {
        throw "Source hash mismatch: $name"
    }
}

$chunkPatch = Join-Path $vendor $sources.chunk.local_patch
if ((Get-FileHash $chunkPatch -Algorithm SHA256).Hash.ToLowerInvariant() -ne $sources.chunk.local_patch_sha256) {
    throw 'Local chunk light patch hash mismatch'
}

function Expand-SelectedTar($Archive, $Destination, $Select) {
    $file = [IO.File]::OpenRead($Archive)
    $gzip = [IO.Compression.GZipStream]::new($file, [IO.Compression.CompressionMode]::Decompress)
    $tar = [System.Formats.Tar.TarReader]::new($gzip)
    try {
        while ($entry = $tar.GetNextEntry()) {
            if ($null -eq $entry.DataStream) { continue }
            $name = $entry.Name.Substring($entry.Name.IndexOf('/') + 1)
            if (-not (& $Select $name)) { continue }
            $target = Join-Path $Destination $name
            New-Item -ItemType Directory -Force ([IO.Path]::GetDirectoryName($target)) | Out-Null
            $output = [IO.File]::Create($target)
            try { $entry.DataStream.CopyTo($output) } finally { $output.Dispose() }
        }
    } finally {
        $tar.Dispose()
        $gzip.Dispose()
        $file.Dispose()
    }
}

function Write-Json($Path, $Value) {
    [IO.File]::WriteAllText($Path, ((ConvertTo-Json -InputObject $Value -Depth 100) + "`n"), [Text.UTF8Encoding]::new($false))
}

$packages = @{
    'minecraft-data' = 'wrapper'
    'minecraft-protocol' = 'protocol'
    'mineflayer' = 'mineflayer'
    'prismarine-chunk' = 'chunk'
    'prismarine-physics' = 'physics'
}
foreach ($name in $packages.Keys) {
    $target = Join-Path $vendor $name
    if (Test-Path $target) {
        Get-ChildItem $target | Select-Object -ExpandProperty Name | Write-Verbose
        Remove-Item $target -Recurse -Force
    }
    $select = switch ($name) {
        'minecraft-data' { { param($p) $p -match '^(index\.js|index\.d\.ts|package\.json|LICENSE|bin/generate_data\.js)$|^lib/' } }
        'minecraft-protocol' { { param($p) $p -match '^(src/|package\.json$|LICENSE$)' } }
        'mineflayer' { { param($p) $p -match '^(lib/|index\.js$|index\.d\.ts$|package\.json$|LICENSE$)' } }
        'prismarine-chunk' { { param($p) $p -match '^(src/|types/|index\.js$|package\.json$|LICENSE$)' } }
        'prismarine-physics' { { param($p) $p -match '^(lib/|index\.js$|package\.json$|LICENSE$)' } }
    }
    Expand-SelectedTar (Join-Path $Cache $packages[$name]) $target $select
}

$dataRoot = Join-Path $vendor 'minecraft-data/minecraft-data'
Expand-SelectedTar (Join-Path $Cache 'data') $dataRoot {
    param($p) $p -match '^(data/dataPaths\.json$|data/pc/common/|data/bedrock/common/|schemas/|README\.md$|LICENSE$|data/pc/latest/proto\.yml$)'
}
$pathsFile = Join-Path $dataRoot 'data/dataPaths.json'
$allPaths = Get-Content $pathsFile -Raw | ConvertFrom-Json -AsHashtable
$paths = [ordered]@{ pc = [ordered]@{}; bedrock = @{} }
$needed = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
foreach ($version in @('1.21.1', '26.1', '26.3')) {
    $paths.pc[$version] = $allPaths.pc[$version]
    foreach ($entry in $paths.pc[$version].GetEnumerator()) {
        $extension = $entry.Key -eq 'proto' ? 'yml' : 'json'
        [void]$needed.Add("data/$($entry.Value)/$($entry.Key).$extension")
    }
}
Expand-SelectedTar (Join-Path $Cache 'data') $dataRoot { param($p) $needed.Contains($p) }
Write-Json $pathsFile $paths
Write-Json (Join-Path $dataRoot 'data/pc/common/versions.json') @('1.21.1', '26.1', '26.3')
Write-Json (Join-Path $dataRoot 'data/bedrock/common/versions.json') @()

Push-Location $dataRoot
try {
    git apply --include=data/pc/26.3/protocol.json --include=data/pc/latest/proto.yml (Join-Path $Cache 'player-info')
    if ($LASTEXITCODE -ne 0) { throw 'player_info patch failed' }
    git apply (Join-Path $Cache 'animation-feature')
    if ($LASTEXITCODE -ne 0) { throw 'animation feature patch failed' }
} finally { Pop-Location }
Push-Location (Join-Path $vendor 'mineflayer')
try {
    git apply --include=lib/plugins/entities.js (Join-Path $Cache 'animation-handler')
    if ($LASTEXITCODE -ne 0) { throw 'animation handler patch failed' }
} finally { Pop-Location }

Push-Location (Join-Path $vendor 'prismarine-chunk')
try {
    git -c core.autocrlf=false apply $chunkPatch
    if ($LASTEXITCODE -ne 0) { throw 'chunk light nibble patch failed' }
    if ((Get-FileHash $sources.chunk.patched_file -Algorithm SHA256).Hash.ToLowerInvariant() -ne $sources.chunk.patched_file_sha256) {
        throw 'Patched chunk source hash mismatch'
    }
} finally { Pop-Location }

foreach ($name in $packages.Keys) {
    $file = Join-Path $vendor "$name/package.json"
    $package = Get-Content $file -Raw | ConvertFrom-Json -AsHashtable
    $package.version += '-maicraft.26.3.1'
    $package.Remove('devDependencies')
    $package.Remove('scripts')
    $package.Remove('overrides')
    $package.Remove('standard')
    $package.Remove('lint-staged')
    if ($name -eq 'mineflayer') { $package.dependencies['minecraft-protocol'] = '1.68.0-maicraft.26.3.1' }
    Write-Json $file $package
}
node (Join-Path $vendor 'minecraft-data/bin/generate_data.js')
if ($LASTEXITCODE -ne 0) { throw 'minecraft-data generation failed' }
Get-ChildItem $vendor -Directory | ForEach-Object {
    $files = Get-ChildItem $_.FullName -File -Recurse
    [pscustomobject]@{ package = $_.Name; files = $files.Count; bytes = ($files | Measure-Object Length -Sum).Sum }
}
