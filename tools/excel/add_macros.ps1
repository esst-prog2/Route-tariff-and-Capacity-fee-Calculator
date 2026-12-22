# Adds the VBA module and its two buttons to the Bank Guarantee Workbook and saves it as .xlsm.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools/excel/add_macros.ps1 <in.xlsx> <module.bas> <out.xlsm>
#
# Needs Excel with "Trust access to the VBA project object model" turned on (File > Options >
# Trust Center > Trust Center Settings > Macro Settings); without it the script stops with exit code 2.
param([Parameter(Mandatory)] [string] $Xlsx, [Parameter(Mandatory)] [string] $Module,
      [Parameter(Mandatory)] [string] $Out)

$ErrorActionPreference = "Stop"
$excel = New-Object -ComObject Excel.Application
$code = 0
try {
    $excel.Visible = $false
    $excel.DisplayAlerts = $false
    $workbook = $excel.Workbooks.Open((Resolve-Path $Xlsx).Path)
    try {
        $project = $workbook.VBProject
        [void]$project.VBComponents.Count
    } catch {
        [Console]::Error.WriteLine("Excel does not let scripts add macros. Turn on 'Trust access to the VBA project " +
            "object model' (File > Options > Trust Center > Trust Center Settings > Macro Settings) and build again.")
        $code = 2
        return
    }
    # The VBA editor imports CRLF text; the module may have been checked out with LF line endings.
    $crlf = Join-Path ([IO.Path]::GetTempPath()) ("guarantee_macros_" + [Guid]::NewGuid().ToString("N") + ".bas")
    $text = (Get-Content -Raw -Encoding ASCII (Resolve-Path $Module).Path) -replace "`r?`n", "`r`n"
    [IO.File]::WriteAllText($crlf, $text, [Text.Encoding]::ASCII)
    try { [void]$project.VBComponents.Import($crlf) } finally { Remove-Item $crlf -ErrorAction SilentlyContinue }

    $sheet = $workbook.Worksheets.Item("Calculator")
    $sheet.Unprotect()
    $buttons = @(
        @{ cell = "P1"; text = "Save snapshot"; macro = "SaveSnapshot" },
        @{ cell = "S1"; text = "Clear list"; macro = "ClearList" }
    )
    foreach ($b in $buttons) {
        $anchor = $sheet.Range($b.cell)
        $button = $sheet.Buttons().Add($anchor.Left, $anchor.Top + 4, 150, 34)
        $button.OnAction = $b.macro
        $button.Characters().Text = $b.text
        $button.Font.Bold = $true
        $button.Font.Size = 12
        $button.Placement = 3  # free floating: deleting rows does not move or resize it
        $button.Name = $b.macro
    }
    $sheet.Protect([Type]::Missing, $true, $true, $true)
    $sheet.Activate()
    [void]$sheet.Range("A25").Select()

    $target = [IO.Path]::GetFullPath($Out)
    if (Test-Path $target) { Remove-Item $target }
    $workbook.SaveAs($target, 52)  # xlOpenXMLWorkbookMacroEnabled
} finally {
    if ($workbook) { $workbook.Close($false) }
    $excel.Quit()
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($excel)
    [GC]::Collect()
}
exit $code
