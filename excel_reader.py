import openpyxl
from datetime import datetime


STATUS_COLUMN = "N"


def read_predictions(filepath="predictions_1x2_format_for_betting.xlsx"):
    wb = openpyxl.load_workbook(filepath, data_only=True)
    ws = wb["Sheet1"]

    # Read bankroll from O3
    bankroll = ws["O3"].value
    if bankroll is None:
        raise ValueError("Bankroll not found in cell O3")
    bankroll = float(bankroll)

    matches = []
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, values_only=False):
        vals = {c.column_letter: c.value for c in row}

        if vals.get("B") is None:
            continue

        match_date = vals["A"]
        if isinstance(match_date, datetime):
            match_date = match_date.date()

        status = str(vals.get(STATUS_COLUMN) or "").strip().upper()

        matches.append({
            "row_num": row[0].row,
            "date": match_date,
            "home_team": str(vals["B"]).strip(),
            "away_team": str(vals["C"]).strip(),
            "prob_home": float(vals["G"]),
            "prob_draw": float(vals["H"]),
            "prob_away": float(vals["I"]),
            "status": status,
        })

    wb.close()
    return matches, bankroll


def mark_done(filepath, row_nums):
    """Write DONE in column N for the given row numbers."""
    if not row_nums:
        return
    wb = openpyxl.load_workbook(filepath)
    ws = wb["Sheet1"]

    # Ensure header exists
    if ws[f"{STATUS_COLUMN}1"].value is None:
        ws[f"{STATUS_COLUMN}1"] = "Status"

    for rn in row_nums:
        ws[f"{STATUS_COLUMN}{rn}"] = "DONE"

    wb.save(filepath)
    wb.close()
