from PIL import Image
from PIL.ExifTags import TAGS

def extract_metadata_from_image(image_path: str) -> dict:
    """
    Extrait les métadonnées EXIF d'une image.
    Pour la V1, c'est un placeholder. La V2 utilisera un modèle de vision.
    """
    try:
        image = Image.open(image_path)
        exif_data = {}
        info = image._getexif()
        if info:
            for tag, value in info.items():
                decoded = TAGS.get(tag, tag)
                exif_data[decoded] = value
        return exif_data
    except Exception as e:
        print(f"Impossible d'extraire les métadonnées de {image_path}: {e}")
        return {}

