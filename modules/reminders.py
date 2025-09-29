from __future__ import annotations

import asyncio
from datetime import datetime, time
from typing import List

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from telegram.error import Forbidden

from config import tz, REMINDER_HOURS
from .auth import get_user_ids_by_roles

_scheduler: AsyncIOScheduler | None = None


async def _send_water_reminder(app, chat_ids: List[int]):
    text = "Напоминание: внесите показатели температуры и кислорода по водоёмам (🌊 Контроль воды)."
    for uid in chat_ids:
        try:
            await app.bot.send_message(chat_id=uid, text=text)
        except Forbidden:
            # Пользователь не запускал бота или заблокировал — пропускаем
            continue
        except Exception:
            continue


def setup_reminders(app):
    global _scheduler
    if _scheduler is not None:
        return _scheduler

    _scheduler = AsyncIOScheduler(timezone=tz())

    async def job():
        try:
            ids = get_user_ids_by_roles(["Рыбовод", "Администратор"])
        except Exception:
            ids = []
        await _send_water_reminder(app, ids)

    # Планируем на указанные часы (минуты = 0)
    for h in REMINDER_HOURS:
        _scheduler.add_job(job, CronTrigger(hour=h, minute=0, timezone=tz()))

    _scheduler.start()
    return _scheduler


async def send_water_reminder_now(app):
    try:
        ids = get_user_ids_by_roles(["Рыбовод", "Администратор"])
    except Exception:
        ids = []
    await _send_water_reminder(app, ids)
