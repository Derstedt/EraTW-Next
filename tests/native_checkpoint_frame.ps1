param(
    [Parameter(Mandatory = $true)][string] $HostAssembly,
    [ValidateSet('Frame', 'ProgramCounter', 'CallFrame', 'Stack', 'WaitRequest', 'Execution', 'Random', 'IntegerWorld', 'TimedWait', 'InstallWait', 'VmCheckpoint', 'TextDisplay', 'FixtureIdentity', 'ContentIdentity', 'RouteProjection', 'TitleOpening')][string] $Case = 'Frame'
)
$ErrorActionPreference = 'Stop'
$hostFile = (Resolve-Path -LiteralPath $HostAssembly).Path
[void][Reflection.Assembly]::LoadFrom((Join-Path (Split-Path -Parent $hostFile) 'GEmuera.Core.dll'))
$assembly = [Reflection.Assembly]::LoadFrom($hostFile)
$contextType = $assembly.GetType('MinorShift.Emuera.GameProc.ExecutionContext', $true)
$labelType = $assembly.GetType('MinorShift.Emuera.GameProc.FunctionLabelLine', $true)
$flags = [Reflection.BindingFlags]'NonPublic, Instance, Static'
if ($Case -eq 'TitleOpening') {
    $frameType = $assembly.GetType('EraTW.Next.GEmuera.NativeFrame', $true)
    $titleInput = $assembly.GetType('EraTW.Next.GEmuera.NativeDecision', $true).GetMethod('BuiltInTitleInput', $flags)
    $options = [System.Text.Json.JsonSerializerOptions]::new()
    $fixture = '{"RequestId":5,"InputType":"IntValue","Lines":[],"Choices":[],"AtBuiltInTitle":true}'
    $builtin = [System.Text.Json.JsonSerializer]::Deserialize($fixture, $frameType, $options)
    $custom = [System.Text.Json.JsonSerializer]::Deserialize($fixture.Replace('true', 'false'), $frameType, $options)
    $gone = [System.Text.Json.JsonSerializer]::Deserialize($fixture.Replace('":5', '":-1'), $frameType, $options)
    if ($titleInput.Invoke($null, [object[]]@($builtin, $false)) -ne '0' -or
        $titleInput.Invoke($null, [object[]]@($builtin, $true)) -ne '1' -or
        $null -ne $titleInput.Invoke($null, [object[]]@($custom, $false)) -or
        $null -ne $titleInput.Invoke($null, [object[]]@($gone, $false))) {
        throw 'Opening input was not tied to the native built-in title contract.'
    }
    'PASS: built-in native title offers fresh new game and load without guessing script-owned inputs.'
    return
}
if ($Case -eq 'RouteProjection') {
    $type = $assembly.GetType('EraTW.Next.GEmuera.LocalRoutes', $true)
    $frameType = $assembly.GetType('EraTW.Next.GEmuera.NativeFrame', $true)
    $options = [System.Text.Json.JsonSerializerOptions]::new()
    $file = [IO.Path]::Combine([IO.Path]::GetTempPath(), ('eratw-route-' + [guid]::NewGuid() + '.json'))
    try {
        [IO.File]::WriteAllText($file, '[{"Area":2,"Room":4,"SourceFile":"MAP.ERB","SourceLine":8,"Function":"MAP","Value":"10","Label":"East","ToArea":3,"ToRoom":4}]')
        $routes = $type.GetMethod('Load', $flags).Invoke($null, [object[]]@($file))
        $exits = $type.GetMethod('Exits', $flags)
        $json = '{"SessionId":"c5dad4f1-40c7-4f9a-afe5-397c9a07cab3","Revision":1,"RequestId":2,"InputType":"IntValue","EngineState":"WaitInput","Lines":[],"Choices":[{"Label":"East","Value":"10"},{"Label":"Talk","Value":"20"}],"SourceFile":"MAP.ERB","SourceLine":8,"FunctionName":"MAP","World":{"Values":[{"Key":"area","Available":true,"Value":2},{"Key":"room","Available":true,"Value":4}]}}'
        $frame = [System.Text.Json.JsonSerializer]::Deserialize($json, $frameType, $options)
        $matches = $exits.Invoke($routes, [object[]]@($frame))
        if ($matches.Length -ne 1 -or $matches[0].Item1.Value -ne '10' -or $matches[0].Item2.ToArea -ne 3) {
            throw 'The actual route projection did not expose precisely the native exit.'
        }
        $ambiguous = [System.Text.Json.JsonSerializer]::Deserialize($json.Replace('"20"', '"10"'), $frameType, $options)
        if ($exits.Invoke($routes, [object[]]@($ambiguous)).Length -ne 0) { throw 'The map exposed an ambiguous input.' }
        $region = ',"Region":{"Status":"observed","Candidates":[{"ChoiceIndex":0,"Kind":"exit","Area":3,"Room":4,"Value":"10","Label":"East","Unambiguous":true,"Availability":"gate-accepted-at-sample"}]}'
        $native = $type.GetMethod('NativeExits', $flags)
        $bound = [System.Text.Json.JsonSerializer]::Deserialize(($json.Substring(0, $json.Length - 1) + $region + '}'), $frameType, $options)
        $denied = [System.Text.Json.JsonSerializer]::Deserialize(($json.Substring(0, $json.Length - 1) + $region.Replace('gate-accepted-at-sample', 'gate-denied') + '}'), $frameType, $options)
        if ($native.Invoke($null, [object[]]@($bound)).Length -ne 1 -or $native.Invoke($null, [object[]]@($denied)).Length -ne 0) {
            throw 'Source-bound native exits did not respect the original gate snapshot.'
        }
    } finally { [IO.File]::Delete($file) }
    $profileRoot = [IO.Path]::Combine([IO.Path]::GetTempPath(), ('eratw-region-proof-' + [guid]::NewGuid()))
    $proof = [IO.Path]::Combine($profileRoot, 'binding.json')
    $erb = [IO.Path]::Combine($profileRoot, 'ERB')
    $code = [IO.Path]::Combine($erb, 'MAP.ERB')
    [void][IO.Directory]::CreateDirectory($erb)
    try {
        [IO.File]::WriteAllText($code, '@DRAW_MAP')
        $hash = (Get-FileHash -LiteralPath $code).Hash
        [IO.File]::WriteAllText($proof, (@{Adapter='tw-a-4910'; Id='offline'; Files=@{'ERB/MAP.ERB'=$hash}} | ConvertTo-Json))
        $nativeRegion = $assembly.GetType('EraTW.Next.GEmuera.NativeRegion', $true)
        $nativeRegion.GetMethod('Configure').Invoke($null, [object[]]@($proof, $profileRoot))
        $nativeRegion.GetMethod('Begin').Invoke($null, [object[]]@([guid]::NewGuid()))
        $resolve = $nativeRegion.GetMethod('Resolve', $flags)
        $origin = [Activator]::CreateInstance($assembly.GetType('EraTW.Next.GEmuera.NativeSource', $true), [object[]]@('MAP.ERB', 1, 'DRAW_MAP'))
        if ($resolve.Invoke($null, [object[]]@($origin)).Revision -ne $hash) { throw 'Native source binding lacks its reviewed revision.' }
        [IO.File]::WriteAllText($code, '@OTHER')
        $nativeRegion.GetMethod('Begin').Invoke($null, [object[]]@([guid]::NewGuid()))
        if ($null -ne $resolve.Invoke($null, [object[]]@($origin))) { throw 'Changed source kept its route binding.' }
    } finally {
        [IO.File]::Delete($proof)
        [IO.File]::Delete($code)
        [IO.Directory]::Delete($erb)
        [IO.Directory]::Delete($profileRoot)
    }
    'PASS: native map lists exact exits and refuses ambiguous choices, failed gates, and changed sources.'
    return
}
if ($Case -eq 'ContentIdentity') {
    $identity = $assembly.GetType('EraTW.Next.GEmuera.NativeContentCheckpointIdentity', $true)
    $read = $identity.GetMethod('Read', $flags)
    $root = [IO.Path]::Combine([IO.Path]::GetTempPath(), ('eratw-content-' + [guid]::NewGuid()))
    $entries = @{ 'ERB/MAIN.ERB'='@MAIN'; 'CSV/GAMEBASE.CSV'='NAME,Original';
        'lang/local.csv'='Messages'; 'emuera.config'='configured'; 'setting.json'='{}' }
    try {
        foreach ($entry in $entries.GetEnumerator()) {
            $path = Join-Path $root $entry.Key
            [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($path))
            [IO.File]::WriteAllText($path, $entry.Value)
        }
        $initial = $read.Invoke($null, @($root))
        [void][IO.Directory]::CreateDirectory((Join-Path $root 'sav'))
        [IO.File]::WriteAllText((Join-Path $root 'sav/save99.sav'), 'private slot')
        [void][IO.Directory]::CreateDirectory((Join-Path $root 'DEBUG'))
        [IO.File]::WriteAllText((Join-Path $root 'DEBUG/load_times.log'), '[LOADTIME] csv: 127ms')
        if ($null -eq $initial -or $initial -cne $read.Invoke($null, @($root))) {
            throw 'An isolated native slot changed or prevented content binding.'
        }
        [IO.File]::WriteAllText((Join-Path $root 'lang/local.csv'), 'Changed')
        if ($initial -ceq $read.Invoke($null, @($root))) { throw 'Changed content kept the same identity.' }
        foreach ($file in 'lazyloading.cfg','unknown.dll') {
            $extra = Join-Path $root $file
            [IO.File]::WriteAllText($extra, 'not within the eager profile')
            if ($null -ne $read.Invoke($null, @($root))) { throw "Unsupported input admitted: $file" }
            [IO.File]::Delete($extra)
        }
    } finally {
        foreach ($name in @($entries.Keys) + @('sav/save99.sav', 'DEBUG/load_times.log', 'lazyloading.cfg','unknown.dll')) {
            $entryFile = Join-Path $root $name
            if ([IO.File]::Exists($entryFile)) { [IO.File]::Delete($entryFile) }
        }
        foreach ($name in 'ERB','CSV','lang','sav','DEBUG') {
            $dir = Join-Path $root $name
            if ([IO.Directory]::Exists($dir)) { [IO.Directory]::Delete($dir) }
        }
        if ([IO.Directory]::Exists($root)) { [IO.Directory]::Delete($root) }
    }
    'PASS: full-load identity separates slots, tracks content changes, and rejects lazy or unknown inputs.'
    return
}
if ($Case -eq 'FixtureIdentity') {
    $identity = $assembly.GetType('EraTW.Next.GEmuera.NativeFixtureCheckpointIdentity', $true)
    $read = $identity.GetMethod('ReadStatic', $flags)
    $complete = $identity.GetMethod('Complete', $flags)
    $project = [IO.Path]::Combine([IO.Path]::GetTempPath(), ('eratw-identity-' + [guid]::NewGuid()))
    $root = [IO.Path]::Combine($project, 'Next', 'fixture')
    $inputs = [ordered]@{'ERB/MAIN.ERB' = '@MAIN'; 'CSV/GAMEBASE.CSV' = 'NAME,Original'}
    $files = [ordered]@{}
    foreach ($entry in $inputs.GetEnumerator()) {
        $file = [IO.Path]::Combine($root, $entry.Key)
        [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($file))
        [IO.File]::WriteAllText($file, $entry.Value)
        $files['Next/fixture/' + $entry.Key] = (Get-FileHash -LiteralPath $file).Hash.ToLowerInvariant()
    }
    $marker = @{upstream = 'ff3ce7e090f33c8f935878765e345e9cf1b8904c'; files = $files}
    [IO.File]::WriteAllText([IO.Path]::Combine($project, '.next-overlay.json'), ($marker | ConvertTo-Json))
    $inputsBefore = $read.Invoke($null, [object[]]@($project, $root))
    if ($null -eq $inputsBefore -or $null -ne $read.Invoke($null, [object[]]@($project, $project))) {
        throw 'Only the manifest-backed fixture root should be eligible.'
    }
    $mvid = $assembly.ManifestModule.ModuleVersionId
    $v1 = $complete.Invoke($null, [object[]]@($inputsBefore, 'snake', 'effective-config-v1', $mvid, $mvid))
    [IO.File]::WriteAllText([IO.Path]::Combine($project, 'automatic.checkpoint'), 'writable profile content')
    if ($read.Invoke($null, [object[]]@($project, $root)) -cne $inputsBefore -or
        $complete.Invoke($null, [object[]]@($inputsBefore, 'snake', 'effective-config-v2', $mvid, $mvid)) -ceq $v1) {
        throw 'Slot data affected identity or an effective config change was ignored.'
    }
    [IO.File]::WriteAllText([IO.Path]::Combine($root, 'ERB', 'EXTRA.ERB'), '@UNKNOWN')
    if ($null -ne $read.Invoke($null, [object[]]@($project, $root))) { throw 'An unmanaged script was accepted.' }
    'PASS: composed fixture identity excludes slots, records effective configuration and refuses unmanaged scripts.'
    return
}
if ($Case -eq 'TextDisplay') {
    $screenType = $assembly.GetType('MinorShift.Emuera.GameView.NativeTextDisplay', $true)
    $consoleType = $assembly.GetType('MinorShift.Emuera.GameView.EmueraConsole', $true)
    $lineType = $assembly.GetType('MinorShift.Emuera.GameView.ConsoleDisplayLine', $true)
    $buttonType = $assembly.GetType('MinorShift.Emuera.GameView.ConsoleButtonString', $true)
    $spanType = $assembly.GetType('MinorShift.Emuera.GameView.ConsoleStyledString', $true)
    $partType = $spanType.BaseType.BaseType
    $styleType = $assembly.GetType('MinorShift.Emuera.GameView.StringStyle', $true)
    $colorType = $assembly.GetType('uEmuera.Drawing.Color', $true)
    $fontStyleType = $assembly.GetType('uEmuera.Drawing.FontStyle', $true)
    $console = [Runtime.CompilerServices.RuntimeHelpers]::GetUninitializedObject($consoleType)
    $generation = $consoleType.GetField('newButtonGeneration', $flags)
    $style = $styleType.GetConstructors() | Where-Object { $_.GetParameters().Length -eq 4 }
    $color = $colorType.GetMethod('FromArgb', [type[]]@([int])).Invoke($null, [object[]]@(-16119286))
    $styleValue = $style.Invoke([object[]]@($color, [Enum]::Parse($fontStyleType, 'Bold'), 'Arial', $null))
    $spanCtor = $spanType.GetConstructors() | Where-Object { $_.GetParameters().Length -eq 2 }
    $buttonCtor = $buttonType.GetConstructors() | Where-Object { $_.GetParameters().Length -eq 4 -and $_.GetParameters()[2].ParameterType -eq [long] }
    $buttons = [Array]::CreateInstance($buttonType, 2)
    for ($i = 0; $i -lt $buttons.Length; $i++) {
        $span = $spanCtor.Invoke([object[]]@("choice $i", $styleValue))
        $span.PointX = 5
        $span.Width = 83
        $parts = [Array]::CreateInstance($partType, 1)
        $parts.SetValue($span, 0)
        $generation.SetValue($console, $i+7)
        $button = $buttonCtor.Invoke([object[]]@($console, $parts, 12L, '12'))
        $button.PointX = 5
        $button.Width = 90
        $buttons.SetValue($button, $i)
    }
    $originProp = $buttonType.GetProperty('NextOrigin', $flags)
    $origin = [Activator]::CreateInstance($assembly.GetType('EraTW.Next.GEmuera.NativeSource', $true),
        [object[]]@('MAP.ERB', 8, 'DRAW_MAP'))
    $originProp.SetValue($buttons.GetValue(1), $origin)
    $line = $lineType.GetConstructors()[0].Invoke([object[]]@($buttons, $true, $false))
    $line.SetAlignment('RIGHT', 400)
    $line.IsLineEnd = $false
    $line.LineNo = 19
    $backgroundField = $lineType.GetField('TextBackgroundColor')
    $backgroundField.SetValue($line, $color)
    $lines = [Array]::CreateInstance($lineType, 1)
    $lines.SetValue($line, 0)
    $arguments = [object[]]::new(1)
    $arguments[0] = $lines
    $snapshot = $screenType.GetMethod('Capture', $flags).Invoke($null, $arguments)
    $options = [System.Text.Json.JsonSerializerOptions]::new()
    $json = [System.Text.Json.JsonSerializer]::Serialize($snapshot, $screenType, $options)
    $snapshot = [System.Text.Json.JsonSerializer]::Deserialize($json, $screenType, $options)
    $generation.SetValue($console, 42)
    $copy = $screenType.GetMethod('Restore', $flags).Invoke($snapshot, [object[]]@($console, $null))
    if ($copy.Length -ne 1 -or $copy[0].LineNo -ne 19 -or $copy[0].Align -ne 'RIGHT' -or
        $copy[0].IsLineEnd -or $colorType.GetMethod('ToArgb').Invoke($backgroundField.GetValue($copy[0]), $null) -ne -16119286 -or
        $copy[0].Buttons[0].Generation -ne 7 -or $copy[0].Buttons[1].Generation -ne 8 -or
        $copy[0].Buttons[0].Input -ne 12 -or $copy[0].Buttons[1].Input -ne 12 -or
        $copy[0].Buttons[0].PointX -ne $line.Buttons[0].PointX -or
        $copy[0].Buttons[1].StrArray[0].Str -ne 'choice 1' -or
        -not $origin.Equals($originProp.GetValue($copy[0].Buttons[1])) -or
        $copy[0].Buttons[1].StrArray[0].StringStyle.FontStyle -ne 'Bold' -or $console.NewButtonGeneration -ne 42) {
        throw 'Reconstruction lost native display semantics or changed the active button generation.'
    }
    foreach ($name in 'displayLineLock', 'cbgLock', 'displayLineList', 'cbgList') {
        $field = $consoleType.GetField($name, $flags)
        $field.SetValue($console, [Activator]::CreateInstance($field.FieldType))
    }
    $bufferField = $consoleType.GetField('printBuffer', $flags)
    $bufferField.SetValue($console, $bufferField.FieldType.GetConstructors()[0].Invoke([object[]]@($console)))
    $display = $consoleType.GetField('displayLineList', $flags).GetValue($console)
    [Array]::Reverse($buttons)
    $display.Add($line)
    $consoleType.GetField('lineNo', $flags).SetValue($console, 20)
    $consoleType.GetField('logicalLineCount', $flags).SetValue($console, 1L)
    $consoleType.GetField('lastButtonGeneration', $flags).SetValue($console, 8)
    $generation.SetValue($console, 9)
    $savedScreen = $consoleType.GetMethod('NextCaptureTextScreen', $flags).Invoke($console, $null)

    $display.Clear()
    $consoleType.GetField('lineNo', $flags).SetValue($console, 21)
    $consoleType.GetField('selectingButton', $flags).SetValue($console, $buttons[1])
    $generation.SetValue($console, 42)
    $install = $consoleType.GetMethod('NextPrepareTextScreen', $flags).Invoke($console, [object[]]@($savedScreen))
    if ($display.Count -ne 0 -or $console.NewButtonGeneration -ne 42) {
        throw 'Preparing a screen changed the live display.'
    }
    $install.Invoke()
    $active = $consoleType.GetMethod('HasCurrentGenerationButton', $flags).Invoke($console, [object[]]@($true))
    if ($display.Count -ne 1 -or $console.GetLineNo -ne 20 -or $console.LineCount -ne 1 -or
        $console.NewButtonGeneration -ne 45 -or $display[0].Buttons[0].Generation -ne 44 -or
        $display[0].Buttons[1].Generation -eq 44 -or $null -ne $console.SelectingButton -or
        -not $active -or -not [object]::ReferenceEquals($display[0].Buttons[0].ParentLine, $display[0])) {
        throw 'Installing the screen did not restore its native line and input state.'
    }
    'PASS: native text and choices prepare without writes, then restore lines and the active generation.'
    return
}
if ($Case -in 'TimedWait', 'InstallWait') {
    $consoleType = $assembly.GetType('MinorShift.Emuera.GameView.EmueraConsole', $true)
    $capture = $consoleType.GetMethod('NextCaptureCheckpointWait', $flags)
    if ($null -eq $capture) { throw 'Native remaining-wait capture is not implemented.' }
    # Use the real console fields and timer without creating a window or running a timer tick.
    $console = [Runtime.CompilerServices.RuntimeHelpers]::GetUninitializedObject($consoleType)
    $stateField = $consoleType.GetField('state', $flags)
    $stateField.SetValue($console, [Enum]::Parse($stateField.FieldType, 'WaitInput'))
    $request = [Activator]::CreateInstance($assembly.GetType('MinorShift.Emuera.GameProc.InputRequest', $true))
    $request.InputType = 'IntValue'
    $request.Timelimit = 2000L
    $consoleType.GetField('inputReq', $flags).SetValue($console, $request)
    $timer = [Activator]::CreateInstance($assembly.GetType('uEmuera.Forms.Timer', $true))
    try {
        $timer.Enabled = $true
        $consoleType.GetField('timer', $flags).SetValue($console, $timer)
        $consoleType.GetField('timerID', $flags).SetValue($console, $request.ID)
        $consoleType.GetField('timer_startTime', $flags).SetValue($console, 1000L)
        $consoleType.GetField('timer_endTime', $flags).SetValue($console, 3000L)
        $saved = $capture.Invoke($console, [object[]]@([uint32]2200))
        $expired = $capture.Invoke($console, [object[]]@([uint32]3000))
        if ($null -eq $saved -or $saved.Timelimit -ne 800 -or $null -ne $expired -or $request.Timelimit -ne 2000) {
            throw 'Timed wait did not preserve only the remaining time or captured an expired wait.'
        }
        if ($Case -eq 'InstallWait') {
            $install = $consoleType.GetMethod('NextInstallCheckpointWait', $flags)
            if ($null -eq $install) { throw 'Native checkpoint wait installation is not implemented.' }
            $next = $saved.GetType().GetMethod('Restore', $flags).Invoke($saved, $null)
            $install.Invoke($console, [object[]]@($next))
            if ($timer.Enabled -or -not $console.NeedSetTimer() -or $console.NeedSetTimer() -or
                $consoleType.GetField('timerID', $flags).GetValue($console) -ne $next.ID -or
                $consoleType.GetField('timer_endTime', $flags).GetValue($console) -
                $consoleType.GetField('timer_startTime', $flags).GetValue($console) -ne 800) {
                throw 'Restored timer reused an old request or did not arm once for its saved interval.'
            }
            'PASS: restored native wait replaces the old timer and arms once for the saved interval.'
            return
        }
        'PASS: native active wait captures remaining time without advancing an expired wait.'
    } finally {
        $timer.Dispose()
    }
    return
}
if ($Case -eq 'IntegerWorld') {
    $checkpointType = $assembly.GetType('MinorShift.Emuera.GameData.Variable.NativeBuiltinWorld')
    if ($null -eq $checkpointType) { throw 'Native built-in world checkpoint is not implemented.' }
    $gameType = $assembly.GetType('MinorShift.Emuera.GameData.GameBase', $true)
    $constantType = $assembly.GetType('MinorShift.Emuera.GameData.ConstantData', $true)
    $dataType = $assembly.GetType('MinorShift.Emuera.GameData.Variable.VariableData', $true)
    $characterType = $assembly.GetType('MinorShift.Emuera.GameData.Variable.CharacterData', $true)
    $codeType = $assembly.GetType('MinorShift.Emuera.GameData.Variable.VariableCode', $true)
    $configuration = $assembly.GetType('MinorShift.Emuera.Config', $true)
    foreach ($name in 'PalamLvDef', 'ExpLvDef') {
        $setterArgs = [object[]]::new(1)
        $setterArgs[0] = [Collections.Generic.List[long]]::new()
        $configuration.GetProperty($name).GetSetMethod($true).Invoke($null, $setterArgs)
    }
    $game = [Activator]::CreateInstance($gameType)
    $constant = [Activator]::CreateInstance($constantType)
    $constant.ItemPrice = [long[]]::new(0)
    $names = $constantType.GetField('names', $flags).GetValue($constant)
    for ($i = 0; $i -lt $names.Length; $i++) { $names[$i] = [string[]]::new(0) }
    function NewWorld { return $dataType.GetConstructors()[0].Invoke([object[]]@($game, $constant)) }
    function IndexOf([string] $variable) {
        return [int][Enum]::Parse($codeType, $variable) -band [int][Enum]::Parse($codeType, '__LOWERCASE__')
    }
    $constant.VariableIntArray2DLength[0] = (3L -shl 32) + 4L
    $constant.VariableIntArray3DLength[0] = (2L -shl 40) + (3L -shl 20) + 4L
    $constant.VariableIntArray3DLength[1] = 0L
    $constant.CharacterIntArray2DLength[0] = (2L -shl 32) + 3L
    $declType = $assembly.GetType('MinorShift.Emuera.GameProc.UserDefinedVariableData', $true)
    function AddCharacterDeclarations($world, [string] $floatName) {
        $textDecl = [Activator]::CreateInstance($declType)
        $textDecl.Name = 'MEMO'
        $textDecl.TypeIsStr = $true
        $textDecl.CharaData = $true
        $textDecl.Lengths = [int[]]@(3)
        [void]$world.CreateUserDefCharaVariable($textDecl)
        $floatDecl = [Activator]::CreateInstance($declType)
        $floatDecl.Name = $floatName
        $floatDecl.TypeIsFloat = $true
        $floatDecl.CharaData = $true
        $floatDecl.Dimension = 2
        $floatDecl.Lengths = [int[]]@(2,3)
        [void]$world.CreateUserDefCharaVariable($floatDecl)
    }
    function AddStaticDeclarations($world, [long] $offset) {
        $result = [Collections.Generic.List[object]]::new()
        for ($i = 0; $i -lt 4; $i++) {
            $decl = [Activator]::CreateInstance($declType)
            $decl.Name = @('COUNTER', 'LOCAL_CACHE', 'LOCAL_CACHE', 'GLOBAL_COUNTER')[$i]
            $decl.Lengths = [int[]]@(2)
            $decl.Private = $i -in 1, 2
            $decl.Global = $i -eq 3
            $token = if ($decl.Private) { $world.CreatePrivateVariable($decl) } else { $world.CreateUserDefVariable($decl) }
            $values = $token.GetArray()
            $values[1] = $offset + $i
            $result.Add($token)
        }
        return ,$result
    }
    $from = NewWorld
    $target = NewWorld
    AddCharacterDeclarations $from 'RATIO'
    AddCharacterDeclarations $target 'RATIO'
    $sourceStatics = AddStaticDeclarations $from 30
    $targetStatics = AddStaticDeclarations $target 90
    $flag = IndexOf 'FLAG'
    $base = IndexOf 'BASE'
    $temporary = IndexOf 'TFLAG'
    $global = IndexOf 'GLOBAL'
    $globals = IndexOf 'GLOBALS'
    $results = IndexOf 'RESULTS'
    $cstr = IndexOf 'CSTR'
    $from.DataString[0] = 'same day'
    $from.DataStringArray[$results][4] = 'choice'
    $from.DataStringArray[$globals][0] = 'source global'
    $target.DataStringArray[$globals][0] = 'target global'
    $from.DataIntegerArray2D[0].SetValue(31L, 1, 3)
    $from.DataIntegerArray3D[0].SetValue(71L, 1, 2, 3)
    $target.DataIntegerArray2D[0].SetValue(99L, 2, 3)
    $name = IndexOf 'NAME'
    $number = IndexOf 'NO'
    foreach ($labelText in 'first', 'second') {
        $character = $characterType.GetConstructors()[0].Invoke([object[]]@($constant, $from))
        $character.DataString[$name] = $labelText
        $character.DataInteger[$number] = 11L
        $from.CharacterList.Add($character)
    }
    $from.CharacterList[0].UserDefCVarDataList[0].SetValue('', 1)
    $from.CharacterList[0].UserDefCVarDataList[0].SetValue('saved', 2)
    $savedFloat = [BitConverter]::Int64BitsToDouble(0x7ff8000000000123L)
    $from.CharacterList[1].UserDefCVarDataList[1].SetValue($savedFloat, 1, 2)
    $from.DataIntegerArray[$flag][80] = 2L
    $from.DataIntegerArray[$temporary][3] = 11L
    $from.CharacterList[0].DataIntegerArray[$base][1] = 79L
    $from.CharacterList[0].DataStringArray[$cstr][2] = 'dialogue'
    $from.CharacterList[0].DataIntegerArray2D[0].SetValue(13L, 1, 2)
    $target.DataIntegerArray[$global][0] = 42L
    $target.DataIntegerArray[$flag][81] = 99L
    $randomType = $assembly.GetType('MinorShift._Library.MTRandom', $true)
    $rng = $randomType.GetConstructor([type[]]@([long])).Invoke([object[]]@([long]1234))
    [void]$rng.NextInt64(90)
    $checkpoint = $checkpointType.GetMethod('Capture', $flags).Invoke($null, [object[]]@($from, $rng))
    $options = [System.Text.Json.JsonSerializerOptions]::new()
    $json = [System.Text.Json.JsonSerializer]::Serialize($checkpoint, $checkpointType, $options)
    $checkpoint = [System.Text.Json.JsonSerializer]::Deserialize($json, $checkpointType, $options)
    $expectedNext = $rng.NextInt64(997)
    $from.CharacterList[0].UserDefCVarDataList[0].SetValue('future', 2)
    $sourceStatics[1].GetArray().SetValue(5L, 1)
    $from.DataString[0] = 'future'
    $from.DataIntegerArray3D[0].SetValue(0L, 1, 2, 3)
    $from.DataIntegerArray[$flag][80] = 0L
    $from.CharacterList[0].DataIntegerArray[$base][1] = 77L
    $from.CharacterList[0].DataString[$name] = 'future'
    $oldCharacter = $characterType.GetConstructors()[0].Invoke([object[]]@($constant, $target))
    $target.CharacterList.Add($oldCharacter)
    $existingFlagToken = $target.GetSystemVariableToken('FLAG')
    $existingFlags = $target.DataIntegerArray[$flag]
    $prepare = $checkpointType.GetMethod('PrepareInto', $flags)
    $prepared = $prepare.Invoke($checkpoint, [object[]]@($target))
    if ($target.CharacterList.Count -ne 1 -or -not [object]::ReferenceEquals($target.CharacterList[0], $oldCharacter) -or
        $target.DataIntegerArray[$flag][81] -ne 99 -or $targetStatics[2].GetArray().GetValue(1) -ne 92) {
        throw 'Preparing a checkpoint modified the active world before commit.'
    }
    $prepared.Commit.Invoke()
    $restored = $prepared.Random
    $wrong = NewWorld
    AddCharacterDeclarations $wrong 'RATIO'
    $wrongStatics = AddStaticDeclarations $wrong 50
    $wrong.DataString[0] = 'unchanged'
    $wrong.DataIntegerArray[$flag][80] = 41L
    $dataType.GetField('userDefinedStaticVarList', $flags).GetValue($wrong).RemoveAt(2)
    try {
        [void]$prepare.Invoke($checkpoint, [object[]]@($wrong))
        throw 'Expected mismatched static declaration to reject the checkpoint.'
    } catch {
        if ($_.Exception.InnerException -isnot [IO.InvalidDataException]) { throw }
    }
    if ($wrong.CharacterList.Count -ne 0 -or $wrong.DataString[0] -ne 'unchanged' -or
        $wrong.DataIntegerArray[$flag][80] -ne 41 -or $wrongStatics[0].GetArray().GetValue(1) -ne 50 -or
        -not [object]::ReferenceEquals($target.GetSystemVariableToken('FLAG'), $existingFlagToken) -or
        -not [object]::ReferenceEquals($target.DataIntegerArray[$flag], $existingFlags) -or
        $target.CharacterList.Count -ne 2 -or $target.CharacterList[0].DataString[$name] -ne 'first' -or
        $target.CharacterList[1].DataString[$name] -ne 'second' -or
        $target.CharacterList[1].DataInteger[$number] -ne 11 -or
        $target.DataIntegerArray[$flag][80] -ne 2 -or $target.CharacterList[0].DataIntegerArray[$base][1] -ne 79 -or
        $target.DataIntegerArray[$temporary][3] -ne 11 -or $target.DataIntegerArray[$flag][81] -ne 0 -or
        $target.DataIntegerArray[$global][0] -ne 42 -or
        $target.DataStringArray[$globals][0] -ne 'target global' -or
        $target.DataString[0] -ne 'same day' -or $target.DataStringArray[$results][4] -ne 'choice' -or
        $targetStatics[0].GetArray().GetValue(1) -ne 30 -or $targetStatics[1].GetArray().GetValue(1) -ne 31 -or
        $targetStatics[2].GetArray().GetValue(1) -ne 32 -or $targetStatics[3].GetArray().GetValue(1) -ne 93 -or
        $target.CharacterList[0].DataStringArray[$cstr][2] -ne 'dialogue' -or
        $null -ne $target.CharacterList[0].UserDefCVarDataList[0].GetValue(0) -or
        $target.CharacterList[0].UserDefCVarDataList[0].GetValue(1) -cne '' -or
        $target.CharacterList[0].UserDefCVarDataList[0].GetValue(2) -ne 'saved' -or
        [BitConverter]::DoubleToInt64Bits($target.CharacterList[1].UserDefCVarDataList[1].GetValue(1, 2)) -ne 0x7ff8000000000123L -or
        $target.CharacterList[0].DataIntegerArray2D[0].GetValue(1, 2) -ne 13 -or
        $target.DataIntegerArray2D[0].GetValue(1, 3) -ne 31 -or
        $target.DataIntegerArray2D[0].GetValue(2, 3) -ne 0 -or
        $target.DataIntegerArray3D[0].GetValue(1, 2, 3) -ne 71 -or
        $restored.NextInt64(997) -ne $expectedNext) {
        throw 'Prepared world lost built-in state, retained stale state, or touched globals.'
    }
    'PASS: native world prepares without writes; commit restores roster and variables without replacing bound tokens.'
    return
}
if ($Case -eq 'Random') {
    $checkpointType = $assembly.GetType('MinorShift.Emuera.GameData.Variable.NativeRandomCheckpoint')
    if ($null -eq $checkpointType) { throw 'Native RNG checkpoint is not implemented.' }
    $randomType = $assembly.GetType('MinorShift._Library.MTRandom', $true)
    $constructor = $randomType.GetConstructor([type[]]@([long]))
    $active = $constructor.Invoke([object[]]@([long]12345))
    $uninterrupted = $constructor.Invoke([object[]]@([long]12345))
    [void]$active.NextInt64(100)
    [void]$uninterrupted.NextInt64(100)
    $checkpoint = $checkpointType.GetMethod('Capture', $flags).Invoke($null, [object[]]@($active))
    $expected = $uninterrupted.NextInt64(1000000)
    if ($active.NextInt64(1000000) -ne $expected) { throw 'Capturing changed the live RNG.' }
    $resumed = $checkpointType.GetMethod('Restore', $flags).Invoke($checkpoint, $null)
    if ($resumed.NextInt64(1000000) -ne $expected -or $resumed.NextDouble() -ne $uninterrupted.NextDouble()) {
        throw 'Restored RNG did not continue the exact native sequence.'
    }
    'PASS: real native MTRandom continues from the snapshot without changing the live stream.'
    return
}
if ($Case -eq 'WaitRequest') {
    $descriptor = $assembly.GetType('MinorShift.Emuera.GameProc.NativeWaitRequest')
    if ($null -eq $descriptor) { throw 'Native wait request restore is not implemented.' }
    $request = [Activator]::CreateInstance($assembly.GetType('MinorShift.Emuera.GameProc.InputRequest', $true))
    $request.InputType = 'StrButton'
    $request.OneInput = $true
    $request.HasDefValue = $true
    $request.DefStrValue = 'door'
    $request.EnablePointerInputMetadata = $true
    $state = $descriptor.GetMethod('Capture', $flags).Invoke($null, [object[]]@($request))
    $request.DefStrValue = 'future'
    $restored = $descriptor.GetMethod('Restore', $flags).Invoke($state, $null)
    $again = $descriptor.GetMethod('Restore', $flags).Invoke($state, $null)
    if ($restored.ID -eq $request.ID -or $restored.ID -eq $again.ID -or
        $restored.InputType -ne 'StrButton' -or $restored.DefStrValue -ne 'door' -or
        -not ($restored.OneInput -and $restored.HasDefValue -and $restored.EnablePointerInputMetadata)) {
        throw 'Restored input lost its parameters or reused an identity.'
    }
    'PASS: restored native requests preserve input semantics but never reuse an old ID.'
    return
}
if ($Case -ne 'Frame') {
    $addressType = $assembly.GetType('MinorShift.Emuera.GameProc.NativeProgramCounter')
    if ($null -eq $addressType) { throw 'Native program counter roundtrip is not implemented.' }
    $labelCtor = $labelType.GetConstructors()[0]
    $posCtor = $labelCtor.GetParameters()[0].ParameterType.GetConstructor([type[]]@([string], [int]))
    $instructionType = $assembly.GetType('MinorShift.Emuera.GameProc.InstructionLine', $true)
    $instructionCtor = $instructionType.GetConstructors() | Where-Object { $_.GetParameters().Length -eq 3 }
    function NewHandler([string] $file, [int] $row, [string] $name = 'EVENTCOMEND') {
        $owner = $labelCtor.Invoke([object[]]@($posCtor.Invoke([object[]]@($file, $row)), $name, $null))
        $line = $instructionCtor.Invoke([object[]]@($posCtor.Invoke([object[]]@($file, ($row + 1))), $null, $null))
        $line.ParentLabelLine = $owner
        $owner.NextLine = $line
        return $owner
    }
    if ($Case -in 'CallFrame', 'Stack', 'Execution', 'VmCheckpoint') {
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
        if ($Case -in 'Stack', 'Execution', 'VmCheckpoint') {
            $stateType = $assembly.GetType('MinorShift.Emuera.GameProc.ProcessState', $true)
            $captureStack = $stateType.GetMethod('CaptureNextStack', $flags)
            $restoreStack = $stateType.GetMethod('RestoreNextStack', $flags)
            if ($null -eq $captureStack -or $null -eq $restoreStack) { throw 'Native stack restore is not implemented.' }
            $childLabel = NewHandler 'ERB/sub.erb' 70 'SUBROUTINE'
            if ($Case -eq 'VmCheckpoint') { $childLabel.LocalFloatLength = 1 }
            $source.AddLabel($childLabel)
            $destination.AddLabel((NewHandler 'ERB/sub.erb' 70 'SUBROUTINE'))
            $child = $callType.GetMethod('CreateCalledFunctionMethod').Invoke($null, [object[]]@($childLabel, 'SUBROUTINE'))
            $child.updateRetAddress($call.CurrentLabel.NextLine)
            $state = $stateType.GetConstructors()[0].Invoke([object[]]@($null))
            $state.SystemState = 'Train_CallEventComEnd'
            $state.IntoFunction($call, $null, $null)
            $state.CurrentContext.LocalIntegers[0] = 79
            $state.IntoFunction($child, $null, $null)
            $state.CurrentContext.LocalIntegers[0] = 2
            $state.CurrentLine = $childLabel.NextLine
            if ($Case -eq 'VmCheckpoint') {
                $vmType = $assembly.GetType('MinorShift.Emuera.GameProc.NativeVmCheckpoint', $true)
                $consoleType = $assembly.GetType('MinorShift.Emuera.GameView.EmueraConsole', $true)
                $console = [Runtime.CompilerServices.RuntimeHelpers]::GetUninitializedObject($consoleType)
                $consoleState = $consoleType.GetField('state', $flags)
                $consoleState.SetValue($console, [Enum]::Parse($consoleState.FieldType, 'WaitInput'))
                $request = [Activator]::CreateInstance($assembly.GetType('MinorShift.Emuera.GameProc.InputRequest', $true))
                $request.InputType = 'EnterKey'
                $consoleType.GetField('inputReq', $flags).SetValue($console, $request)

                $configuration = $assembly.GetType('MinorShift.Emuera.Config', $true)
                foreach ($name in 'PalamLvDef', 'ExpLvDef') {
                    $setterArgs = [object[]]::new(1)
                    $setterArgs[0] = [Collections.Generic.List[long]]::new()
                    $configuration.GetProperty($name).GetSetMethod($true).Invoke($null, $setterArgs)
                }
                $game = [Activator]::CreateInstance($assembly.GetType('MinorShift.Emuera.GameData.GameBase', $true))
                $constantType = $assembly.GetType('MinorShift.Emuera.GameData.ConstantData', $true)
                $constant = [Activator]::CreateInstance($constantType)
                $constant.ItemPrice = [long[]]::new(0)
                $names = $constantType.GetField('names', $flags).GetValue($constant)
                for ($i = 0; $i -lt $names.Length; $i++) { $names[$i] = [string[]]::new(0) }
                $evaluatorType = $assembly.GetType('MinorShift.Emuera.GameData.Variable.VariableEvaluator', $true)
                $evaluator = $evaluatorType.GetConstructors()[0].Invoke([object[]]@($game, $constant, 1234L))
                $flagCode = $assembly.GetType('MinorShift.Emuera.GameData.Variable.VariableCode', $true)
                $flag = [int][Enum]::Parse($flagCode, 'FLAG') -band [int][Enum]::Parse($flagCode, '__LOWERCASE__')
                $process = $processType.GetConstructors()[0].Invoke([object[]]@($console))
                $processType.GetField('labelDic', $flags).SetValue($process, $source)
                $processType.GetField('state', $flags).SetValue($process, $state)
                $processType.GetField('originalState', $flags).SetValue($process, $state)
                $processType.GetField('vEvaluator', $flags).SetValue($process, $evaluator)
                $day = [int][Enum]::Parse($flagCode, 'DAY') -band [int][Enum]::Parse($flagCode, '__LOWERCASE__')
                $time = [int][Enum]::Parse($flagCode, 'TIME') -band [int][Enum]::Parse($flagCode, '__LOWERCASE__')
                $evaluator.VariableData.DataIntegerArray[$day][0] = 3L
                $evaluator.VariableData.DataIntegerArray[$time][0] = 719L
                $evaluator.VariableData.DataIntegerArray[$flag][80] = 2L
                [void]$evaluator.GetNextRand(100L)
                $captureVm = $processType.GetMethod('NextCaptureVmCheckpoint', $flags)
                $prepareVm = $processType.GetMethod('NextPrepareVmCheckpoint', $flags)
                $floatBits = 0x7ff8000000000123L
                $state.CurrentContext.LocalFloats[0] = [BitConverter]::Int64BitsToDouble($floatBits)
                $state.CurrentContext.ArgFloats = [double[]]@([BitConverter]::Int64BitsToDouble([long]::MinValue))
                $saved = $captureVm.Invoke($process, $null)
                $options = [System.Text.Json.JsonSerializerOptions]::new()
                $json = [System.Text.Json.JsonSerializer]::Serialize($saved, $vmType, $options)
                $decoded = [System.Text.Json.JsonSerializer]::Deserialize($json, $vmType, $options)
                $expectedRandom = $evaluator.GetNextRand(9999L)
                $state.CurrentContext.LocalIntegers[0] = 0
                $state.CurrentContext.LocalFloats[0] = 0
                $state.CurrentContext.ArgFloats[0] = 0
                $evaluator.VariableData.DataIntegerArray[$flag][80] = 0L
                $processType.GetField('labelDic', $flags).SetValue($process, $destination)

                $prepared = $prepareVm.Invoke($process, [object[]]@($decoded))
                if ($null -eq $prepared -or $prepared.Request.ID -eq $request.ID -or
                    $prepared.Request.InputType -ne 'EnterKey' -or
                    -not [object]::ReferenceEquals($state, $process.State) -or
                    $evaluator.VariableData.DataIntegerArray[$flag][80] -ne 0) {
                    throw 'Preparing the VM checkpoint changed the live VM or did not renew the wait.'
                }
                $prepared.CommitVm.Invoke()
                $copy = $process.State
                if ($evaluator.VariableData.DataIntegerArray[$flag][80] -ne 2 -or
                    $evaluator.GetNextRand(9999L) -ne $expectedRandom -or
                    [BitConverter]::DoubleToInt64Bits($copy.CurrentContext.LocalFloats[0]) -ne $floatBits -or
                    [BitConverter]::DoubleToInt64Bits($copy.CurrentContext.ArgFloats[0]) -ne [long]::MinValue -or
                    -not [object]::ReferenceEquals($copy, $processType.GetField('originalState', $flags).GetValue($process)) -or
                    -not [object]::ReferenceEquals($request, $consoleType.GetField('inputReq', $flags).GetValue($console))) {
                    throw 'VM commit lost world state/RNG or prematurely changed the console wait.'
                }
                foreach ($name in 'displayLineLock', 'cbgLock', 'displayLineList', 'cbgList') {
                    $field = $consoleType.GetField($name, $flags)
                    $field.SetValue($console, [Activator]::CreateInstance($field.FieldType))
                }
                $bufferField = $consoleType.GetField('printBuffer', $flags)
                $bufferField.SetValue($console, $bufferField.FieldType.GetConstructors()[0].Invoke([object[]]@($console)))
                $assembly.GetType('MinorShift.Emuera.GlobalStatic', $true).GetField('Process').SetValue($null, $process)
                $bridge = $assembly.GetType('EraTW.Next.GEmuera.NextBridge', $true)
                $threadType = $assembly.GetType('EmueraThread', $true)
                $thread = $threadType.GetProperty('instance').GetValue($null)
                $latest = $bridge.GetProperty('Latest')
                $logDirectory = Join-Path ([IO.Path]::GetTempPath()) ('eratw-node-' + [guid]::NewGuid().ToString('N'))
                $bridge.GetProperty('Enabled').SetValue($null, $true)
                $bridge.GetProperty('HistoryDirectory').SetValue($null, $logDirectory)
                try {
                    [void]$bridge.GetMethod('Begin').Invoke($null, $null)
                    $slots = Join-Path $logDirectory 'slots'
                    [void]$threadType.GetMethod('NextBindCheckpointProfile', $flags).Invoke($thread, [object[]]@($slots.PSObject.BaseObject, 'verified-fixture-v1'))
                    [void]$threadType.GetMethod('NextBeginCheckpointSession', $flags).Invoke($thread, $null)
                    $observe = $threadType.GetMethod('NextObserveCheckpointWait', $flags)
                    $rolling = Join-Path $slots 'automatic.checkpoint'
                    if (-not $observe.Invoke($thread, [object[]]@($console)) -or
                        $observe.Invoke($thread, [object[]]@($console))) {
                        throw 'Original native wait did not produce exactly one automatic slot write.'
                    }
                    $originalSlot = [IO.File]::ReadAllText($rolling)
                    $firstNode = ($originalSlot | ConvertFrom-Json).Node
                    $saveManual = $threadType.GetMethod('NextSaveManualCheckpoint', $flags)
                    $loadSlot = $threadType.GetMethod('NextReadTextCheckpoint', $flags)
                    $manual = Join-Path $slots 'manual-0.checkpoint'
                    if (-not $saveManual.Invoke($thread, [object[]]@($process, $console, 0)) -or
                        [IO.File]::ReadAllText($manual) -cne $originalSlot) {
                        throw 'Manual save did not independently retain the same VM-node identity.'
                    }
                    [void]$bridge.GetMethod('Publish').Invoke($null, [object[]]@($console, $true))
                    $before = $latest.GetValue($null)
                    $captureCheckpoint = $threadType.GetMethod('NextCaptureTextCheckpoint', $flags)
                    $sessionCheckpoint = $captureCheckpoint.Invoke($thread, [object[]]@($process, $console))
                    if ($null -eq $sessionCheckpoint) { throw 'No owner-thread checkpoint was captured.' }
                    $submit = $threadType.GetMethod('TrySubmitNext', $flags)
                    if (-not $submit.Invoke($thread, [object[]]@($before.SessionId, $before.RequestId, $before.Revision, ''))) {
                        throw 'Could not queue the original request for the restore test.'
                    }
                    # An observed future branch has advanced its calendar and settled.
                    # Disk restore must not run the day-end or replay that settlement.
                    $evaluator.VariableData.DataIntegerArray[$day][0] = 4L
                    $evaluator.VariableData.DataIntegerArray[$time][0] = 0L
                    $evaluator.VariableData.DataIntegerArray[$flag][80] = 0L
                    $pending = $threadType.GetField('pendingInput', $flags)
                    $queued = $pending.GetValue($thread)
                    if ($null -ne $captureCheckpoint.Invoke($thread, [object[]]@($process, $console))) {
                        throw 'A submitted but unsettled wait was eligible for save.'
                    }
                    $contentIdentity = $threadType.GetField('nextCheckpointContent', $flags)
                    $contentIdentity.SetValue($thread, 'verified-fixture-v2')
                    if ($loadSlot.Invoke($thread, [object[]]@($process, $console, $null)) -or
                        -not [object]::ReferenceEquals($queued, $pending.GetValue($thread)) -or
                        -not [object]::ReferenceEquals($before, $latest.GetValue($null)) -or
                        [IO.File]::ReadAllText($rolling) -cne $originalSlot) {
                        throw 'Content rejection changed mailbox, projection, or rolling slot.'
                    }
                    $contentIdentity.SetValue($thread, 'verified-fixture-v1')
                    $processType.GetField('labelDic', $flags).SetValue($process, [Activator]::CreateInstance($dictionaryType))
                    if ($loadSlot.Invoke($thread, [object[]]@($process, $console, 0)) -or
                        -not [object]::ReferenceEquals($queued, $pending.GetValue($thread)) -or
                        -not [object]::ReferenceEquals($before, $latest.GetValue($null))) {
                        throw 'A failed prepare changed the original mailbox or projection.'
                    }
                    $processType.GetField('labelDic', $flags).SetValue($process, $destination)
                    $pending.SetValue($thread, $null)
                    $running = $threadType.GetField('running', $flags)
                    $running.SetValue($thread, $true)
                    try {
                        $requestSlot = $threadType.GetMethod('NextRequestCheckpoint', $flags)
                        $arguments = [object[]]@($before, 0, $true)
                        $task = $requestSlot.Invoke($thread, $arguments)
                        if ($task.IsCompleted -or
                            -not [object]::ReferenceEquals($before, $latest.GetValue($null)) -or
                            $submit.Invoke($thread, [object[]]@($before.SessionId, $before.RequestId, $before.Revision, ''))) {
                            throw 'Checkpoint ran before the owner service or did not reserve the mailbox.'
                        }
                        [void]$threadType.GetMethod('NextServiceCheckpoint', $flags).Invoke($thread, [object[]]@($console))
                        if (-not $task.IsCompletedSuccessfully -or -not $task.Result) {
                            throw 'A valid owner-thread checkpoint request did not restore.'
                        }
                    } finally { $running.SetValue($thread, $false) }
                    $after = $latest.GetValue($null)
                    if ($evaluator.VariableData.DataIntegerArray[$day][0] -ne 3 -or
                        $evaluator.VariableData.DataIntegerArray[$time][0] -ne 719 -or
                        $evaluator.VariableData.DataIntegerArray[$flag][80] -ne 2) {
                        throw 'Restoring a wait inherited the abandoned future calendar or its settlement.'
                    }
                    if ($null -ne $pending.GetValue($thread) -or $after.RequestId -eq $before.RequestId -or
                        $after.InputType -ne $before.InputType -or $after.LoadEpoch -ne ($before.LoadEpoch + 1) -or
                        $submit.Invoke($thread, [object[]]@($before.SessionId, $before.RequestId, $before.Revision, ''))) {
                        throw 'The previous input survived a successful owner-thread restore.'
                    }
                    $keepsDraft = $assembly.GetType('EraTW.Next.GEmuera.NativeDecision', $true).GetMethod('KeepsTextDraft', $flags)
                    $repaint = $before.GetType().GetMethod('<Clone>$').Invoke($before, $null)
                    $repaint.GetType().GetProperty('Revision').SetValue($repaint, [long]($before.Revision + 1))
                    if (-not $keepsDraft.Invoke($null, [object[]]@($before, $repaint)) -or
                        $keepsDraft.Invoke($null, [object[]]@($before, $after))) {
                        throw 'A repaint did not preserve its draft or the restored request retained the old draft.'
                    }
                    $copy = $process.State
                    if ($observe.Invoke($thread, [object[]]@($console)) -or [IO.File]::ReadAllText($rolling) -cne $originalSlot) {
                        throw 'A restored first frame rewrote the automatic slot.'
                    }
                    $nextWait = $sessionCheckpoint.Vm.Execution.Wait
                    $newRequest = $nextWait.GetType().GetMethod('Restore', $flags).Invoke($nextWait, $null)
                    [void]$consoleType.GetMethod('NextInstallCheckpointWait', $flags).Invoke($console, [object[]]@($newRequest))
                    if (-not $observe.Invoke($thread, [object[]]@($console))) { throw 'Fresh native wait did not advance the rolling slot.' }
                    $nextNode = ([IO.File]::ReadAllText($rolling) | ConvertFrom-Json).Node
                    if ($nextNode.Branch -eq $firstNode.Branch -or $nextNode.Ordinal -ne 1 -or
                        [IO.File]::ReadAllText($manual) -cne $originalSlot) {
                        throw 'Progress after restore did not start a separate branch.'
                    }
                } finally {
                    [void]$bridge.GetMethod('End').Invoke($null, [object[]]@($null))
                }
            } elseif ($Case -eq 'Execution') {
                $execution = $assembly.GetType('MinorShift.Emuera.GameProc.NativeExecutionCheckpoint')
                if ($null -eq $execution) { throw 'Native execution checkpoint is not implemented.' }
                $request = [Activator]::CreateInstance($assembly.GetType('MinorShift.Emuera.GameProc.InputRequest', $true))
                $request.InputType = 'EnterKey'
                $saved = $execution.GetMethod('Capture', $flags).Invoke($null, [object[]]@($state, $request))
                $options = [System.Text.Json.JsonSerializerOptions]::new()
                $json = [System.Text.Json.JsonSerializer]::Serialize($saved, $execution, $options)
                $state.CurrentContext.LocalIntegers[0] = 0
                $data = [System.Text.Json.JsonSerializer]::Deserialize($json, $execution, $options)
                $restored = $execution.GetMethod('Restore', $flags).Invoke($data, [object[]]@($null, $destination))
                if ($null -eq $restored -or $restored.Request.InputType -ne 'EnterKey' -or $restored.Request.ID -eq $request.ID) {
                    throw 'Restored execution did not provide a fresh native wait.'
                }
                $copy = $restored.State
            } else {
                $saved = $captureStack.Invoke($state, $null)
                $state.CurrentContext.LocalIntegers[0] = 0
                $copy = $restoreStack.Invoke($null, [object[]]@($null, $destination, $saved))
            }
            if ($null -eq $copy -or $copy.functionCount -ne 2 -or $copy.CurrentLine.Position.LineNo -ne 71 -or
                $copy.CurrentContext.LocalIntegers[0] -ne 2 -or $copy.SystemState -ne $state.SystemState) {
                throw 'The loaded nested stack did not retain its VM state.'
            }
            $copy.Return(0)
            if ($copy.functionCount -ne 1 -or $copy.CurrentLine.Position.LineNo -ne 21 -or
                $copy.CurrentContext.LocalIntegers[0] -ne 79) {
                throw 'Native Return did not continue at the reloaded caller.'
            }
            'PASS: real VM resumes nested execution and returns to the correct handler with saved locals.'
            return
        }
        $copy = $restoreCall.Invoke($null, [object[]]@($destination, $captureCall.Invoke($call, $null), $null))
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
