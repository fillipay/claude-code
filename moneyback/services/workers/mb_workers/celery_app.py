from __future__ import annotations

from celery import Celery
from celery.schedules import crontab
from mb_core.config import get_settings

settings = get_settings()

app = Celery("moneyback", broker=settings.redis_url, backend=settings.redis_url, include=["mb_workers.tasks"])
app.conf.update(
    task_always_eager=settings.celery_eager,
    task_eager_propagates=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_routes={"mb_workers.tasks.ingest_source_file": {"queue": "ingest"}},
    task_default_queue="default",
    timezone="UTC",
    beat_schedule={
        "dispatch-notifications": {"task": "mb_workers.tasks.dispatch_notifications", "schedule": 30.0},
        "claim-reminders": {"task": "mb_workers.tasks.claim_reminder_sweep", "schedule": crontab(minute=5)},
        "close-settlements": {
            "task": "mb_workers.tasks.close_settlements",
            "schedule": crontab(minute="*/15"),
        },
        "settlement-deadlines": {
            "task": "mb_workers.tasks.settlement_deadline_sweep",
            "schedule": crontab(minute=10, hour=13),
        },
        "purge-proofs": {"task": "mb_workers.tasks.purge_old_proofs", "schedule": crontab(minute=20, hour=4)},
        "drop-prev-partitions": {
            "task": "mb_workers.tasks.drop_old_prev_partitions",
            "schedule": crontab(minute=30, hour=4),
        },
    },
)
