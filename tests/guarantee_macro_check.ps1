# Runs the Bank Guarantee Workbook's snapshot macro in Excel and reports what it made.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File tests/guarantee_macro_check.ps1 <cases.json> <results.json>
#
# cases.json: {"workbook": "<path.xlsm>", "rows": [[A..L values], ...], "runs": 2, "edit": {"row": 0, "capacity": 1}}
# Writes the rows into the Calculator, runs MakeSnapshots "runs" times, then changes the capacity of the
# first booking on the first snapshot. Returns every sheet's name, and for the Calculator and each
# snapshot its A1 and A3 cells, its booking inputs and results (before and after the edit) and its buttons.
param([Parameter(Mandatory)] [string] $CasesPath, [Parameter(Mandatory)] [string] $ResultsPath)

$ErrorActionPreference = "Stop"
$spec = Get-Content -Raw -Encoding UTF8 $CasesPath | ConvertFrom-Json
$copy = Join-Path ([IO.Path]::GetTempPath()) ("guarantee_macro_" + [Guid]::NewGuid().ToString("N") + ".xlsm")
Copy-Item $spec.workbook $copy

function Convert-Value($value) {
    if ($null -eq $value) { return $null }
    if ($value -is [string]) { return $value.PSObject.BaseObject.ToString() }
    return [double]$value.PSObject.BaseObject
}

function Read-Sheet($sheet, [int] $first) {
    $last = $first
    while ($sheet.Cells.Item($last, 1).Value2) { $last++ }
    $rows = @()
    for ($r = $first; $r -lt $last; $r++) {
        $row = @()
        for ($c = 1; $c -le 24; $c++) { $row += , $sheet.Cells.Item($r, $c).Value2 }
        $rows += , $row
    }
    return [ordered]@{ name = $sheet.Name; a1 = $sheet.Range("A1").Value2; a3 = $sheet.Range("A3").Value2;
                       rows = $rows; buttons = $sheet.Buttons().Count; protected = $sheet.ProtectContents;
                       eur_total = $sheet.Range("W6").Value2 }
}

$excel = New-Object -ComObject Excel.Application
try {
    $excel.Visible = $false
    $excel.DisplayAlerts = $false
    $excel.AutomationSecurity = 1  # our own workbook: let its macros run
    $workbook = $excel.Workbooks.Open($copy)
    $calc = $workbook.Worksheets.Item("Calculator")
    $first = 25
    $n = @($spec.rows).Count
    $data = New-Object 'object[,]' $n, 12
    for ($i = 0; $i -lt $n; $i++) {
        $row = @($spec.rows[$i])
        for ($j = 0; $j -lt $row.Count; $j++) { $data[$i, $j] = Convert-Value $row[$j] }
    }
    $calc.Range("A$first").Resize($n, 12).Value2 = $data
    $made = @()
    for ($k = 0; $k -lt $spec.runs; $k++) { $made += , $excel.Run("MakeSnapshots") }
    $calc.Calculate()
    $sheets = @()
    foreach ($s in $workbook.Worksheets) { $sheets += , $s.Name }
    $before = @(Read-Sheet $calc $first)
    foreach ($name in ($made[0] -split "\|")) { $before += , (Read-Sheet $workbook.Worksheets.Item($name) $first) }
    $snap = $workbook.Worksheets.Item(($made[0] -split "\|")[0])
    $snap.Unprotect()
    $snap.Range("E$first").Value2 = [double]$spec.edit_capacity
    $excel.Calculate()
    $after = @((Read-Sheet $calc $first), (Read-Sheet $snap $first))
    $output = [ordered]@{ made = $made; sheets = $sheets; before = $before; after = $after }
    [IO.File]::WriteAllText($ResultsPath, (ConvertTo-Json $output -Depth 8 -Compress), (New-Object Text.UTF8Encoding $false))
} finally {
    if ($workbook) { $workbook.Close($false) }
    $excel.Quit()
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($excel)
    [GC]::Collect()
    Remove-Item $copy -ErrorAction SilentlyContinue
}
