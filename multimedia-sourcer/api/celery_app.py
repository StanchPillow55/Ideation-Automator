import os

from celery import Celery

redis = os.getenv("REDIS_URL", "redis://redis:6379/0")
# `include` makes the worker import tasks.py; without it run_pipeline is never registered.
# The queue name must match the worker's `-Q default` in docker-compose.yml.
celery = Celery("multimedia_sourcer", broker=redis, backend=redis, include=["tasks"])
celery.conf.result_expires = 3600
celery.conf.task_default_queue = "default"
celery.conf.task_always_eager = os.getenv("CELERY_EAGER") == "1"
