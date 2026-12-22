"""Build the Bank Guarantee Workbook (tab 3 as an Excel file) from a tariff file.

    python build_guarantee_workbook.py [tariff file] [-o excel/bank_guarantee_calculator.xlsm] [--no-macros]

The tariff file defaults to the committed real export. Run it again after each
new export, or when the period lists should reach further ahead; a file the app
rejects stops the build and writes nothing. The macros (the "Save snapshot" and
"Clear list" buttons) are added by Excel itself, so a full build needs Windows,
Excel and "Trust access to the VBA project object model"; --no-macros writes a
plain .xlsx with the same formulas instead."""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

from core import points, tariffs
from core.guarantee_workbook import build_guarantee_workbook
from core.workbook import WorkbookError

ROOT = Path(__file__).resolve().parent
DEFAULT_OUTPUT = ROOT / "excel" / "bank_guarantee_calculator.xlsm"
REAL_FILE = ROOT / "data" / "real" / "tariffs_real.xlsx"
MACROS = ROOT / "tools" / "excel" / "guarantee_macros.bas"
ADD_MACROS = ROOT / "tools" / "excel" / "add_macros.ps1"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("tariff_file", nargs="?", type=Path, default=REAL_FILE)
    parser.add_argument("-o", "--output", type=Path, default=None)
    parser.add_argument("--no-macros", action="store_true", help="write a plain .xlsx without the buttons")
    args = parser.parse_args(argv)
    output = args.output or (DEFAULT_OUTPUT.with_suffix(".xlsx") if args.no_macros else DEFAULT_OUTPUT)

    result = tariffs.load_tariffs(args.tariff_file)
    for message in result.warnings:
        print(f"Warning: {message}")
    if not result.ok:
        for message in result.errors:
            print(message, file=sys.stderr)
        return 1
    try:
        workbook = build_guarantee_workbook(result.table, points.build_catalog(result.table), args.tariff_file.name,
                                            date.today())
    except WorkbookError as error:
        print(error, file=sys.stderr)
        return 1
    output.parent.mkdir(parents=True, exist_ok=True)
    if args.no_macros:
        workbook.save(output)
        print(f"Wrote {output}")
        return 0

    with tempfile.TemporaryDirectory() as folder:
        plain = Path(folder) / "bank_guarantee_calculator.xlsx"
        workbook.save(plain)
        done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                               str(ADD_MACROS), str(plain), str(MACROS), str(output.resolve())],
                              stdin=subprocess.DEVNULL)
    if done.returncode != 0:
        print("The macros could not be added; nothing was written.", file=sys.stderr)
        return 1
    print(f"Wrote {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
