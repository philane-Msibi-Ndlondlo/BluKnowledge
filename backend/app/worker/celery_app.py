import os

from celery import Celery


redis_url = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")
celery_app = Celery(
    "bluknowledge",
    broker=os.getenv("CELERY_BROKER_URL", redis_url),
    backend=os.getenv("CELERY_RESULT_BACKEND", redis_url.rsplit("/", 1)[0] + "/1"),
    include=["app.worker.tasks"],
)
celery_app.conf.update(
    task_default_queue="documents",
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    task_acks_on_failure_or_timeout=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    worker_disable_prefetch=True,
    worker_concurrency=int(os.getenv("CELERY_WORKER_CONCURRENCY", "2")),
    worker_max_tasks_per_child=int(os.getenv("CELERY_MAX_TASKS_PER_CHILD", "20")),
    worker_max_memory_per_child=int(os.getenv("CELERY_MAX_MEMORY_KB", "1048576")),
    task_soft_time_limit=int(os.getenv("CELERY_TASK_SOFT_TIME_LIMIT", "840")),
    task_time_limit=int(os.getenv("CELERY_TASK_TIME_LIMIT", "900")),
    worker_soft_shutdown_timeout=float(os.getenv("CELERY_SOFT_SHUTDOWN_SECONDS", "30")),
    worker_enable_soft_shutdown_on_idle=True,
    broker_connection_retry_on_startup=True,
    broker_connection_max_retries=10,
    broker_transport_options={
        "visibility_timeout": int(os.getenv("CELERY_VISIBILITY_TIMEOUT", "1800")),
        "max_retries": 5,
    },
    result_expires=int(os.getenv("CELERY_RESULT_EXPIRES_SECONDS", "3600")),
)
