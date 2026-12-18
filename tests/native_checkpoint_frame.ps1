param([Parameter(Mandatory = $true)][string] $HostAssembly)
$ErrorActionPreference = 'Stop'
$hostFile = (Resolve-Path -LiteralPath $HostAssembly).Path
[void][Reflection.Assembly]::LoadFrom((Join-Path (Split-Path -Parent $hostFile) 'GEmuera.Core.dll'))
$assembly = [Reflection.Assembly]::LoadFrom($hostFile)
$contextType = $assembly.GetType('MinorShift.Emuera.GameProc.ExecutionContext', $true)
$labelType = $assembly.GetType('MinorShift.Emuera.GameProc.FunctionLabelLine', $true)
$label = $labelType.GetConstructors()[0].Invoke([object[]]@($null, 'NEXT_FIXTURE', $null))
$newContext = $contextType.GetConstructors()[0]
$parent = $newContext.Invoke([object[]]@($label, $null))
$frame = $newContext.Invoke([object[]]@($label, $parent))
$frame.LocalIntegers[0] = 79
$frame.ArgStrings = [string[]]::new(128)
$frame.ArgStrings[127] = 'pending'
$flags = [Reflection.BindingFlags]'NonPublic, Instance, Static'
$capture = $contextType.GetMethod('CaptureNextFrameValues', $flags)
$restore = $contextType.GetMethod('RestoreNextFrameValues', $flags)
if ($null -eq $capture -or $null -eq $restore) { throw 'Native frame checkpoint roundtrip is not implemented.' }
$values = $capture.Invoke($frame, $null)
$frame.LocalIntegers[0] = 77
$frame.ArgStrings[127] = 'future'
$resumed = $restore.Invoke($null, [object[]]@($label, $parent, $values))
$reloaded = $restore.Invoke($null, [object[]]@($label, $parent, $values))
$resumed.LocalIntegers[0] = 70
if ($reloaded.LocalIntegers[0] -ne 79 -or $resumed.ArgStrings[127] -ne 'pending' -or
    -not [object]::ReferenceEquals($resumed.Parent, $parent) -or
    $null -ne $contextType.GetField('localFloats', $flags).GetValue($resumed)) {
    throw 'Frame values aliased, variadic values were lost or nesting/lazy storage changed.'
}
'PASS: real nested native frame restores detached LOCAL and variadic ARG values.'
