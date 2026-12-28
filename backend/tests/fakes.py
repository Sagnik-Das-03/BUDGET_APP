"""In-memory fake of GoogleSheetsService's interface - lets the sync engine and
reports be tested without any real network/API calls (spec section 29)."""
from dataclasses import dataclass


@dataclass
class FakeSheetInfo:
    title: str
    sheet_id: int
    rows: int = 40
    cols: int = 16


class FakeGoogleSheetsService:
    def __init__(self):
        self._next_sheet_id = 1
        self.sheets: dict[str, int] = {}
        self.values: dict[str, list[list]] = {}
        self.charts: dict[int, list[int]] = {}
        self._next_chart_id = 1
        self.conditional_formats: dict[int, int] = {}
        self.row_counts: dict[int, int] = {}  # set by a resize, as on Google
        self.spreadsheets: dict[str, str] = {}
        self.shares: list[tuple] = []

    # ---------- spreadsheet-level ----------

    def create_spreadsheet(self, title: str) -> str:
        sid = f"fake-spreadsheet-{len(self.spreadsheets) + 1}"
        self.spreadsheets[sid] = title
        self.ensure_sheet(sid, "Transactions")
        return sid

    def share_with(self, spreadsheet_id: str, email: str, role: str = "writer") -> None:
        self.shares.append((spreadsheet_id, email, role))

    def find_spreadsheets(self, title: str) -> list[str]:
        return [sid for sid, name in self.spreadsheets.items() if name == title]

    def rename_spreadsheet(self, spreadsheet_id: str, title: str) -> None:
        self.spreadsheets[spreadsheet_id] = title

    def get_sheets(self, spreadsheet_id: str):
        return [FakeSheetInfo(title=t, sheet_id=i) for t, i in self.sheets.items()]

    def spreadsheet_url(self, spreadsheet_id: str) -> str:
        return f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/edit"

    # ---------- sheet management ----------

    def create_sheet(self, spreadsheet_id: str, title: str, rows: int = 2000, cols: int = 16) -> int:
        sid = self._next_sheet_id
        self._next_sheet_id += 1
        self.sheets[title] = sid
        self.values[title] = []
        self.charts[sid] = []
        return sid

    def ensure_sheet(self, spreadsheet_id: str, title: str) -> int:
        if title in self.sheets:
            return self.sheets[title]
        return self.create_sheet(spreadsheet_id, title)

    def delete_sheets(self, spreadsheet_id: str, sheet_ids: list[int]) -> None:
        for title in [t for t, i in self.sheets.items() if i in sheet_ids]:
            del self.sheets[title], self.values[title]

    def get_tops(self, spreadsheet_id: str, sheet_names: list[str]) -> dict[str, list[list]]:
        return {n: self.get_rows(spreadsheet_id, n)[:20] for n in sheet_names}

    def reorder_sheets(self, spreadsheet_id: str, sheet_ids_in_order: list[int]) -> None:
        by_id = {sid: title for title, sid in self.sheets.items()}
        # dict insertion order doubles as "tab order" for get_sheets() below,
        # same as the real API returning sheets in their tab-bar position.
        self.sheets = {by_id[sid]: sid for sid in sheet_ids_in_order if sid in by_id}

    # ---------- values ----------

    def get_rows(self, spreadsheet_id: str, sheet_name: str) -> list[list]:
        return [list(row) for row in self.values.get(sheet_name, [])]

    def append_rows(self, spreadsheet_id: str, sheet_name: str, rows: list[list]) -> None:
        self.values.setdefault(sheet_name, []).extend([list(r) for r in rows])

    def update_rows(self, spreadsheet_id: str, sheet_name: str, row_updates: dict) -> None:
        data = self.values.setdefault(sheet_name, [])
        for row_num, values in row_updates.items():
            idx = row_num - 1
            while len(data) <= idx:
                data.append([])
            data[idx] = list(values)

    def overwrite(self, spreadsheet_id: str, sheet_name: str, rows: list[list]) -> None:
        self.values[sheet_name] = [list(r) for r in rows]

    # ---------- formatting / charts ----------

    def batch_format(self, spreadsheet_id: str, requests: list[dict]) -> None:
        for req in requests:
            grid = req.get("updateSheetProperties", {}).get("properties", {})
            if "rowCount" in grid.get("gridProperties", {}):
                self.row_counts[grid["sheetId"]] = grid["gridProperties"]["rowCount"]
            if "addChart" in req:
                # Google refuses the whole batch for a chart below the tab's last row.
                cell = req["addChart"]["chart"]["position"]["overlayPosition"]["anchorCell"]
                rows = self.row_counts.get(cell["sheetId"])
                if rows is not None and cell["rowIndex"] >= rows:
                    raise ValueError(f"GridCoordinate.rowIndex[{cell['rowIndex']}] is after last row in grid[{rows - 1}]")
            if "deleteEmbeddedObject" in req:
                obj_id = req["deleteEmbeddedObject"]["objectId"]
                for sid, ids in self.charts.items():
                    if obj_id in ids:
                        ids.remove(obj_id)
            if "addConditionalFormatRule" in req:
                sheet_id = req["addConditionalFormatRule"]["rule"]["ranges"][0]["sheetId"]
                self.conditional_formats[sheet_id] = self.conditional_formats.get(sheet_id, 0) + 1
            if "deleteConditionalFormatRule" in req:
                sheet_id = req["deleteConditionalFormatRule"]["sheetId"]
                self.conditional_formats[sheet_id] = max(0, self.conditional_formats.get(sheet_id, 0) - 1)

    def get_chart_ids(self, spreadsheet_id: str, sheet_id: int) -> list[int]:
        return list(self.charts.get(sheet_id, []))

    def delete_charts(self, spreadsheet_id: str, chart_ids: list[int]) -> None:
        for sid, ids in self.charts.items():
            self.charts[sid] = [i for i in ids if i not in chart_ids]

    def get_conditional_format_count(self, spreadsheet_id: str, sheet_id: int) -> int:
        return self.conditional_formats.get(sheet_id, 0)

    def clear_conditional_formats(self, spreadsheet_id: str, sheet_id: int) -> None:
        self.conditional_formats[sheet_id] = 0
