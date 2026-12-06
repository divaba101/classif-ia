"""Configuration loading and validation shared by the API and watcher."""
import json
import os
import tempfile
from pathlib import Path

CONFIG_FILE = str(Path(__file__).resolve().parent.parent / 'config.json')


def validate_config(data):
    if not isinstance(data, dict):
        raise ValueError('La configuration doit être un objet JSON.')
    for key in ('source_directory', 'target_directory'):
        if not isinstance(data.get(key), str) or not os.path.isabs(data[key]):
            raise ValueError(f'{key} doit être un chemin absolu.')
    source, target = (os.path.realpath(data[k]) for k in ('source_directory', 'target_directory'))
    if source == target or os.path.commonpath([source, target]) == source:
        raise ValueError('La destination ne doit pas être dans le dossier source.')
    categories = data.get('categories')
    if not isinstance(categories, list) or not categories:
        raise ValueError('Au moins une catégorie est requise.')
    def safe_name(name):
        return (isinstance(name, str) and bool(name.strip()) and name == name.strip()
                and name not in ('.', '..') and '/' not in name and '\\' not in name
                and not os.path.isabs(name) and '\x00' not in name)
    if any(not safe_name(c) for c in categories) or len(set(categories)) != len(categories):
        raise ValueError('Les catégories doivent être des noms de dossiers uniques et sûrs.')
    if not safe_name(data.get('other_category_name')):
        raise ValueError('other_category_name doit être un nom de dossier sûr.')
    if 'dry_run' in data and not isinstance(data['dry_run'], bool):
        raise ValueError('dry_run doit être un booléen.')
    if 'max_file_size_mb' in data and (isinstance(data['max_file_size_mb'], bool) or not isinstance(data['max_file_size_mb'], (int, float)) or data['max_file_size_mb'] <= 0):
        raise ValueError('max_file_size_mb doit être positif.')
    if 'excluded_extensions' in data and (not isinstance(data['excluded_extensions'], list) or any(not isinstance(x, str) for x in data['excluded_extensions'])):
        raise ValueError('excluded_extensions doit être une liste de chaînes.')
    return data


def load_config():
    with open(CONFIG_FILE, encoding='utf-8') as f:
        return validate_config(json.load(f))


def save_config(data):
    validate_config(data)
    directory = os.path.dirname(os.path.abspath(CONFIG_FILE))
    fd, path = tempfile.mkstemp(dir=directory, prefix='.config-', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=4)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())
        os.replace(path, CONFIG_FILE)
    finally:
        if os.path.exists(path):
            os.unlink(path)
