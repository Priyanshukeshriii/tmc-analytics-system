"""
excel_exporter.py — Generates Excel reports using openpyxl.
"""

from typing import Any
import io

from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill


class ExcelExporter:
    """Exports TMC analytical data to Excel format with SCATS movement breakdown."""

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
        section_font = Font(bold=True, size=13)
        center_align = Alignment(horizontal="center")

        def add_header(row_num: int, text: str):
            cell = ws.cell(row=row_num, column=1, value=text)
            cell.font = section_font
            ws.merge_cells(start_row=row_num, start_column=1, end_row=row_num, end_column=3)

        def add_table_header(row_num: int, *cols: str):
            for i, col in enumerate(cols, 1):
                c = ws.cell(row=row_num, column=i, value=col)
                c.font = header_font
                c.fill = header_fill
                c.alignment = center_align

        # Write Summary Data
        ws.column_dimensions['A'].width = 25
        ws.column_dimensions['B'].width = 20
        ws.column_dimensions['C'].width = 15

        ws.cell(row=1, column=1, value="Traffic Turning Movement Count Report").font = Font(bold=True, size=16)
        ws.merge_cells("A1:C1")
        
        ws.cell(row=3, column=1, value="Date Generated:").font = Font(bold=True)
        ws.cell(row=3, column=2, value=report_data.get("generated_at", ""))
        
        ws.cell(row=4, column=1, value="Total Vehicles:").font = Font(bold=True)
        ws.cell(row=4, column=2, value=report_data.get("total_vehicles", 0))

        peak = report_data.get("peak_hour", {})
        ws.cell(row=5, column=1, value="Peak Hour:").font = Font(bold=True)
        peak_text = f"{peak.get('hour', 'N/A')}:00 ({peak.get('count', 0)} vehicles)" if peak else "N/A"
        ws.cell(row=5, column=2, value=peak_text)

        current_row = 7

        # SCATS Turning Movement Counts
        add_header(current_row, "SCATS Turning Movement Counts")
        current_row += 1
        add_table_header(current_row, "Approach", "Movement", "Count")
        current_row += 1

        scats = report_data.get("scats_movements", {})
        for label, count in sorted(scats.items()):
            parts = label.rsplit(" ", 1)
            approach = parts[0] if len(parts) == 2 else label
            movement = parts[1] if len(parts) == 2 else ""
            ws.cell(row=current_row, column=1, value=approach)
            ws.cell(row=current_row, column=2, value=movement)
            c = ws.cell(row=current_row, column=3, value=count)
            c.alignment = center_align
            current_row += 1
        current_row += 2

        # Entry/Exit Direction Breakdown
        add_header(current_row, "Entry Direction Summary")
        current_row += 1
        add_table_header(current_row, "Direction", "Count")
        current_row += 1
        for k, v in sorted(report_data.get("entry_directions", {}).items()):
            ws.cell(row=current_row, column=1, value=k)
            c = ws.cell(row=current_row, column=2, value=v)
            c.alignment = center_align
            current_row += 1
        current_row += 2

        add_header(current_row, "Exit Direction Summary")
        current_row += 1
        add_table_header(current_row, "Direction", "Count")
        current_row += 1
        for k, v in sorted(report_data.get("exit_directions", {}).items()):
            ws.cell(row=current_row, column=1, value=k)
            c = ws.cell(row=current_row, column=2, value=v)
            c.alignment = center_align
            current_row += 1
        current_row += 2

        # Vehicle Class Breakdown
        add_header(current_row, "Vehicle Class Breakdown")
        current_row += 1
        add_table_header(current_row, "Vehicle Class", "Count")
        current_row += 1
        for k, v in report_data.get("vehicle_classes", {}).items():
            ws.cell(row=current_row, column=1, value=str(k).title())
            c = ws.cell(row=current_row, column=2, value=v)
            c.alignment = center_align
            current_row += 1

        # Save to BytesIO
        output = io.BytesIO()
        wb.save(output)
        output.seek(0)
        return output
