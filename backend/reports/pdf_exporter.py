"""
pdf_exporter.py — Generates PDF reports using fpdf2.
"""

import io
from typing import Any
from fpdf import FPDF


class PDFExporter:
    """Exports TMC analytical data to PDF format."""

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

        # Helper for tables
        def draw_table(title: str, data_dict: dict):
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

        # Draw tables
        draw_table("Direction Counts", report_data.get("directions", {}))
        draw_table("Vehicle Class Breakdown", report_data.get("vehicle_classes", {}))

        # Output to BytesIO
        output = io.BytesIO()
        output.write(pdf.output())
        output.seek(0)
        return output
