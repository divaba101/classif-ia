# src/features/text_extractor.py

import os
import logging
import subprocess
import tempfile
from pathlib import Path
import threading

import docx
import openpyxl
import fitz

# Verrou pour s'assurer qu'une seule conversion LibreOffice s'exécute à la fois.
_libreoffice_lock = threading.Lock()

def _from_pdf(file_path: str) -> str:
    """Extracts all text content from a PDF file."""
    try:
        with fitz.open(file_path) as doc:
            return "".join(page.get_text() for page in doc)
    except Exception as e:
        logging.getLogger(__name__).error(f"Failed to extract text from PDF '{file_path}': {e}")
        raise RuntimeError(f"Text extraction failed for {file_path}") from e

def _from_txt(file_path: str) -> str:
    """Reads content from a plain text file."""
    try:
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            return f.read()
    except Exception as e:
        logging.getLogger(__name__).error(f"Failed to read text from TXT '{file_path}': {e}")
        raise RuntimeError(f"Text extraction failed for {file_path}") from e

def _from_docx(file_path: str) -> str:
    """Extracts text from a DOCX file."""
    try:
        doc = docx.Document(file_path)
        return "\n".join([para.text for para in doc.paragraphs])
    except Exception as e:
        logging.getLogger(__name__).error(f"Failed to extract text from DOCX '{file_path}': {e}")
        raise RuntimeError(f"Text extraction failed for {file_path}") from e

def _from_xlsx(file_path: str) -> str:
    """Extracts text from all cells in an XLSX file."""
    try:
        workbook = openpyxl.load_workbook(file_path, read_only=True)
        text_parts = []
        for sheet in workbook.worksheets:
            for row in sheet.iter_rows():
                for cell in row:
                    if cell.value:
                        text_parts.append(str(cell.value))
        workbook.close()
        return "\n".join(text_parts)
    except Exception as e:
        logging.getLogger(__name__).error(f"Failed to extract text from XLSX '{file_path}': {e}")
        raise RuntimeError(f"Text extraction failed for {file_path}") from e

def _from_libreoffice(file_path: str) -> str:
    """
    Converts a document to PDF using LibreOffice and extracts text.
    This function is thread-safe thanks to a lock.
    """
    log = logging.getLogger(__name__)
    
    with _libreoffice_lock:
        log.warning(f"Thread {threading.get_ident()}: Acquired LibreOffice lock for '{os.path.basename(file_path)}'. Starting conversion...")
        
        # S'assure que le répertoire temporaire sur le disque local existe
        custom_temp_dir_base = os.path.join(Path.home(), "tmp_classif_ia")
        os.makedirs(custom_temp_dir_base, exist_ok=True)

        with tempfile.TemporaryDirectory(dir=custom_temp_dir_base) as temp_dir:
            try:
                command = ["soffice", "--headless", "--convert-to", "pdf", "--outdir", temp_dir, file_path]
                subprocess.run(command, check=True, timeout=60)
                
                original_filename = Path(file_path).stem
                converted_pdf_path = os.path.join(temp_dir, f"{original_filename}.pdf")

                if os.path.exists(converted_pdf_path):
                    log.info("Conversion to PDF successful. Extracting text.")
                    return _from_pdf(converted_pdf_path)
                else:
                    log.error(f"LibreOffice conversion failed: PDF file not found.")
                    raise RuntimeError("LibreOffice did not produce a PDF")
            except Exception as e:
                log.error(f"An error occurred during LibreOffice conversion of '{file_path}': {e}", exc_info=True)
                raise RuntimeError(f"LibreOffice conversion failed for {file_path}") from e

def extract_text(file_path: str) -> str:
    """
    Main dispatcher function to extract text from a file based on its extension.
    """
    log = logging.getLogger(__name__)
    _, ext = os.path.splitext(file_path.lower())
    log.info(f"Dispatching text extraction for file type '{ext}'.")

    if ext == '.pdf': return _from_pdf(file_path)
    if ext == '.txt': return _from_txt(file_path)
    if ext == '.docx': return _from_docx(file_path)
    if ext == '.xlsx': return _from_xlsx(file_path)
    if ext in ['.doc', '.xls']: return _from_libreoffice(file_path)
    
    return ""
