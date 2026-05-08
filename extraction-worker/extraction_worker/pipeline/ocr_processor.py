"""OcrProcessor — OpenCV preprocessing + subprocess Tesseract (DP-U2-OCR-01, BR-U2-OCR-01..05)."""
from __future__ import annotations

import asyncio
import dataclasses
import io
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import structlog

log = structlog.get_logger(__name__)

_TESSERACT_CMD = "tesseract"
_PAGE_SEPARATOR = "\n--- PAGE {n} ---\n"
_MIN_CONFIDENCE = 0.05


class OcrFailure(Exception):
    pass


class OcrTimeoutError(OcrFailure):
    pass


@dataclasses.dataclass
class OcrResult:
    text: str
    page_confidences: list[float]
    overall_confidence: float
    pages_processed: int
    was_capped: bool


_STUB_RESULT = OcrResult(
    text=(
        "Nonna's Tomato Sauce\nIngredients:\n2 cans San Marzano tomatoes\n"
        "1 onion, halved\n4 tbsp butter\nMethod:\nCombine in a pot. Simmer 45 min. Remove onion."
    ),
    page_confidences=[0.95],
    overall_confidence=0.95,
    pages_processed=1,
    was_capped=False,
)


def _preprocess_image(image_bytes: bytes) -> bytes:
    """Greyscale → Otsu binarise → deskew → despeckle → CLAHE (BR-U2-OCR-01)."""
    import cv2
    import numpy as np

    buf = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    grey = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    _, binary = cv2.threshold(grey, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    # deskew via moments
    coords = np.column_stack(np.where(binary < 128))
    if coords.size:
        angle = cv2.minAreaRect(coords)[-1]
        angle = -(90 + angle) if angle < -45 else -angle
        (h, w) = binary.shape
        M = cv2.getRotationMatrix2D((w // 2, h // 2), angle, 1.0)
        binary = cv2.warpAffine(
            binary, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
        )

    # despeckle
    binary = cv2.medianBlur(binary, 3)

    # CLAHE on grey (applied to original grey for better contrast)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(grey)
    _, final = cv2.threshold(enhanced, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    success, encoded = cv2.imencode(".png", final)
    if not success:
        raise OcrFailure("Failed to encode preprocessed image")
    return encoded.tobytes()


def _pdf_to_images(path: str, max_pages: int) -> list[bytes]:
    from pdf2image import convert_from_path

    pil_images = convert_from_path(path, dpi=300, last_page=max_pages)
    result = []
    for img in pil_images:
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        result.append(buf.getvalue())
    return result


class OcrProcessor:
    def __init__(
        self,
        executor: ThreadPoolExecutor,
        model_mode: str,
        max_pdf_pages: int,
        ocr_timeout_seconds: float,
    ) -> None:
        self._executor = executor
        self._model_mode = model_mode
        self._max_pdf_pages = max_pdf_pages
        self._timeout = ocr_timeout_seconds

    async def process(self, scan_path: Path, mime_type: str) -> OcrResult:
        """Load scan, preprocess, run OCR. Returns OcrResult.

        In stub mode: validates the path exists, then returns fixed fixture.
        """
        if not scan_path.exists():
            raise OcrFailure(f"Scan file not found: {scan_path}")

        if self._model_mode == "stub":
            return _STUB_RESULT

        loop = asyncio.get_running_loop()

        if mime_type == "application/pdf":
            raw_pages = await loop.run_in_executor(
                self._executor, _pdf_to_images, str(scan_path), self._max_pdf_pages
            )
            was_capped = False
            # We already capped via last_page= in _pdf_to_images;
            # re-check total page count for the warning
            from pdf2image.exceptions import PDFInfoNotInstalledError
            try:
                from pdf2image import pdfinfo_from_path
                info = pdfinfo_from_path(str(scan_path))
                total = info.get("Pages", len(raw_pages))
                if int(total) > self._max_pdf_pages:
                    was_capped = True
                    log.warning(
                        "pdf_page_cap_applied",
                        scan_path=str(scan_path),
                        total_pages=total,
                        cap=self._max_pdf_pages,
                    )
            except (PDFInfoNotInstalledError, Exception):
                was_capped = len(raw_pages) == self._max_pdf_pages
        else:
            raw_pages = [scan_path.read_bytes()]
            was_capped = False

        preprocessed: list[bytes] = []
        for page_bytes in raw_pages:
            pp = await loop.run_in_executor(self._executor, _preprocess_image, page_bytes)
            preprocessed.append(pp)

        return await self._run_tesseract_all_pages(preprocessed, was_capped)

    async def _run_tesseract_all_pages(
        self, pages: list[bytes], was_capped: bool
    ) -> OcrResult:
        texts: list[str] = []
        confidences: list[float] = []

        deadline = asyncio.get_event_loop().time() + self._timeout

        for i, page_bytes in enumerate(pages):
            remaining = deadline - asyncio.get_event_loop().time()
            if remaining <= 0:
                raise OcrTimeoutError("OCR exceeded OCR_TIMEOUT_SECONDS across all pages")

            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                tmp.write(page_bytes)
                tmp_path = tmp.name

            text, conf = await asyncio.wait_for(
                self._tesseract_page(tmp_path),
                timeout=remaining,
            )
            texts.append(text)
            confidences.append(conf)

        if not any(t.strip() for t in texts):
            raise OcrFailure("Tesseract returned empty text for all pages")

        mean_conf = sum(confidences) / len(confidences) if confidences else 0.0
        if mean_conf < _MIN_CONFIDENCE:
            raise OcrFailure(
                f"Overall OCR confidence {mean_conf:.3f} is below minimum {_MIN_CONFIDENCE}"
            )

        full_text = _PAGE_SEPARATOR.format(n=1).join(
            f"{_PAGE_SEPARATOR.format(n=i+1)}{t}" if i > 0 else t
            for i, t in enumerate(texts)
        )

        return OcrResult(
            text=full_text,
            page_confidences=confidences,
            overall_confidence=mean_conf,
            pages_processed=len(pages),
            was_capped=was_capped,
        )

    @staticmethod
    async def _tesseract_page(image_path: str) -> tuple[str, float]:
        """Run Tesseract as subprocess; return (text, confidence 0..1)."""
        proc = await asyncio.create_subprocess_exec(
            _TESSERACT_CMD, image_path, "stdout",
            "--oem", "1",
            "--psm", "6",
            "-l", "eng+ita",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        if proc.returncode != 0:
            raise OcrFailure(stderr.decode(errors="replace"))
        text = stdout.decode(errors="replace")

        # Second pass for confidence (tsv output)
        proc2 = await asyncio.create_subprocess_exec(
            _TESSERACT_CMD, image_path, "stdout",
            "--oem", "1",
            "--psm", "6",
            "-l", "eng+ita",
            "tsv",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        tsv_out, _ = await proc2.communicate()
        conf = _parse_tsv_confidence(tsv_out.decode(errors="replace"))
        return text, conf


def _parse_tsv_confidence(tsv: str) -> float:
    """Extract mean word confidence from Tesseract TSV output (0.0–1.0)."""
    confs = []
    for line in tsv.splitlines()[1:]:  # skip header
        parts = line.split("\t")
        if len(parts) >= 12:
            try:
                val = float(parts[10])
                if val >= 0:
                    confs.append(val / 100.0)
            except ValueError:
                pass
    return sum(confs) / len(confs) if confs else 0.0
