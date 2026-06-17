"""
excel_exporter.py — Generates Excel reports using openpyxl.
"""

from typing import Any
import io

from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill


class ExcelExporter:
    """Exports TMC analytical data to Excel format."""

    @staticmethod
    def generate(report_data: dict[str, Any]) -> io.BytesIO:
        """
        Takes the aggregated report data and writes it to an Excel workbook in memory.
        """
        wb = Workbook()
        ws = wb.active
        ws.title = "TMC Report"

        # Define Styles
        header_font = Font(bold=True, color="FFFFFF")
        header_fill = PatternFill(start_color="4F81BD", end_color="4F81BD", fill_type="solid")
        center_align = Alignment(horizontal="center")

        def add_header(row_num: int, text: str):
            cell = ws.cell(row=row_num, column=1, value=text)
            cell.font = Font(bold=True, size=14)
            ws.merge_cells(start_row=row_num, start_column=1, end_row=row_num, end_column=2)

        def add_table_header(row_num: int, col1: str, col2: str):
            c1 = ws.cell(row=row_num, column=1, value=col1)
            c2 = ws.cell(row=row_num, column=2, value=col2)
            for c in (c1, c2):
                c.font = header_font
                c.fill = header_fill
                c.alignment = center_align

        def add_data_rows(start_row: int, data_dict: dict):
            current_row = start_row
            for key, val in data_dict.items():
                ws.cell(row=current_row, column=1, value=str(key).title())
                c2 = ws.cell(row=current_row, column=2, value=val)
                c2.alignment = center_align
                current_row += 1
            return current_row

        # Write Summary Data
        ws.column_dimensions['A'].width = 25
        ws.column_dimensions['B'].width = 20

        ws.cell(row=1, column=1, value="Traffic Turning Movement Count Report").font = Font(bold=True, size=16)
        ws.merge_cells("A1:B1")
        
        ws.cell(row=3, column=1, value="Date Generated:").font = Font(bold=True)
        ws.cell(row=3, column=2, value=report_data.get("generated_at", ""))
        
        ws.cell(row=4, column=1, value="Total Vehicles:").font = Font(bold=True)
        ws.cell(row=4, column=2, value=report_data.get("total_vehicles", 0))

        peak = report_data.get("peak_hour", {})
        ws.cell(row=5, column=1, value="Peak Hour:").font = Font(bold=True)
        peak_text = f"{peak.get('hour', 'N/A')}:00 ({peak.get('count', 0)} vehicles)" if peak else "N/A"
        ws.cell(row=5, column=2, value=peak_text)

        current_row = 7

        # Write Directions Table
        add_header(current_row, "Direction Counts")
        current_row += 1
        add_table_header(current_row, "Direction", "Count")
        current_row += 1
        current_row = add_data_rows(current_row, report_data.get("directions", {}))
        current_row += 2

        # Write Vehicle Class Table
        add_header(current_row, "Vehicle Class Breakdown")
        current_row += 1
        add_table_header(current_row, "Vehicle Class", "Count")
        current_row += 1
        add_data_rows(current_row, report_data.get("vehicle_classes", {}))

        # Save to BytesIO
        output = io.BytesIO()
        wb.save(output)
        output.seek(0)
        return output
