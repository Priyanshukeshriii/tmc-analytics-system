"""
reports.py — FastAPI endpoints for downloading analytics reports.
"""

import logging
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from database.database import get_db
from reports.report_generator import ReportGenerator

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/csv")
def download_csv_report(
    camera_id: str | None = None, 
    db: Session = Depends(get_db)
):
    """Downloads the TMC analytics report in CSV format."""
    generator = ReportGenerator(db)
    csv_io = generator.generate_csv(camera_id)
    
    logger.info("CSV GENERATED")
    return StreamingResponse(
        csv_io, 
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=tmc_report.csv"}
    )


@router.get("/excel")
def download_excel_report(
    camera_id: str | None = None, 
    db: Session = Depends(get_db)
):
    """Downloads the TMC analytics report as an Excel workbook."""
    generator = ReportGenerator(db)
    excel_io = generator.generate_excel(camera_id)
    
    return StreamingResponse(
        excel_io, 
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=tmc_report.xlsx"}
    )


@router.get("/pdf")
def download_pdf_report(
    camera_id: str | None = None, 
    db: Session = Depends(get_db)
):
    """Downloads the TMC analytics report as a beautifully styled PDF."""
    generator = ReportGenerator(db)
    pdf_io = generator.generate_pdf(camera_id)
    
    return StreamingResponse(
        pdf_io, 
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=tmc_report.pdf"}
    )
