"""Optional Celery entry points; the watcher itself uses a local thread pool."""
from celery_config import app
from src.core.classifier import classify_and_move_file


@app.task(name='src.tasks.classify_document')
def classify_document_task(file_path):
    return classify_and_move_file(file_path)


@app.task(name='src.tasks.batch_classify')
def batch_classify_task(file_paths):
    return [classify_document_task.delay(path).id for path in file_paths]
