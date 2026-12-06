import concurrent.futures
import json
import os
from types import SimpleNamespace

import pytest

from src import config
from src.core import classifier, file_watcher


@pytest.fixture
def settings(tmp_path, monkeypatch):
    source = tmp_path / 'source'
    target = tmp_path / 'target'
    source.mkdir()
    target.mkdir()
    cfg = {'source_directory': str(source), 'target_directory': str(target),
           'categories': ['facture', 'autre'], 'other_category_name': 'autre'}
    monkeypatch.setattr(classifier, 'APP_CONFIG', cfg)
    monkeypatch.setattr(classifier.metadata_manager, 'log_classification', lambda *a, **k: None)
    monkeypatch.setattr(classifier, '_get_classification_from_ollama', lambda *a: 'facture')
    return source, target, cfg


def test_config_rejects_traversal_and_nested_target(settings):
    source, target, cfg = settings
    with pytest.raises(ValueError):
        config.validate_config({**cfg, 'categories': ['../escape']})
    with pytest.raises(ValueError):
        config.validate_config({**cfg, 'target_directory': str(source / 'target')})


def test_atomic_config_save(tmp_path, settings, monkeypatch):
    path = tmp_path / 'config.json'
    monkeypatch.setattr(config, 'CONFIG_FILE', str(path))
    config.save_config(settings[2])
    assert config.load_config() == settings[2]
    with pytest.raises(ValueError):
        config.save_config({**settings[2], 'categories': ['../bad']})
    assert json.loads(path.read_text()) == settings[2]


def test_concurrent_same_names_do_not_overwrite(settings, tmp_path):
    source, target, _ = settings
    files = []
    for i in range(8):
        parent = tmp_path / str(i)
        parent.mkdir()
        path = parent / 'same.txt'
        path.write_text(str(i))
        files.append(str(path))
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(classifier.classify_and_move_file, files))
    assert all(r['status'] == 'SUCCESS' for r in results)
    assert sorted(p.read_text() for p in (target / 'facture').iterdir()) == list('01234567')
    assert not any(os.path.exists(p) for p in files)


def test_failure_and_unsupported_leave_source(settings, monkeypatch):
    source, target, _ = settings
    document = source / 'a.txt'
    document.write_text('text')
    monkeypatch.setattr(classifier, '_get_classification_from_ollama', lambda *a: (_ for _ in ()).throw(RuntimeError('offline')))
    assert classifier.classify_and_move_file(str(document))['status'] == 'FAILURE'
    assert document.read_text() == 'text'
    image = source / 'image.jpg'
    image.write_text('image')
    assert classifier.classify_and_move_file(str(image))['status'] == 'SKIPPED'
    assert image.exists()


def test_modified_source_is_not_deleted(settings, monkeypatch):
    source, target, _ = settings
    document = source / 'a.txt'
    document.write_text('before')
    def change(*args):
        document.write_text('after changed')
        return 'facture'
    monkeypatch.setattr(classifier, '_get_classification_from_ollama', change)
    assert classifier.classify_and_move_file(str(document))['status'] == 'FAILURE'
    assert document.read_text() == 'after changed'
    assert not list((target / 'facture').iterdir())


def test_symlink_category_cannot_escape(settings, tmp_path):
    source, target, _ = settings
    (target / 'facture').symlink_to(tmp_path, target_is_directory=True)
    document = source / 'a.txt'
    document.write_text('text')
    assert classifier.classify_and_move_file(str(document))['status'] == 'FAILURE'
    assert document.exists()


def test_moved_event_scheduled(monkeypatch):
    paths = []
    monkeypatch.setattr(file_watcher, '_schedule_processing', paths.append)
    file_watcher.NewFileHandler().on_moved(SimpleNamespace(is_directory=False, dest_path='/tmp/finished.txt'))
    assert paths == ['/tmp/finished.txt']


def test_dry_run_leaves_source(settings):
    source, target, cfg = settings
    cfg['dry_run'] = True
    document = source / 'a.txt'
    document.write_text('text')
    assert classifier.classify_and_move_file(str(document))['status'] == 'SKIPPED'
    assert document.exists()
    assert not list(target.iterdir())


def test_failed_extraction_preserves_file(settings, monkeypatch):
    source, _, _ = settings
    document = source / 'broken.pdf'
    document.write_text('not a PDF')
    assert classifier.classify_and_move_file(str(document))['status'] == 'FAILURE'
    assert document.exists()


def test_celery_tasks_register():
    from celery_config import app
    app.loader.import_default_modules()
    assert 'src.tasks.classify_document' in app.tasks
