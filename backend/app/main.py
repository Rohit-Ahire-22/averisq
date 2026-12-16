import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.account import router as account_router
from app.api.analytics import router as analytics_router
from app.api.monitors import router as monitor_router
from app.api.auth import router as auth_router
from app.api.health import router as health_router
from app.api.incidents import router as incident_router
from app.api.notifications import router as notification_router
from app.api.oauth import router as oauth_router
from app.api.status_pages import router as status_page_router
from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import add_security_middleware
from app.db.database import SessionLocal
from app.services.monitoring import check_monitor
from app.services.email_notification_provider import EmailNotificationProvider
from app.services.email_providers import (
    EmailConfigurationError,
    GmailSmtpEmailProvider,
    create_email_provider,
)
from app.services.notification_dispatcher import NotificationDispatcher
from app.services.notification_providers import DryRunNotificationProvider
from app.services.notification_websocket import notification_manager
from app.services.result_processing import ResultProcessingWorker
from app.services.retention import RetentionService
from app.services.scheduler import MonitorScheduler

logger = logging.getLogger(__name__)


def _durable_queue_owns_post_check(db, monitor, result) -> None:
    # check_monitor commits the result and its durable work item atomically.
    # ResultProcessingWorker is the single owner of downstream evaluation.
    return None


def create_scheduler() -> MonitorScheduler:
    return MonitorScheduler(
        session_factory=SessionLocal,
        check_function=check_monitor,
        post_check_hook=_durable_queue_owns_post_check,
        poll_interval_seconds=settings.monitor_scheduler_poll_interval_seconds,
        max_concurrent_checks=settings.monitor_scheduler_max_concurrent_checks,
        max_queued_checks=settings.monitor_scheduler_max_queued_checks,
        check_deadline_seconds=settings.monitor_scheduler_check_deadline_seconds,
        claim_lease_seconds=settings.monitor_scheduler_claim_lease_seconds,
    )


def create_result_processing_worker() -> ResultProcessingWorker:
    return ResultProcessingWorker(
        session_factory=SessionLocal,
        poll_interval_seconds=settings.monitor_post_check_poll_interval_seconds,
        batch_size=settings.monitor_post_check_batch_size,
        stale_timeout_seconds=settings.monitor_post_check_processing_timeout_seconds,
        retry_base_seconds=settings.monitor_post_check_retry_base_seconds,
        retry_max_seconds=settings.monitor_post_check_retry_max_seconds,
        notification_provider=settings.notification_provider,
        notification_max_attempts=settings.notification_max_attempts,
    )


def create_notification_dispatcher() -> NotificationDispatcher:
    if settings.notification_provider == "dry-run":
        provider = DryRunNotificationProvider()
    elif settings.notification_provider == "email":
        email_provider = create_email_provider()
        if isinstance(email_provider, GmailSmtpEmailProvider):
            try:
                email_provider.validate_configuration()
            except EmailConfigurationError as exc:
                logger.warning(
                    "Email delivery is enabled but not configured: %s", exc
                )
        provider = EmailNotificationProvider(
            email_provider=email_provider,
            session_factory=SessionLocal,
        )
    else:
        raise ValueError(
            f"Unsupported notification provider: {settings.notification_provider}"
        )

    return NotificationDispatcher(
        session_factory=SessionLocal,
        provider=provider,
        poll_interval_seconds=settings.notification_poll_interval_seconds,
        batch_size=settings.notification_batch_size,
        stale_timeout_seconds=settings.notification_processing_timeout_seconds,
        retry_base_seconds=settings.notification_retry_base_seconds,
        retry_max_seconds=settings.notification_retry_max_seconds,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    logger.info("Averisq application starting")
    notification_manager.bind_loop(asyncio.get_running_loop())

    scheduler: MonitorScheduler | None = None
    result_processing_worker: ResultProcessingWorker | None = None
    notification_dispatcher: NotificationDispatcher | None = None
    retention_service: RetentionService | None = None

    try:
        if settings.monitor_scheduler_enabled:
            scheduler = create_scheduler()
            scheduler.start()
            logger.info("Monitor scheduler started")
        else:
            logger.info("Monitor scheduler disabled by configuration")

        if settings.monitor_post_check_worker_enabled:
            result_processing_worker = create_result_processing_worker()
            result_processing_worker.start()
            logger.info("Post-check result processing worker started")
        else:
            logger.info(
                "Post-check result processing worker disabled by configuration"
            )

        if settings.notification_worker_enabled:
            notification_dispatcher = create_notification_dispatcher()
            notification_dispatcher.start()
            logger.info(
                "Notification dispatcher started using provider %s",
                settings.notification_provider,
            )
        else:
            logger.info("Notification dispatcher disabled by configuration")

        if settings.retention_enabled:
            retention_service = RetentionService(
                session_factory=SessionLocal,
                poll_interval_seconds=settings.retention_poll_interval_seconds,
            )
            retention_service.start()
            logger.info("Retention worker started")
        else:
            logger.info("Retention worker disabled by configuration")

        app.state.scheduler = scheduler
        app.state.result_processing_worker = result_processing_worker
        app.state.notification_dispatcher = notification_dispatcher
        app.state.retention_service = retention_service
        app.state.notification_ws_manager = notification_manager

        yield

    finally:
        await notification_manager.close_all()
        logger.info("Notification WebSocket manager stopped")

        if scheduler is not None:
            # Waiting for running checks is blocking; keep it off the event loop.
            await asyncio.to_thread(scheduler.stop)
            logger.info("Monitor scheduler stopped")

        if result_processing_worker is not None:
            stopped = await asyncio.to_thread(result_processing_worker.stop)
            if stopped:
                logger.info("Post-check result processing worker stopped")
            else:
                logger.warning(
                    "Post-check result processing worker shutdown timed out; "
                    "worker thread is still running"
                )

        if notification_dispatcher is not None:
            await asyncio.to_thread(notification_dispatcher.stop)
            logger.info("Notification dispatcher stopped")

        if retention_service is not None:
            await asyncio.to_thread(retention_service.stop)
            logger.info("Retention worker stopped")

        app.state.scheduler = None
        app.state.result_processing_worker = None
        app.state.notification_dispatcher = None
        app.state.retention_service = None
        app.state.notification_ws_manager = None
        logger.info("Averisq application stopped")


app = FastAPI(
    title="Averisq API",
    description="API Reliability & Observability Platform",
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

register_exception_handlers(app)
add_security_middleware(app)


@app.get("/")
def root():
    return {"message": "Welcome to Averisq"}


app.include_router(health_router)
app.include_router(auth_router)
app.include_router(account_router)
app.include_router(oauth_router)
app.include_router(monitor_router)
app.include_router(analytics_router)
app.include_router(incident_router)
app.include_router(notification_router)
app.include_router(status_page_router)
