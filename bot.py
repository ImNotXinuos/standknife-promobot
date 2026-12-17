import asyncio
import json
import logging
import os
import re
from typing import Any

import aiohttp
import asyncpg
from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.types import Message

TOKEN = os.environ["BOT_TOKEN"]
DATABASE_URL = os.environ["DATABASE_URL"]
PROMO_PAGE = "https://standknife.org/promo"
CHECK_INTERVAL = max(60, int(os.getenv("CHECK_INTERVAL_SECONDS", "300")))

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("standknife-promo")
bot = Bot(TOKEN)
dp = Dispatcher()
db: asyncpg.Pool | None = None


async def init_storage() -> None:
    global db
    db = await asyncpg.create_pool(
        DATABASE_URL,
        min_size=1,
        max_size=3,
        command_timeout=20,
        ssl="require",
    )
    async with db.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS bot_users (
                telegram_id BIGINT PRIMARY KEY,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS promo_state (
                state_key TEXT PRIMARY KEY,
                state_value TEXT NOT NULL,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
    log.info("Persistent PostgreSQL storage is ready")


async def get_saved_codes() -> dict[str, str]:
    assert db is not None
    async with db.acquire() as conn:
        value = await conn.fetchval(
            "SELECT state_value FROM promo_state WHERE state_key = 'codes'"
        )
    if not value:
        return {}
    try:
        parsed = json.loads(value)
        return parsed if isinstance(parsed, dict) else {}
    except (TypeError, json.JSONDecodeError):
        log.exception("Saved promo state is invalid")
        return {}


async def save_codes(codes: dict[str, str]) -> None:
    assert db is not None
    async with db.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO promo_state (state_key, state_value, updated_at)
            VALUES ('codes', $1, NOW())
            ON CONFLICT (state_key)
            DO UPDATE SET state_value = EXCLUDED.state_value, updated_at = NOW()
            """,
            json.dumps(codes, ensure_ascii=False),
        )


async def read_codes() -> dict[str, str]:
    timeout = aiohttp.ClientTimeout(total=20)
    headers = {"User-Agent": "Mozilla/5.0 (compatible; StandKnifePromoBot/1.0)"}
    async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
        async with session.get(PROMO_PAGE) as response:
            response.raise_for_status()
            page = await response.text()

    case = re.search(r"CASE_[A-Za-z0-9]+", page)
    item = re.search(r"TIME_[A-Za-z0-9]+", page)
    if not case or not item:
        raise RuntimeError(
            "Promo codes not found in page (page layout or access challenge may have changed)"
        )
    return {"case": case.group(0), "item": item.group(0)}


def format_message(codes: dict[str, str], title: str) -> str:
    lines = [title, ""]
    if codes.get("case"):
        lines.append(f"🎁 Промокод на игровой кейс: <code>{codes['case']}</code>")
    if codes.get("item"):
        lines.append(f"⏳ Промокод на предмет на 24 часа: <code>{codes['item']}</code>")
    lines.extend(["", f"Источник: {PROMO_PAGE}"])
    return "\n".join(lines)


async def send_to_users(message_text: str) -> None:
    assert db is not None
    async with db.acquire() as conn:
        rows = await conn.fetch("SELECT telegram_id FROM bot_users ORDER BY created_at")
    for row in rows:
        user_id = row["telegram_id"]
        try:
            await bot.send_message(
                user_id,
                message_text,
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
            )
        except Exception as exc:
            log.warning("Delivery to %s failed: %s", user_id, exc)
        await asyncio.sleep(0.05)


@dp.message(CommandStart())
async def start(message: Message):
    assert db is not None
    user_id = message.from_user.id
    async with db.acquire() as conn:
        await conn.execute(
            "INSERT INTO bot_users (telegram_id) VALUES ($1) ON CONFLICT DO NOTHING",
            user_id,
        )
    try:
        codes = await read_codes()
        await message.answer(
            format_message(codes, "Актуальные промокоды StandKnife:"),
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
    except Exception:
        log.exception("Initial promo lookup failed")
        saved = await get_saved_codes()
        if saved:
            await message.answer(
                format_message(saved, "Последние сохранённые промокоды:"),
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
            )
        else:
            await message.answer("Пока не удалось получить промокоды. Бот продолжит проверки.")


async def monitor():
    while True:
        try:
            current = await read_codes()
            previous = await get_saved_codes()
            if current != previous:
                await save_codes(current)
                if previous:
                    await send_to_users(
                        format_message(current, "🆕 Обновились промокоды StandKnife!")
                    )
                log.info("Promo codes checked and saved: %s", current)
            else:
                log.info("Promo codes unchanged: %s", current)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Promo check failed; retrying later")
        await asyncio.sleep(CHECK_INTERVAL)


async def health(_request: web.Request) -> web.Response:
    return web.json_response({"status": "ok", "service": "standknife-promobot"})


async def main():
    await init_storage()
    app = web.Application()
    app.router.add_get("/", health)
    app.router.add_get("/health", health)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(os.getenv("PORT", "10000"))).start()

    monitor_task = asyncio.create_task(monitor())
    try:
        await dp.start_polling(bot)
    finally:
        monitor_task.cancel()
        await asyncio.gather(monitor_task, return_exceptions=True)
        await runner.cleanup()
        await bot.session.close()
        if db is not None:
            await db.close()


if __name__ == "__main__":
    asyncio.run(main())
