param(
    [Parameter(Mandatory = $true)][string] $HostAssembly,
    [ValidateSet('Frame', 'ProgramCounter', 'CallFrame')][string] $Case = 'Frame'
)
$ErrorActionPreference = 'Stop'
$hostFile = (Resolve-Path -LiteralPath $HostAssembly).Path
[void][Reflection.Assembly]::LoadFrom((Join-Path (Split-Path -Parent $hostFile) 'GEmuera.Core.dll'))
$assembly = [Reflection.Assembly]::LoadFrom($hostFile)
$contextType = $assembly.GetType('MinorShift.Emuera.GameProc.ExecutionContext', $true)
$labelType = $assembly.GetType('MinorShift.Emuera.GameProc.FunctionLabelLine', $true)
$flags = [Reflection.BindingFlags]'NonPublic, Instance, Static'
if ($Case -ne 'Frame') {
    $addressType = $assembly.GetType('MinorShift.Emuera.GameProc.NativeProgramCounter')
    if ($null -eq $addressType) { throw 'Native program counter roundtrip is not implemented.' }
    $labelCtor = $labelType.GetConstructors()[0]
    $posCtor = $labelCtor.GetParameters()[0].ParameterType.GetConstructor([type[]]@([string], [int]))
    $instructionType = $assembly.GetType('MinorShift.Emuera.GameProc.InstructionLine', $true)
    $instructionCtor = $instructionType.GetConstructors() | Where-Object { $_.GetParameters().Length -eq 3 }
    function NewHandler([string] $file, [int] $row) {
        $owner = $labelCtor.Invoke([object[]]@($posCtor.Invoke([object[]]@($file, $row)), 'EVENTCOMEND', $null))
        $line = $instructionCtor.Invoke([object[]]@($posCtor.Invoke([object[]]@($file, ($row + 1))), $null, $null))
        $line.ParentLabelLine = $owner
        $owner.NextLine = $line
        return $owner
    }
    if ($Case -eq 'CallFrame') {
        $callType = $assembly.GetType('MinorShift.Emuera.GameProc.CalledFunction', $true)
        $captureCall = $callType.GetMethod('CaptureNextCall', $flags)
        $restoreCall = $callType.GetMethod('RestoreNextCall', $flags)
        if ($null -eq $captureCall -or $null -eq $restoreCall) { throw 'Native call frame restore is not implemented.' }
        $dictionaryType = $assembly.GetType('MinorShift.Emuera.GameProc.LabelDictionary', $true)
        $processType = $assembly.GetType('MinorShift.Emuera.GameProc.Process', $true)
        function NewDispatch {
            $dictionary = [Activator]::CreateInstance($dictionaryType)
            # Supply the parsed event lists without booting the game/variable subsystem.
            $field = $dictionaryType.GetField('eventLabelDic', $flags)
            $groupType = $field.FieldType.GetGenericArguments()[1].GetElementType()
            $groups = [Array]::CreateInstance($groupType, 4)
            for ($i = 0; $i -lt $groups.Length; $i++) { $groups[$i] = [Activator]::CreateInstance($groupType) }
            foreach ($row in 10, 20, 30) {
                $handler = NewHandler 'ERB/event.erb' $row
                $handler.IsEvent = $true
                $dictionary.AddLabel($handler)
                $groups[2].Add($handler)
            }
            $field.GetValue($dictionary).Add('EVENTCOMEND', $groups)
            return $dictionary
        }
        $source = NewDispatch
        $process = $processType.GetConstructors()[0].Invoke([object[]]@($null))
        $processType.GetField('labelDic', $flags).SetValue($process, $source)
        $call = $callType.GetMethod('CallEventFunction').Invoke($null, [object[]]@($process, 'EVENTCOMEND', $null))
        $call.ShiftNext()
        $call.VariadicArgCount = 7
        $destination = NewDispatch
        $copy = $restoreCall.Invoke($null, [object[]]@($destination, $captureCall.Invoke($call, $null)))
        if ($null -eq $copy -or $copy.TopLabel.Position.LineNo -ne 10 -or
            $copy.CurrentLabel.Position.LineNo -ne 20 -or $copy.VariadicArgCount -ne 7) {
            throw 'Restored call did not retain its event cursor and variant arguments.'
        }
        $copy.ShiftNext()
        if ($copy.CurrentLabel.Position.LineNo -ne 30) { throw 'Restored events ran out of order.' }
        'PASS: native event continues from its restored handler, without replaying the first handler.'
        return
    }
    $original = NewHandler 'ERB/second.erb' 10
    $sameName = NewHandler 'ERB/first.erb' 10
    $loaded = NewHandler 'ERB/second.erb' 10
    $labels = [Array]::CreateInstance($labelType, 2)
    $labels.SetValue($sameName, 0)
    $labels.SetValue($loaded, 1)
    $address = $addressType.GetMethod('Capture', $flags).Invoke($null, [object[]]@($original.NextLine))
    $argsForResolve = [object[]]::new(1)
    $argsForResolve[0] = $labels
    $resolved = $addressType.GetMethod('Resolve', $flags).Invoke($address, $argsForResolve)
    if (-not [object]::ReferenceEquals($resolved, $loaded.NextLine)) {
        throw 'The return PC did not resolve to the matching handler after reload.'
    }
    'PASS: returning to a reloaded native handler does not alias a same-name handler.'
    return
}
$label = $labelType.GetConstructors()[0].Invoke([object[]]@($null, 'NEXT_FIXTURE', $null))
$newContext = $contextType.GetConstructors()[0]
$parent = $newContext.Invoke([object[]]@($label, $null))
$frame = $newContext.Invoke([object[]]@($label, $parent))
$frame.LocalIntegers[0] = 79
$frame.ArgStrings = [string[]]::new(128)
$frame.ArgStrings[127] = 'pending'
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
