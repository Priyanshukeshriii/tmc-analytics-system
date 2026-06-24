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
    Uses SCATS-style movement classification (bound_direction + movement).
    """

    def __init__(self, db: Session):
        self.engine = AggregationEngine(db)

    def _get_report_data(self, camera_id: str | None = None) -> dict[str, Any]:
        """Fetches and structures all necessary metrics for the report."""
        # SCATS-style: bound_direction + movement (e.g., "Southbound Left")
        scats_movements = self.engine.get_scats_movement_distribution(camera_id)
        vehicles = self.engine.get_distribution("vehicle_group", camera_id)
        peak_hour = self.engine.get_peak_hour(camera_id)
        
        # Also get per-approach and per-movement breakdowns
        bound_directions = self.engine.get_distribution("bound_direction", camera_id)
        movements = self.engine.get_distribution("movement", camera_id)
        entry_directions = self.engine.get_distribution("entry_direction", camera_id)
        exit_directions = self.engine.get_distribution("exit_direction", camera_id)
        
        total_vehicles = sum(scats_movements.values()) if scats_movements else sum(movements.values())

        return {
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "total_vehicles": total_vehicles,
            "peak_hour": peak_hour,
            "scats_movements": scats_movements,      # "Southbound Left": 5
            "bound_directions": bound_directions,     # "Southbound": 12
            "movements": movements,                   # "Left": 8
            "entry_directions": entry_directions,     # "South": 10
            "exit_directions": exit_directions,       # "North": 10
            "vehicle_classes": vehicles,
            # Backward compat key
            "directions": scats_movements,
        }

    def generate_csv(self, camera_id: str | None = None) -> io.StringIO:
        """Generates a CSV representation of the SCATS turning movement count report."""
        data = self._get_report_data(camera_id)
        
        output = io.StringIO()
        writer = csv.writer(output)
        
        writer.writerow(["Report Generated At", data["generated_at"]])
        writer.writerow(["Total Vehicles", data["total_vehicles"]])
        peak = data["peak_hour"]
        writer.writerow(["Peak Hour", f"{peak['hour']}:00" if peak else "N/A"])
        writer.writerow([])
        
        # SCATS Movement Summary
        writer.writerow(["=== SCATS Turning Movement Counts ==="])
        writer.writerow(["Approach", "Movement", "Count"])
        for label, count in sorted(data["scats_movements"].items()):
            parts = label.rsplit(" ", 1)
            approach = parts[0] if len(parts) == 2 else label
            movement = parts[1] if len(parts) == 2 else ""
            writer.writerow([approach, movement, count])
        writer.writerow([])
        
        # Entry/Exit Direction Summary
        writer.writerow(["=== Entry Direction Summary ==="])
        writer.writerow(["Entry Direction", "Count"])
        for k, v in sorted(data["entry_directions"].items()):
            writer.writerow([k, v])
        writer.writerow([])
        
        writer.writerow(["=== Exit Direction Summary ==="])
        writer.writerow(["Exit Direction", "Count"])
        for k, v in sorted(data["exit_directions"].items()):
            writer.writerow([k, v])
        writer.writerow([])
        
        # Vehicle Class Breakdown
        writer.writerow(["=== Vehicle Class Breakdown ==="])
        writer.writerow(["Vehicle Class", "Count"])
        for k, v in data["vehicle_classes"].items():
            writer.writerow([k, v])
            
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
