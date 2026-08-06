# Celery optionnel : permet d'importer Django depuis Jupyter
# même si celery n'est pas installé dans le kernel Anaconda.
try:
    from .celery import app as celery_app
except ModuleNotFoundError:
    celery_app = None

__all__ = ("celery_app",)