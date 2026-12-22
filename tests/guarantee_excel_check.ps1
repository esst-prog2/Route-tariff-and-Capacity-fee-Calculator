# Fills the Bank Guarantee Workbook's booking rows in Excel and reads back the results.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File tests/guarantee_excel_check.ps1 <cases.json> <results.json>
#
# cases.json: {"workbook": "<path>", "batches": [{"rows": [[A..L values], ...], "names": {"in_rate_HUF": 400},
#              "read": ["out_gascade_deposit", ...]}]}
# Each batch clears the input cells (named in_rows), writes its rows from the first booking row down
# (null leaves a cell blank; strings stay text), sets the named cells, recalculates and returns the
# result columns of its rows (named out_rows) and every name in "read" (a value, or a list for a range).
# Excel errors come back as numbers below -2146826000. Excel runs invisibly on a temporary copy.
param([Parameter(Mandatory)] [string] $CasesPath, [Parameter(Mandatory)] [string] $ResultsPath)

$ErrorActionPreference = "Stop"
$spec = Get-Content -Raw -Encoding UTF8 $CasesPath | ConvertFrom-Json
$extension = [IO.Path]::GetExtension($spec.workbook)
$copy = Join-Path ([IO.Path]::GetTempPath()) ("guarantee_check_" + [Guid]::NewGuid().ToString("N") + $extension)
Copy-Item $spec.workbook $copy

function Convert-Value($value) {
    if ($null -eq $value) { return $null }
    if ($value -is [string]) { return $value.PSObject.BaseObject.ToString() }
    if ($value -is [bool]) { return [bool]$value }
    return [double]$value.PSObject.BaseObject
}

function Read-Range($range) {
    $value = $range.Value2
    if ($value -is [Array]) {
        $rows = $value.GetLength(0); $cols = $value.GetLength(1)
        $list = @()
        for ($i = 1; $i -le $rows; $i++) {
            $row = @()
            for ($j = 1; $j -le $cols; $j++) { $row += , $value[$i, $j] }
            $list += , $row
        }
        return , $list
    }
    return $value
}

$excel = New-Object -ComObject Excel.Application
try {
    $excel.Visible = $false
    $excel.DisplayAlerts = $false
    $excel.ScreenUpdating = $false
    $excel.AutomationSecurity = 3  # macros disabled: only the formulas are checked
    $workbook = $excel.Workbooks.Open($copy)
    $sheet = $workbook.Worksheets.Item("Calculator")
    $inputs = $workbook.Names.Item("in_rows").RefersToRange
    $outputs = $workbook.Names.Item("out_rows").RefersToRange
    $excel.Calculation = -4135  # manual: one recalculation per batch
    $results = @()
    foreach ($batch in $spec.batches) {
        [void]$inputs.ClearContents()
        $n = @($batch.rows).Count
        if ($n -gt 0) {
            $width = $inputs.Columns.Count
            $data = New-Object 'object[,]' $n, $width
            for ($i = 0; $i -lt $n; $i++) {
                $row = @($batch.rows[$i])
                for ($j = 0; $j -lt $row.Count; $j++) { $data[$i, $j] = Convert-Value $row[$j] }
            }
            $inputs.Resize($n, $width).Value2 = $data
        }
        if ($batch.names) {
            foreach ($entry in $batch.names.PSObject.Properties) {
                $cell = $workbook.Names.Item($entry.Name).RefersToRange
                $value = Convert-Value $entry.Value
                if ($null -eq $value) { [void]$cell.ClearContents() } else { $cell.Value2 = $value }
            }
        }
        $excel.CalculateFull()
        $values = [ordered]@{ rows = @() }
        if ($n -gt 0) { $values.rows = Read-Range ($outputs.Resize($n, $outputs.Columns.Count)) }
        foreach ($name in @($batch.read)) {
            if ($name) { $values[$name] = Read-Range $workbook.Names.Item($name).RefersToRange }
        }
        $results += , $values
    }
    $output = [ordered]@{ results = $results }
    $json = ConvertTo-Json $output -Depth 8 -Compress
    [IO.File]::WriteAllText($ResultsPath, $json, (New-Object Text.UTF8Encoding $false))
} finally {
    if ($workbook) { $workbook.Close($false) }
    $excel.Quit()
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($excel)
    [GC]::Collect()
    Remove-Item $copy -ErrorAction SilentlyContinue
}
