import os
import shutil
from pathlib import Path
import ollama
from pypdf import PdfReader
import docx2txt

# --- CONFIGURATION ---
SOURCE_DIR = "/chemin/vers/ton/apple/drive"  # Dossier rclone
DEST_DIR = "/home/ton-user/Documents/Classes"
ALLOWED_EXTENSIONS = {'.pdf', '.docx', '.txt'}

def extract_text(file_path):
    """Extrait un échantillon de texte selon le type de fichier."""
    ext = Path(file_path).suffix.lower()
    try:
        if ext == '.pdf':
            reader = PdfReader(file_path)
            # On prend les 2 premières pages pour le contexte
            return " ".join([page.extract_text() for page in reader.pages[:2]])
        elif ext == '.docx':
            return docx2txt.process(file_path)[:2000]
        elif ext == '.txt':
            with open(file_path, 'r', encoding='utf-8') as f:
                return f.read(2000)
    except Exception as e:
        print(f"Erreur de lecture {file_path}: {e}")
    return ""

def get_category_from_ai(text):
    """Demande à l'IA une catégorie en un seul mot."""
    if not text.strip():
        return "Inconnu"
    
    prompt = f"""
    Analyse ce texte et donne-moi une catégorie de classement (un seul mot).
    Exemples: Facture, Santé, Travail, Impôts, Contrat, Éducation.
    Réponds uniquement par le mot de la catégorie, en français ou anglais selon le texte.
    
    Texte: {text[:1000]}
    """
    
    response = ollama.generate(model='llama3.2:1b', prompt=prompt)
    return response['response'].strip().replace(".", "").capitalize()

def organize_docs():
    # Créer le dossier de destination si inexistant
    if not os.path.exists(DEST_DIR):
        os.makedirs(DEST_DIR)

    for filename in os.listdir(SOURCE_DIR):
        file_path = os.path.join(SOURCE_DIR, filename)
        
        if os.path.isfile(file_path) and Path(filename).suffix in ALLOWED_EXTENSIONS:
            print(f"Traitement de : {filename}...")
            
            # 1. Extraction
            content = extract_text(file_path)
            
            # 2. Classification
            category = get_category_from_ai(content)
            print(f"-> Catégorie choisie : {category}")
            
            # 3. Création du dossier cible
            target_folder = os.path.join(DEST_DIR, category)
            os.makedirs(target_folder, exist_ok=True)
            
            # 4. Déplacement (avec sécurité si rclone est lent)
            try:
                shutil.move(file_path, os.path.join(target_folder, filename))
                print(f"Succès : {filename} déplacé dans {category}")
            except Exception as e:
                print(f"Erreur lors du déplacement : {e}")

if __name__ == "__main__":
    organize_docs()
