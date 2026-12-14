# PRO05 local development trial; not a redistributable client or an installer.
# No Python, SDK, build, import, model provider or control endpoint is used here.
[CmdletBinding()]
param([switch]$CheckOnly)

$ErrorActionPreference = 'Stop'
# Preserve the child's exit code even when the caller enables this PS 7 option.
# On Windows PowerShell 5.1 this is an ordinary, harmless local variable.
$PSNativeCommandUseErrorActionPreference = $false
$root = [IO.Path]::GetFullPath($PSScriptRoot)
$baseline = 'e1f3bd4edc725a2a1005b22a3324f3bad738a1ee'
$oldEnvironment = @{}
$exitCode = 2
$dataLock = $null

# SHA256 is in both built-in runtimes; do not depend on inherited PSModulePath
# resolving a PowerShell 7 module inside Windows PowerShell 5.1.
function Get-CopyHash([string]$path) {
    $stream = [IO.File]::OpenRead($path)
    $algorithm = [Security.Cryptography.SHA256]::Create()
    try {
        return [BitConverter]::ToString($algorithm.ComputeHash($stream)).Replace('-', '')
    } finally {
        $algorithm.Dispose()
        $stream.Dispose()
    }
}

function Assert-NoRedirect([string]$path) {
    $cursor = $path
    while ($cursor) {
        $item = Get-Item -LiteralPath $cursor -Force -ErrorAction SilentlyContinue
        if ($null -ne $item -and
            (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0 -or
             $item.LinkType -eq 'HardLink')) {
            throw 'Reparse points, symbolic links and hard links are not supported.'
        }
        $cursor = [IO.Path]::GetDirectoryName($cursor)
    }
}

function Get-LocalPath([string]$relative, [string]$base = $root) {
    if ([string]::IsNullOrWhiteSpace($relative) -or
        [IO.Path]::IsPathRooted($relative) -or $relative.Contains(':') -or $relative.Contains('\')) {
        throw 'Invalid relative path in local copy record.'
    }
    $parts = $relative -split '/'
    foreach ($part in $parts) {
        if ($part -eq '' -or $part -eq '.' -or $part -eq '..' -or $part -match '[ .]$' -or
            $part -match '[<>:"|?*\x00-\x1f]' -or $part -match '^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\.|$)') {
            throw 'Invalid path component in local copy record.'
        }
    }
    $path = [IO.Path]::GetFullPath((Join-Path $base ($parts -join [IO.Path]::DirectorySeparatorChar)))
    if (-not $path.StartsWith($base.TrimEnd([IO.Path]::DirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar,
                              [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Local path escapes its declared root.'
    }
    Assert-NoRedirect $path
    return $path
}

function Assert-File([string]$path, $expected) {
    Assert-NoRedirect $path
    if (-not (Test-Path -LiteralPath $path -PathType Leaf) -or
        $expected.sha256 -notmatch '^[0-9a-f]{64}$' -or
        (Get-Item -LiteralPath $path).Length -ne $expected.bytes -or
        (Get-CopyHash $path) -ne $expected.sha256) {
        throw 'Missing or changed reviewed file; test data was not modified.'
    }
}

function Assert-Data([string]$data, $ready) {
    Assert-NoRedirect $data
    if (-not (Test-Path -LiteralPath $data -PathType Container) -or
        (Test-Path -LiteralPath (Join-Path $data '.pro05-data-incomplete'))) {
        throw 'Missing or incomplete test-data root. Do not recreate or clear it.'
    }
    $marker = Get-LocalPath '.pro05-data.json' $data
    $record = Get-Content -LiteralPath $marker -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($record.scope -ne 'local-development-only' -or $record.kind -ne 'original-test-data' -or
        $record.fixture_sha256 -ne $ready.fixture_sha256) {
        throw 'Unowned or incompatible test-data root. Migration is not supported.'
    }
    $static = @{}
    $directories = @{'userdata' = $true; 'game/sav' = $true; 'game/dat' = $true}
    $entries = @($ready.fixture.PSObject.Properties)
    if ($entries.Count -eq 0) { throw 'Missing static original inventory.' }
    foreach ($entry in $entries) {
        if (-not $entry.Name.StartsWith('game/', [StringComparison]::Ordinal)) {
            throw 'Invalid original fixture path.'
        }
        $programName = 'project/Next/fixture/' + $entry.Name.Substring(5)
        $programEntry = $ready.files.PSObject.Properties[$programName]
        if ($null -eq $programEntry -or $programEntry.Value.sha256 -ne $entry.Value.sha256 -or
            $programEntry.Value.bytes -ne $entry.Value.bytes -or $static.ContainsKey($entry.Name)) {
            throw 'Original data inventory is not bound to this reviewed program.'
        }
        $static[$entry.Name] = $true
        Assert-File (Get-LocalPath $entry.Name $data) $entry.Value
        $parent = $entry.Name
        while ($parent.Contains('/')) {
            $parent = $parent.Substring(0, $parent.LastIndexOf('/'))
            $directories[$parent] = $true
        }
    }
    foreach ($required in 'game/ERB/MAIN.ERB','game/CSV/GAMEBASE.CSV') {
        if (-not $static.ContainsKey($required)) { throw 'Incomplete original fixture inventory.' }
    }
    # Walk one directory at a time; reject redirects BEFORE descending. Mutable
    # save bytes are never hashed, parsed, repaired, migrated or deleted here.
    $pending = New-Object 'System.Collections.Generic.Stack[string]'
    $pending.Push($data)
    while ($pending.Count -gt 0) {
        foreach ($path in [IO.Directory]::EnumerateFileSystemEntries($pending.Pop())) {
            Assert-NoRedirect $path
            $relative = $path.Substring($data.Length + 1).Replace('\','/')
            $null = Get-LocalPath $relative $data
            $mutable = $relative -cmatch '^(userdata|game/sav|game/dat)/'
            if (Test-Path -LiteralPath $path -PathType Container) {
                if (-not $mutable -and -not $directories.ContainsKey($relative) -and
                    -not $relative.Equals('game/DEBUG')) {
                    throw 'Unexpected directory in original test data.'
                }
                $pending.Push($path)
            } elseif (-not $static.ContainsKey($relative) -and $relative -cne '.pro05-data.json') {
                # Reloaded config can move saves or select an editor. Match check_data's
                # fixed Windows SaveConfig / SaveDefault bytes, not arbitrary settings.
                if ($relative.Equals('game/emuera.config')) {
                    Assert-File $path @{bytes=3445; sha256='417e2d0e01bdcb3e4ebc1b527b4b90ab8cdb4fee2957316cbde5dd43dfaca92a'}
                    continue
                }
                if ($relative.Equals('game/setting.json')) {
                    Assert-File $path @{bytes=147; sha256='1bc575dc6db713a0cd289a57760ff83737fcab5800a3e87d3a1e19ff21bc6af7'}
                    continue
                }
                $mutable = $mutable -or $relative.Equals('game/DEBUG/load_times.log') -or
                    $relative.Equals('game/emuera_startup_errors.log')
                $mutable = $mutable -or $relative -cmatch '^game/(save[0-9]{2,}|global)\.sav(\.bak|\.lock|\.tmp\.[0-9a-f]{32})?$'
                if (-not $mutable -or $relative -match '\.(erb|erh|csv|cs|gd|exe|dll)$') {
                    throw 'Unexpected content in original test data.'
                }
            }
        }
    }
}

try {
    if (Test-Path -LiteralPath (Join-Path $root '.pro05-incomplete')) {
        throw 'The local copy was interrupted. It must not be launched.'
    }
    $readyPath = Get-LocalPath '.pro05-ready.json'
    $ready = Get-Content -LiteralPath $readyPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($ready.scope -ne 'local-development-only' -or $ready.baseline -ne $baseline -or
        $ready.upstream -ne 'ff3ce7e090f33c8f935878765e345e9cf1b8904c') {
        throw 'Wrong local trial scope or baseline.'
    }
    $entries = @($ready.files.PSObject.Properties)
    if ($entries.Count -eq 0) { throw 'Empty local file inventory.' }
    $known = @{}
    foreach ($entry in $entries) {
        if ($known.ContainsKey($entry.Name)) { throw 'Duplicate inventory path.' }
        $known[$entry.Name] = $true
        Assert-File (Get-LocalPath $entry.Name) $entry.Value
    }
    foreach ($required in 'Start-Original.ps1','project/.pro05-build.json','project/project.godot',
                          'project/Next/NextWorkbench.tscn','dotnet/dotnet.exe',
                          'godot/GodotSharp/Api/Debug/GodotPlugins.dll') {
        if (-not $known.ContainsKey($required)) { throw 'Incomplete reviewed program inventory.' }
    }
    $build = Get-Content -LiteralPath (Get-LocalPath 'project/.pro05-build.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($field in 'baseline','upstream','source_commit','source_tree','project_sha256') {
        if ($null -eq $build.$field -or $build.$field -cne $ready.build.$field) {
            throw 'Build receipt and reviewed copy have different identities.'
        }
    }
    if ($build.baseline -cne $baseline -or $build.upstream -cne $ready.upstream -or
        $build.source_commit -eq '7d5ed067f6b590c5b9757f23d3bfe88395bb96f6' -or
        $build.source_tree -eq '9c6ca5a91811881b8592a07f337518c3d3333e48' -or
        $build.source_commit -cnotmatch '^[0-9a-f]{40}$' -or $build.source_tree -cnotmatch '^[0-9a-f]{40}$' -or
        $build.project_sha256 -cnotmatch '^[0-9a-f]{64}$') { throw 'Invalid actual build identity.' }
    # One basename only, selected explicitly at staging time. No default profile,
    # nested game directory, arbitrary absolute path or old-data migration.
    if ($ready.data_name -isnot [string] -or $ready.data_name.Contains('/')) {
        throw 'Explicit sibling test-data root is required.'
    }
    $data = Get-LocalPath $ready.data_name ([IO.Path]::GetDirectoryName($root))
    if ($data -eq $root) { throw 'Program and test data must be distinct siblings.' }
    Assert-Data $data $ready
    $godotRelative = 'godot/' + $ready.godot_exe
    if (-not ($entries.Name -contains $godotRelative)) {
        throw 'The selected Godot executable was not in the reviewed copy.'
    }
    $godot = Get-LocalPath $godotRelative
    $project = Get-LocalPath 'project'
    $fixture = Get-LocalPath 'game' $data
    if ($CheckOnly) {
        Write-Output 'PRO05_PRECHECK_OK: copied file integrity only; native runtime not executed.'
        $exitCode = 0
    } else {
        # Exclusive read handle prevents two launcher sessions sharing saves.
        # Opening an existing marker never writes or truncates it. No stale lock
        # deletion is necessary: the OS releases the handle when the process dies.
        $dataLock = [IO.File]::Open((Get-LocalPath '.pro05-data.json' $data),
            [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::None)
        $settings = @{
            DOTNET_ROOT = (Get-LocalPath 'dotnet')
            DOTNET_ROOT_X64 = (Get-LocalPath 'dotnet')
            DOTNET_MULTILEVEL_LOOKUP = '0'
            DOTNET_CLI_HOME = (Get-LocalPath 'userdata' $data)
            APPDATA = (Get-LocalPath 'userdata/roaming' $data)
            LOCALAPPDATA = (Get-LocalPath 'userdata/local' $data)
        }
        foreach ($name in $settings.Keys) {
            $oldEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
            [Environment]::SetEnvironmentVariable($name, $settings[$name], 'Process')
        }
        New-Item -ItemType Directory -Path $settings.APPDATA -Force | Out-Null
        New-Item -ItemType Directory -Path $settings.LOCALAPPDATA -Force | Out-Null
        $arguments = @('--path', $project, 'res://Next/NextWorkbench.tscn',
                       '--', ('--game-root=' + $fixture))
        Write-Output 'PRO05: starting the actual native original sample; no success is asserted here.'
        Push-Location -LiteralPath $project
        try {
            & $godot @arguments
            $exitCode = $LASTEXITCODE
            if ($null -eq $exitCode) { $exitCode = 1 }
        } finally {
            Pop-Location
        }
    }
} catch {
    [Console]::Error.WriteLine('PRO05 refused/failed: ' + $_.Exception.Message)
    $exitCode = 2
} finally {
    if ($null -ne $dataLock) { $dataLock.Dispose() }
    foreach ($name in $oldEnvironment.Keys) {
        if ($null -eq $oldEnvironment[$name]) {
            # Remove absent variables explicitly: PS string binding can turn
            # null into an empty value, which .NET 9 preserves instead of deletes.
            Remove-Item -LiteralPath ('Env:' + $name) -ErrorAction SilentlyContinue
        } else {
            [Environment]::SetEnvironmentVariable($name, $oldEnvironment[$name], 'Process')
        }
    }
}
exit $exitCode
