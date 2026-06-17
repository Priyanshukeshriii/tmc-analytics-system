"""
config.py — Detector configuration for the TMC system.

Defines all tunable parameters for the YOLOv11 vehicle detection pipeline.
Uses Pydantic-settings so values can be overridden via environment variables
or a .env file without touching source code.
"""
from pydantic_settings import BaseSettings
from pydantic import Field


class DetectorConfig(BaseSettings):
    """
    Configuration for the YOLOv11-based vehicle detector.

    All fields can be overridden via environment variables with the
    prefix ``TMC_DETECTOR_`` (e.g. ``TMC_DETECTOR_CONFIDENCE=0.6``).
    """

    # ------------------------------------------------------------------ #
    # Model                                                                #
    # ------------------------------------------------------------------ #
    model_path: str = Field(
        default="yolo11n.pt",
        description=(
            "Path to a local YOLO model file, or a Ultralytics hub model name "
            "(e.g. 'yolo11n.pt', 'yolo11s.pt'). "
            "If the file is not found locally, Ultralytics will download it automatically."
        ),
    )

    # ------------------------------------------------------------------ #
    # Detection thresholds                                                 #
    # ------------------------------------------------------------------ #
    confidence_threshold: float = Field(
        default=0.4,
        ge=0.0,
        le=1.0,
        description="Minimum confidence score for a detection to be kept.",
    )
    iou_threshold: float = Field(
        default=0.45,
        ge=0.0,
        le=1.0,
        description="IoU threshold used in non-maximum suppression (NMS).",
    )
    max_detections: int = Field(
        default=300,
        gt=0,
        description="Maximum number of detections returned per frame.",
    )

    # ------------------------------------------------------------------ #
    # Vehicle classes                                                      #
    # ------------------------------------------------------------------ #
    # COCO class IDs for vehicles we care about.
    # 2 = car, 3 = motorcycle, 5 = bus, 7 = truck
    target_class_ids: list[int] = Field(
        default=[2, 3, 5, 7],
        description="COCO class IDs to detect. Default: car, motorcycle, bus, truck.",
    )

    # Human-readable label map (used for annotations and output)
    class_label_map: dict[int, str] = Field(
        default={
            2: "car",
            3: "motorcycle",
            5: "bus",
            7: "truck",
        },
        description="Maps COCO class IDs to TMC vehicle category names.",
    )

    # ------------------------------------------------------------------ #
    # Hardware                                                             #
    # ------------------------------------------------------------------ #
    device: str = Field(
        default="auto",
        description=(
            "'auto' selects CUDA if available, then MPS (Apple Silicon), "
            "then CPU. Pass 'cuda', 'mps', or 'cpu' to force a specific device."
        ),
    )

    # ------------------------------------------------------------------ #
    # Annotation                                                           #
    # ------------------------------------------------------------------ #
    annotation_box_thickness: int = Field(
        default=2,
        ge=1,
        description="Thickness (px) of drawn bounding boxes.",
    )
    annotation_font_scale: float = Field(
        default=0.6,
        description="Font scale for label text overlay.",
    )
    # BGR colour per vehicle class
    annotation_colors: dict[str, tuple[int, int, int]] = Field(
        default={
            "car": (0, 200, 255),        # amber
            "motorcycle": (0, 255, 128), # green
            "bus": (255, 100, 0),        # blue-ish
            "truck": (180, 0, 255),      # purple
            "unknown": (200, 200, 200),  # grey
        },
        description="BGR draw colours per vehicle type for annotation overlays.",
    )

    class Config:
        env_prefix = "TMC_DETECTOR_"
        env_file = ".env"
        case_sensitive = False
