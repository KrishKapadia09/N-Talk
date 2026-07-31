"""OCR Service for extracting text from scanned PDFs using Tesseract."""
import logging
import os
from pathlib import Path
from typing import List, Optional, Tuple
import asyncio
from concurrent.futures import ThreadPoolExecutor

try:
    import pytesseract
    from pdf2image import convert_from_path
    from PIL import Image
    TESSERACT_AVAILABLE = True
except ImportError:
    TESSERACT_AVAILABLE = False

logger = logging.getLogger(__name__)


class OCRService:
    """Handle Optical Character Recognition using Tesseract."""
    
    def __init__(self, num_workers: int = 4, tesseract_path: Optional[str] = None):
        """
        Initialize OCR service.
        
        Args:
            num_workers: Number of worker threads for parallel OCR processing
            tesseract_path: Path to tesseract executable (auto-detect if None)
        """
        self.num_workers = num_workers
        self.executor = ThreadPoolExecutor(max_workers=num_workers)
        self.tesseract_path = tesseract_path
        
        # Configure pytesseract with custom path if provided
        if self.tesseract_path and TESSERACT_AVAILABLE:
            pytesseract.pytesseract.tesseract_cmd = self.tesseract_path
            logger.info(f"Tesseract path configured: {self.tesseract_path}")
        
        self.check_tesseract_availability()
    
    @classmethod
    def from_settings(cls, settings):
        """
        Create OCRService instance from application settings.
        
        Args:
            settings: Application settings object with OCR configuration
        
        Returns:
            Configured OCRService instance
        """
        return cls(
            num_workers=getattr(settings, 'OCR_WORKERS', 4),
            tesseract_path=getattr(settings, 'TESSERACT_PATH', None)
        )
    
    @staticmethod
    def check_tesseract_availability():
        """Check if Tesseract is installed and available."""
        if not TESSERACT_AVAILABLE:
            logger.warning("Tesseract dependencies not installed. Install pytesseract, pdf2image, and Pillow")
            return False
        
        try:
            pytesseract.get_tesseract_version()
            logger.info("Tesseract OCR is available and ready")
            return True
        except Exception as e:
            logger.warning(f"Tesseract not found in system PATH: {str(e)}. "
                          "Please install Tesseract: https://github.com/UB-Mannheim/tesseract/wiki")
            return False
    
    @staticmethod
    def extract_text_from_image(image: 'Image.Image', lang: str = "eng") -> Tuple[str, float]:
        """
        Extract text from a single image using OCR.
        
        Args:
            image: PIL Image object
            lang: Tesseract language code (default: "eng" for English)
        
        Returns:
            Tuple of (extracted_text, confidence_score)
        """
        try:
            # Configure Tesseract with better settings for document OCR
            custom_config = r'--oem 3 --psm 6'  # PSM 6: Assume uniform text block
            
            # Extract text and detailed data
            text = pytesseract.image_to_string(image, lang=lang, config=custom_config)
            
            # Get confidence scores
            data = pytesseract.image_to_data(image, lang=lang, output_type=pytesseract.Output.DICT)
            
            # Calculate average confidence (ignore 0 confidence entries)
            confidences = [int(conf) for conf in data['conf'] if int(conf) > 0]
            avg_confidence = sum(confidences) / len(confidences) if confidences else 0
            
            return text, avg_confidence / 100.0  # Normalize to 0-1 range
        except Exception as e:
            logger.error(f"OCR error on image: {str(e)}")
            return "", 0.0
    
    def extract_text_from_pdf_ocr(self, pdf_path: str, lang: str = "eng", dpi: int = 300) -> Tuple[str, dict]:
        """
        Extract text from PDF using OCR (page by page).
        
        Args:
            pdf_path: Path to PDF file
            lang: Tesseract language code
            dpi: DPI for PDF to image conversion (higher = better quality, slower)
        
        Returns:
            Tuple of (extracted_text, metadata)
                - extracted_text: Complete text from all pages
                - metadata: Dict with page count, confidence scores, etc.
        """
        if not TESSERACT_AVAILABLE:
            logger.error("OCR not available - Tesseract dependencies not installed")
            return "", {"error": "Tesseract not installed"}
        
        try:
            logger.info(f"Converting PDF to images: {pdf_path}")
            
            # Convert PDF pages to images
            images = convert_from_path(pdf_path, dpi=dpi)
            logger.info(f"Converted {len(images)} pages to images")
            
            all_text = []
            confidences = []
            errors = []
            
            for page_num, image in enumerate(images, 1):
                try:
                    logger.info(f"Processing page {page_num}/{len(images)} with OCR")
                    
                    text, confidence = self.extract_text_from_image(image, lang=lang)
                    
                    if text.strip():
                        all_text.append(f"\n[OCR PAGE {page_num}]\n{text}")
                        confidences.append(confidence)
                        logger.info(f"Page {page_num}: extracted {len(text)} chars, confidence: {confidence:.2%}")
                    else:
                        logger.warning(f"Page {page_num}: No text extracted")
                        errors.append(f"Page {page_num}: No text detected")
                
                except Exception as e:
                    logger.error(f"Error processing page {page_num}: {str(e)}")
                    errors.append(f"Page {page_num}: {str(e)}")
            
            extracted_text = "\n".join(all_text)
            
            metadata = {
                "page_count": len(images),
                "error_count": len(errors),
                "errors": errors,
                "average_confidence": sum(confidences) / len(confidences) if confidences else 0,
                "confidence_scores": confidences,
                "total_chars": len(extracted_text)
            }
            
            logger.info(f"OCR completed: {len(images)} pages, {len(extracted_text)} chars, "
                       f"{metadata['average_confidence']:.2%} avg confidence")
            
            return extracted_text, metadata
        
        except Exception as e:
            logger.error(f"PDF OCR extraction error: {str(e)}")
            return "", {"error": str(e)}
    
    async def extract_text_from_pdf_ocr_async(self, pdf_path: str, lang: str = "eng", 
                                             dpi: int = 300) -> Tuple[str, dict]:
        """
        Async wrapper for PDF OCR extraction.
        
        Args:
            pdf_path: Path to PDF file
            lang: Tesseract language code
            dpi: DPI for conversion
        
        Returns:
            Tuple of (extracted_text, metadata)
        """
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            self.executor,
            self.extract_text_from_pdf_ocr,
            pdf_path,
            lang,
            dpi
        )
    
    @staticmethod
    def extract_text_from_image_async_wrap(image: 'Image.Image', lang: str = "eng"):
        """Wrapper for async execution of single image OCR."""
        return OCRService.extract_text_from_image(image, lang)
    
    async def extract_text_from_images_async(self, images: List['Image.Image'], 
                                            lang: str = "eng") -> List[Tuple[str, float]]:
        """
        Extract text from multiple images concurrently.
        
        Args:
            images: List of PIL Image objects
            lang: Tesseract language code
        
        Returns:
            List of tuples (text, confidence)
        """
        loop = asyncio.get_event_loop()
        tasks = [
            loop.run_in_executor(
                self.executor,
                self.extract_text_from_image_async_wrap,
                img,
                lang
            )
            for img in images
        ]
        return await asyncio.gather(*tasks)
    
    def cleanup(self):
        """Cleanup executor resources."""
        self.executor.shutdown(wait=True)
        logger.info("OCR service executor cleaned up")


class HybridDocumentExtractor:
    """
    Combines traditional text extraction with OCR for robust document processing.
    Tries standard extraction first, then supplements with OCR for better results.
    """

    def __init__(self, tesseract_path: Optional[str] = None, ocr_service: Optional['OCRService'] = None):
        """
        Initialize hybrid extractor.

        Args:
            tesseract_path: Optional path to tesseract executable
            ocr_service: Optional pre-existing OCRService singleton (preferred)
        """
        if ocr_service:
            self.ocr_service = ocr_service
            self._owns_ocr_service = False  # Don't cleanup — we don't own it
        elif TESSERACT_AVAILABLE:
            self.ocr_service = OCRService(tesseract_path=tesseract_path)
            self._owns_ocr_service = True  # We created it, so we own cleanup
        else:
            self.ocr_service = None
            self._owns_ocr_service = False
    
    @classmethod
    def from_settings(cls, settings, ocr_service: Optional['OCRService'] = None):
        """
        Create HybridDocumentExtractor from application settings.

        Args:
            settings: Application settings object with OCR configuration
            ocr_service: Optional pre-existing OCRService singleton

        Returns:
            Configured HybridDocumentExtractor instance
        """
        return cls(
            tesseract_path=getattr(settings, 'TESSERACT_PATH', None),
            ocr_service=ocr_service,
        )
    
    async def extract_with_hybrid_approach(self, file_path: str, 
                                          standard_text: str = "",
                                          use_ocr: bool = True,
                                          ocr_lang: str = "eng") -> dict:
        """
        Extract text using hybrid approach: standard extraction + OCR supplement.
        
        Args:
            file_path: Path to PDF file
            standard_text: Pre-extracted text from standard methods
            use_ocr: Whether to use OCR if available
            ocr_lang: Language for OCR
        
        Returns:
            Dict with:
                - text: Combined text from both methods
                - extraction_method: "standard" | "ocr" | "hybrid"
                - standard_chars: Character count from standard extraction
                - ocr_chars: Character count from OCR
                - ocr_metadata: Metadata from OCR if used
                - merged: Whether texts were merged
        """
        result = {
            "text": standard_text,
            "extraction_method": "standard",
            "standard_chars": len(standard_text),
            "ocr_chars": 0,
            "ocr_metadata": None,
            "merged": False
        }
        
        # If standard extraction got good results, return it
        if len(standard_text.strip()) > 100:
            logger.info(f"Standard extraction successful: {len(standard_text)} chars")
            return result
        
        # Try OCR as fallback or supplement
        if use_ocr and self.ocr_service:
            try:
                logger.info("Standard extraction insufficient, attempting OCR...")
                ocr_text, ocr_metadata = await self.ocr_service.extract_text_from_pdf_ocr_async(
                    file_path,
                    lang=ocr_lang
                )
                
                result["ocr_chars"] = len(ocr_text)
                result["ocr_metadata"] = ocr_metadata
                
                if ocr_text.strip():
                    if standard_text.strip():
                        # Merge both results
                        result["text"] = f"{standard_text}\n\n[OCR SUPPLEMENT]\n{ocr_text}"
                        result["extraction_method"] = "hybrid"
                        result["merged"] = True
                        logger.info(f"Hybrid extraction: {len(standard_text)} (standard) + "
                                   f"{len(ocr_text)} (OCR) chars")
                    else:
                        # Use OCR only
                        result["text"] = ocr_text
                        result["extraction_method"] = "ocr"
                        logger.info(f"OCR-only extraction: {len(ocr_text)} chars")
                else:
                    logger.warning("OCR extraction returned no text")
            
            except Exception as e:
                logger.error(f"OCR extraction failed: {str(e)}. Using standard extraction.")
                # Already have standard_text in result
        
        return result
    
    def cleanup(self):
        """Cleanup resources (only if we own the OCR service)."""
        if self.ocr_service and self._owns_ocr_service:
            self.ocr_service.cleanup()
