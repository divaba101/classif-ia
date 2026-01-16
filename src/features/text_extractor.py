# src/features/text_extractor.py

import os
import logging
import subprocess
import tempfile
from pathlib import Path

import docx
import openpyxl
import fitz

# --- Fonctions d'extraction de base (inchangées) ---

def _from_pdf(file_path: str) -> str:
    """Extracts all text content from a PDF file."""
    try:
        with fitz.open(file_path) as doc:
            return "".join(page.get_text() for page in doc)
    except Exception as e:
        logging.getLogger(__name__).error(f"Failed to extract text from PDF '{file_path}': {e}")
        return ""

def _from_txt(file_path: str) -> str:
    """Reads content from a plain text file."""
    try:
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            return f.read()
    except Exception as e:
        logging.getLogger(__name__).error(f"Failed to read text from TXT '{file_path}': {e}")
        return ""

def _from_docx(file_path: str) -> str:
    """Extracts text from a DOCX file."""
    try:
        doc = docx.Document(file_path)
        return "\n".join([para.text for para in doc.paragraphs])
    except Exception as e:
        logging.getLogger(__name__).error(f"Failed to extract text from DOCX '{file_path}': {e}")
        return ""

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
        return "\n".join(text_parts)
    except Exception as e:
        logging.getLogger(__name__).error(f"Failed to extract text from XLSX '{file_path}': {e}")
        return ""

# --- NOUVELLE FONCTION DE CONVERSION VIA LIBREOFFICE ---

def _from_libreoffice(file_path: str) -> str:
    """
    Converts a document to PDF using LibreOffice in headless mode, then extracts text from the PDF.
    This is used for legacy formats like .doc and .xls.
    """
    log = logging.getLogger(__name__)
    log.warning(f"Using LibreOffice to convert '{os.path.basename(file_path)}'. This might be slow.")

    # tempfile.TemporaryDirectory() crée un dossier temporaire sécurisé
    # qui sera automatiquement supprimé à la sortie du bloc 'with'.
    with tempfile.TemporaryDirectory() as temp_dir:
        try:
            # Commande pour convertir le fichier en PDF dans le dossier temporaire.
            command = [
                "soffice",
                "--headless",
                "--convert-to", "pdf",
                "--outdir", temp_dir,
                file_path
            ]
            
            # Exécute la commande. Un timeout est une sécurité pour éviter que le processus ne bloque indéfiniment.
            # check=True lèvera une exception si LibreOffice retourne un code d'erreur.
            subprocess.run(command, check=True, timeout=60) # Timeout de 60 secondes

            # Le nom du fichier converti sera le même que l'original, mais avec l'extension .pdf.
            original_filename = Path(file_path).stem
            converted_pdf_path = os.path.join(temp_dir, f"{original_filename}.pdf")

            if os.path.exists(converted_pdf_path):
                log.info("Conversion to PDF successful. Extracting text from the temporary PDF.")
                # On réutilise notre propre extracteur PDF sur le fichier temporaire. C'est de la belle réutilisation de code !
                return _from_pdf(converted_pdf_path)
            else:
                log.error(f"LibreOffice conversion failed: PDF file not found at '{converted_pdf_path}'.")
                return ""

        except FileNotFoundError:
            log.critical("CRITICAL: The 'soffice' command was not found. Is LibreOffice installed and in the system's PATH?")
            return ""
        except subprocess.TimeoutExpired:
            log.error(f"LibreOffice conversion timed out for file '{file_path}'.")
            return ""
        except subprocess.CalledProcessError as e:
            log.error(f"LibreOffice returned an error during conversion of '{file_path}'. Error: {e}")
            return ""
        except Exception as e:
            log.error(f"An unexpected error occurred during LibreOffice conversion of '{file_path}': {e}")
            return ""


# --- DISPATCHER MIS À JOUR ---

def extract_text(file_path: str) -> str:
    """
    Main dispatcher function to extract text from a file based on its extension.
    """
    log = logging.getLogger(__name__)
    _, ext = os.path.splitext(file_path.lower())
    
    log.info(f"Dispatching text extraction for file type '{ext}'.")

    if ext == '.pdf':
        return _from_pdf(file_path)
    if ext == '.txt':
        return _from_txt(file_path)
    if ext == '.docx':
        return _from_docx(file_path)
    if ext == '.xlsx':
        return _from_xlsx(file_path)
    
    # Nouvelle logique pour les anciens formats
    if ext in ['.doc', '.xls']:
        return _from_libreoffice(file_path)
    
    return ""
