"""Lazy OpenOCRv2 adapter service for scanned PDF pages and images."""

import threading
from dataclasses import dataclass, field
from typing import Any, Protocol

import numpy as np
import pymupdf as fitz


@dataclass(frozen=True)
class OcrPageResult:
    """Controlled result from running OCR on a single page or image."""

    success: bool
    text: str
    confidence: float | None = None
    regions: list[dict[str, Any]] = field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None


class OcrEngineAdapter(Protocol):
    """Minimal adapter interface so the OCR backend can be swapped or mocked."""

    def recognize_rgb(self, rgb_image: np.ndarray) -> dict[str, Any]:
        """Run OCR on an RGB numpy array and return OpenOCRv2-style native dict."""


class OpenOCRv2Adapter:
    """Lazy-loading ONNX/CPU adapter around OpenOCRv2."""

    def __init__(self, *, use_gpu: bool = False) -> None:
        self._use_gpu = use_gpu
        self._engine: Any | None = None
        self._lock = threading.Lock()

    def _get_engine(self) -> Any:
        if self._engine is None:
            with self._lock:
                if self._engine is None:
                    from openocr import OpenOCRv2

                    self._engine = OpenOCRv2(
                        task="ocr",
                        backend="onnx",
                        use_gpu=self._use_gpu,
                        reading_order="layout",
                        auto_download=True,
                        result_format="native",
                    )
        return self._engine

    def recognize_rgb(self, rgb_image: np.ndarray) -> dict[str, Any]:
        """Run OpenOCRv2 on an RGB numpy image."""
        engine = self._get_engine()
        return engine(rgb_image)


_default_adapter: OpenOCRv2Adapter | None = None
_adapter_lock = threading.Lock()


def get_ocr_adapter() -> OpenOCRv2Adapter:
    """Return the shared lazy OpenOCRv2Adapter instance."""
    global _default_adapter
    if _default_adapter is None:
        with _adapter_lock:
            if _default_adapter is None:
                _default_adapter = OpenOCRv2Adapter(use_gpu=False)
    return _default_adapter


def render_pdf_page_to_rgb(page: fitz.Page, dpi: int = 200) -> np.ndarray:
    """Render a PyMuPDF page to an RGB numpy array."""
    pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csRGB, alpha=False)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(
        pix.height, pix.width, pix.n
    )


def _extract_confidence(regions: list[dict[str, Any]]) -> float | None:
    """Compute mean rec_score only if OpenOCRv2 actually returned numeric scores."""
    scores = [
        float(r["rec_score"])
        for r in regions
        if isinstance(r, dict) and isinstance(r.get("rec_score"), (int, float))
    ]
    if not scores:
        return None
    return round(sum(scores) / len(scores), 4)


def extract_text_from_rgb_image(
    rgb_image: np.ndarray,
    *,
    adapter: OcrEngineAdapter | None = None,
) -> OcrPageResult:
    """Extract text in reading order from an RGB image via the OCR adapter."""
    ocr = adapter or get_ocr_adapter()
    try:
        raw = ocr.recognize_rgb(rgb_image)
    except Exception as exc:
        return OcrPageResult(
            success=False,
            text="",
            confidence=None,
            error_code="OCR_ENGINE_ERROR",
            error_message=f"OpenOCRv2 inference failed: {type(exc).__name__}: {exc}",
        )

    lines = raw.get("text") if isinstance(raw, dict) else None
    regions = raw.get("regions") if isinstance(raw, dict) else None

    if not isinstance(lines, list):
        return OcrPageResult(
            success=False,
            text="",
            confidence=None,
            error_code="OCR_INVALID_OUTPUT",
            error_message="OpenOCRv2 returned an unexpected output format.",
        )

    joined = "\n".join(str(line).strip() for line in lines if str(line).strip())
    valid_regions = regions if isinstance(regions, list) else []
    confidence = _extract_confidence(valid_regions)

    return OcrPageResult(
        success=True,
        text=joined,
        confidence=confidence,
        regions=valid_regions,
    )
