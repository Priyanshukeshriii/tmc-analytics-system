"""
report_generator.py — Core reporting facade generating aggregated datasets.
"""

from __future__ import annotations

import io
import csv
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from analytics.aggregation_engine import AggregationEngine
from reports.excel_exporter import ExcelExporter
from reports.pdf_exporter import PDFExporter


class ReportGenerator:
    """
    Retrieves global analytics and bridges them into CSV, Excel, or PDF formats.
    """

    def __init__(self, db: Session):
        self.engine = AggregationEngine(db)

    def _get_report_data(self, camera_id: str | None = None) -> dict[str, Any]:
        """Fetches and structures all necessary metrics for the report."""
        directions = self.engine.get_distribution("movement", camera_id)
        vehicles = self.engine.get_distribution("vehicle_group", camera_id)
        peak_hour = self.engine.get_peak_hour(camera_id)
        
        total_vehicles = sum(directions.values())

        return {
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "total_vehicles": total_vehicles,
            "peak_hour": peak_hour,
            "directions": directions,
            "vehicle_classes": vehicles
        }

    def generate_csv(self, camera_id: str | None = None) -> io.StringIO:
        """Generates a simple CSV representation of the report."""
        data = self._get_report_data(camera_id)
        
        output = io.StringIO()
        writer = csv.writer(output)
        
        writer.writerow(["Report Generated At", data["generated_at"]])
        writer.writerow(["Total Vehicles", data["total_vehicles"]])
        peak = data["peak_hour"]
        writer.writerow(["Peak Hour", f"{peak['hour']}:00" if peak else "N/A"])
        writer.writerow([])
        
        writer.writerow(["Category Type", "Category", "Count"])
        for k, v in data["directions"].items():
            writer.writerow(["Direction", k, v])
            
        for k, v in data["vehicle_classes"].items():
            writer.writerow(["Vehicle Class", k, v])
            
        output.seek(0)
        return output

    def generate_excel(self, camera_id: str | None = None) -> io.BytesIO:
        """Delegates Excel generation to openpyxl."""
        data = self._get_report_data(camera_id)
        return ExcelExporter.generate(data)

    def generate_pdf(self, camera_id: str | None = None) -> io.BytesIO:
        """Delegates PDF generation to fpdf2."""
        data = self._get_report_data(camera_id)
        return PDFExporter.generate(data)
