# PRO05 local development trial; not a redistributable client or an installer.
# No Python, SDK, build, import, model provider or control endpoint is used here.
[CmdletBinding()]
param([switch]$CheckOnly)

$ErrorActionPreference = 'Stop'
# Preserve the child's exit code even when the caller enables this PS 7 option.
# On Windows PowerShell 5.1 this is an ordinary, harmless local variable.
$PSNativeCommandUseErrorActionPreference = $false
$root = [IO.Path]::GetFullPath($PSScriptRoot)
$baseline = '7d5ed067f6b590c5b9757f23d3bfe88395bb96f6'
$oldEnvironment = @{}
$exitCode = 2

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

function Get-LocalPath([string]$relative) {
    if ([string]::IsNullOrWhiteSpace($relative) -or
        [IO.Path]::IsPathRooted($relative) -or $relative.Contains(':')) {
        throw 'Invalid relative path in local copy record.'
    }
    $parts = $relative -split '[/\\]'
    foreach ($part in $parts) {
        if ($part -eq '' -or $part -eq '.' -or $part -eq '..') {
            throw 'Invalid path component in local copy record.'
        }
    }
    $path = [IO.Path]::GetFullPath((Join-Path $root ($parts -join [IO.Path]::DirectorySeparatorChar)))
    if (-not $path.StartsWith($root + [IO.Path]::DirectorySeparatorChar,
                              [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Local path escapes the trial directory.'
    }
    $cursor = $path
    while ($cursor -and $cursor.Length -ge $root.Length) {
        if (Test-Path -LiteralPath $cursor) {
            $item = Get-Item -LiteralPath $cursor -Force
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
                throw 'Reparse points are not supported in a trial directory.'
            }
        }
        if ($cursor -eq $root) { break }
        $cursor = [IO.Path]::GetDirectoryName($cursor)
    }
    return $path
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
    foreach ($entry in $entries) {
        $file = Get-LocalPath $entry.Name
        if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {
            throw ('Missing copied file: ' + $entry.Name)
        }
        if ((Get-Item -LiteralPath $file).Length -ne $entry.Value.bytes -or
            (Get-CopyHash $file) -ne $entry.Value.sha256) {
            throw ('Changed copied file: ' + $entry.Name)
        }
    }
    $godotRelative = 'godot/' + $ready.godot_exe
    if (-not ($entries.Name -contains $godotRelative)) {
        throw 'The selected Godot executable was not in the reviewed copy.'
    }
    $godot = Get-LocalPath $godotRelative
    $project = Get-LocalPath 'project'
    $fixture = Get-LocalPath 'project/Next/fixture'
    if ($CheckOnly) {
        Write-Output 'PRO05_PRECHECK_OK: copied file integrity only; native runtime not executed.'
        $exitCode = 0
    } else {
        # This local trial keeps generated application data inside the NEW trial
        # directory. Read-only install layouts are a separate, unverified gate.
        $settings = @{
            DOTNET_ROOT = (Get-LocalPath 'dotnet')
            DOTNET_ROOT_X64 = (Get-LocalPath 'dotnet')
            DOTNET_MULTILEVEL_LOOKUP = '0'
            APPDATA = (Get-LocalPath 'userdata/roaming')
            LOCALAPPDATA = (Get-LocalPath 'userdata/local')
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
