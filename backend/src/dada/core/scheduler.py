from apscheduler.schedulers.asyncio import AsyncIOScheduler


def make_scheduler() -> AsyncIOScheduler:
    """Un planificador per aplicació (s'enllaça al bucle d'esdeveniments en què s'arrenca)."""
    return AsyncIOScheduler(timezone="UTC")
