Attribute VB_Name = "GuaranteeMacros"
Option Explicit

' Bank Guarantee Workbook: the macros behind the two buttons on the Calculator sheet.
' Built into excel/bank_guarantee_calculator.xlsm by build_guarantee_workbook.py; the
' row numbers below follow core/guarantee_workbook.py (FIRST_ROW, LAST_ROW).

Private Const CALC_SHEET As String = "Calculator"
Private Const FIRST_ROW As Long = 25
Private Const LAST_ROW As Long = 124
Private Const LAST_INPUT_COL As Long = 12  ' column L, the last yellow column

' The "Save snapshot" button: copies the booking list into a new sheet for each TSO in it.
Public Sub SaveSnapshot()
    Dim made As String
    made = MakeSnapshots()
    If made = "" Then
        MsgBox "The booking list is empty: there is nothing to save.", vbInformation, "Save snapshot"
    Else
        MsgBox "Saved as new sheets:" & vbLf & "  " & Replace(made, "|", vbLf & "  "), vbInformation, "Save snapshot"
    End If
End Sub

' One new sheet for each TSO of the list, named "<TSO> <today>", holding only that TSO's rows; each keeps
' calculating on its own. Returns the new sheets' names separated by "|", or "" when the list is empty.
Public Function MakeSnapshots() As String
    Dim src As Worksheet, ws As Worksheet, tso As Range, gone As Range
    Dim made As String, stamp As String, r As Long

    Set src = ThisWorkbook.Worksheets(CALC_SHEET)
    stamp = Format(Date, "yyyy-mm-dd")
    Application.ScreenUpdating = False
    For Each tso In ThisWorkbook.Names("lst_tso_name").RefersToRange.Cells
        If Application.WorksheetFunction.CountIf( _
                src.Range(src.Cells(FIRST_ROW, 1), src.Cells(LAST_ROW, 1)), tso.Value) > 0 Then
            src.Copy After:=ThisWorkbook.Sheets(ThisWorkbook.Sheets.Count)
            Set ws = ActiveSheet  ' the copy; the last sheet may be one of the hidden data sheets
            ws.Unprotect
            ws.Name = UniqueName(tso.Offset(0, 4).Value & " " & stamp)
            Set gone = Nothing
            For r = FIRST_ROW To LAST_ROW
                If CStr(ws.Cells(r, 1).Value) <> CStr(tso.Value) Then
                    If gone Is Nothing Then
                        Set gone = ws.Rows(r)
                    Else
                        Set gone = Union(gone, ws.Rows(r))
                    End If
                End If
            Next r
            If Not gone Is Nothing Then gone.Delete
            ws.Buttons.Delete  ' a snapshot has no buttons of its own
            ws.Range("A1").Value = tso.Value & " bookings"
            ws.Range("A3").Value = "Snapshot saved on " & Format(Now, "yyyy-mm-dd hh:nn") & _
                " from the Calculator sheet. It keeps calculating: change a yellow cell and its amounts follow. " & _
                "To add a booking, unprotect the sheet (Review > Unprotect Sheet), copy a whole row and insert it."
            ws.Protect DrawingObjects:=True, Contents:=True, Scenarios:=True
            made = made & IIf(made = "", "", "|") & ws.Name
        End If
    Next tso
    src.Activate
    Application.ScreenUpdating = True
    MakeSnapshots = made
End Function

' Empties every yellow cell of the booking list on the Calculator sheet.
Public Sub ClearList()
    If MsgBox("Empty every yellow cell of the booking list?", vbOKCancel + vbQuestion, "Clear list") <> vbOK Then
        Exit Sub
    End If
    With ThisWorkbook.Worksheets(CALC_SHEET)
        .Range(.Cells(FIRST_ROW, 1), .Cells(LAST_ROW, LAST_INPUT_COL)).ClearContents
    End With
End Sub

' The name itself if no sheet has it yet, else the name with " (2)", " (3)", ... (at most 31 characters).
Private Function UniqueName(ByVal wanted As String) As String
    Dim candidate As String, n As Long
    candidate = Left(wanted, 31)
    n = 1
    Do While SheetExists(candidate)
        n = n + 1
        candidate = Left(wanted, 31 - Len(" (" & n & ")")) & " (" & n & ")"
    Loop
    UniqueName = candidate
End Function

Private Function SheetExists(ByVal name As String) As Boolean
    Dim ws As Object
    For Each ws In ThisWorkbook.Sheets
        If StrComp(ws.Name, name, vbTextCompare) = 0 Then
            SheetExists = True
            Exit Function
        End If
    Next ws
End Function
