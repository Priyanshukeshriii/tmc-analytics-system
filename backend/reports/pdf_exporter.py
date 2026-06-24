"""
pdf_exporter.py — Generates PDF reports using fpdf2.
"""

import io
from typing import Any
from fpdf import FPDF


class PDFExporter:
    """Exports TMC analytical data to PDF format with SCATS movement breakdown."""

    @staticmethod
    def generate(report_data: dict[str, Any]) -> io.BytesIO:
        """
        Takes the aggregated report data and writes it to a PDF in memory.
        """
        pdf = FPDF()
        pdf.add_page()
        pdf.set_auto_page_break(auto=True, margin=15)

        # Title
        pdf.set_font("helvetica", "B", 18)
        pdf.cell(0, 10, "Traffic Turning Movement Count Report", ln=True, align="C")
        pdf.ln(5)

        # Meta
        pdf.set_font("helvetica", "", 12)
        pdf.cell(50, 10, "Date Generated:", border=0)
        pdf.set_font("helvetica", "B", 12)
        pdf.cell(0, 10, report_data.get("generated_at", ""), border=0, ln=True)
        
        pdf.set_font("helvetica", "", 12)
        pdf.cell(50, 10, "Total Vehicles:", border=0)
        pdf.set_font("helvetica", "B", 12)
        pdf.cell(0, 10, str(report_data.get("total_vehicles", 0)), border=0, ln=True)

        pdf.set_font("helvetica", "", 12)
        pdf.cell(50, 10, "Peak Hour:", border=0)
        pdf.set_font("helvetica", "B", 12)
        peak = report_data.get("peak_hour", {})
        peak_text = f"{peak.get('hour', 'N/A')}:00 ({peak.get('count', 0)} vehicles)" if peak else "N/A"
        pdf.cell(0, 10, peak_text, border=0, ln=True)
        pdf.ln(10)

        # Helper for 2-column tables
        def draw_table_2col(title: str, data_dict: dict):
            pdf.set_font("helvetica", "B", 14)
            pdf.cell(0, 10, title, ln=True)
            
            pdf.set_font("helvetica", "B", 12)
            pdf.set_fill_color(200, 220, 255)
            pdf.cell(95, 10, "Category", border=1, fill=True)
            pdf.cell(95, 10, "Count", border=1, ln=True, fill=True, align="C")

            pdf.set_font("helvetica", "", 12)
            for k, v in data_dict.items():
                pdf.cell(95, 10, str(k).title(), border=1)
                pdf.cell(95, 10, str(v), border=1, ln=True, align="C")
            pdf.ln(10)

        # Helper for 3-column SCATS table
        def draw_scats_table(title: str, data_dict: dict):
            pdf.set_font("helvetica", "B", 14)
            pdf.cell(0, 10, title, ln=True)
            
            pdf.set_font("helvetica", "B", 11)
            pdf.set_fill_color(200, 220, 255)
            pdf.cell(70, 10, "Approach", border=1, fill=True)
            pdf.cell(60, 10, "Movement", border=1, fill=True, align="C")
            pdf.cell(60, 10, "Count", border=1, ln=True, fill=True, align="C")

            pdf.set_font("helvetica", "", 11)
            for label, count in sorted(data_dict.items()):
                parts = label.rsplit(" ", 1)
                approach = parts[0] if len(parts) == 2 else label
                movement = parts[1] if len(parts) == 2 else ""
                pdf.cell(70, 10, approach, border=1)
                pdf.cell(60, 10, movement, border=1, align="C")
                pdf.cell(60, 10, str(count), border=1, ln=True, align="C")
            pdf.ln(10)

        # Draw tables
        draw_scats_table(
            "SCATS Turning Movement Counts",
            report_data.get("scats_movements", {})
        )
        draw_table_2col(
            "Entry Direction Summary",
            report_data.get("entry_directions", {})
        )
        draw_table_2col(
            "Exit Direction Summary",
            report_data.get("exit_directions", {})
        )
        draw_table_2col(
            "Vehicle Class Breakdown",
            report_data.get("vehicle_classes", {})
        )

        # Output to BytesIO
        output = io.BytesIO()
        output.write(pdf.output())
        output.seek(0)
        return output
