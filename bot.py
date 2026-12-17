import asyncio
import json
import logging
import os
import re
from pathlib import Path
from typing import Any

import aiohttp
from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.types import Message

TOKEN = os.environ["BOT_TOKEN"]
PROMO_PAGE = "https://standknife.org/promo"
CHECK_INTERVAL = int(os.getenv("CHECK_INTERVAL_SECONDS", "300"))
DATA_FILE = Path(os.getenv("DATA_FILE", "data/bot_data.json"))

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("standknife-promo")
bot = Bot(TOKEN)
dp = Dispatcher()
data: dict[str, Any] = {"users": [], "codes": {}}


def load_data() -> dict[str, Any]:
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    if DATA_FILE.exists():
        try:
            saved = json.loads(DATA_FILE.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                return {"users": saved.get("users", []), "codes": saved.get("codes", {})}
        except Exception:
            log.exception("Could not read saved data")
    return {"users": [], "codes": {}}


data = load_data()


def save_data() -> None:
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = DATA_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    temp.replace(DATA_FILE)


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
        raise RuntimeError("Promo codes not found in page (page layout or access challenge may have changed)")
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
    for user_id in list(data["users"]):
        try:
            await bot.send_message(int(user_id), message_text, parse_mode=ParseMode.HTML,
                                   disable_web_page_preview=True)
        except Exception as exc:
            log.warning("Delivery to %s failed: %s", user_id, exc)
        await asyncio.sleep(0.05)


@dp.message(CommandStart())
async def start(message: Message):
    user_id = message.from_user.id
    if user_id not in data["users"]:
        data["users"].append(user_id)
        save_data()
    try:
        codes = await read_codes()
        data["codes"] = codes
        save_data()
        await message.answer(format_message(codes, "Актуальные промокоды StandKnife:"),
                             parse_mode=ParseMode.HTML, disable_web_page_preview=True)
    except Exception:
        log.exception("Initial promo lookup failed")
        if data["codes"]:
            await message.answer(format_message(data["codes"], "Последние сохранённые промокоды:"),
                                 parse_mode=ParseMode.HTML, disable_web_page_preview=True)
        else:
            await message.answer("Пока не удалось получить промокоды. Бот продолжит проверки.")


async def monitor():
    # Check immediately on startup, then repeat at the configured interval.
    while True:
        try:
            current = await read_codes()
            previous = data["codes"]
            if current != previous:
                data["codes"] = current
                save_data()
                if previous:
                    await send_to_users(format_message(current, "🆕 Обновились промокоды StandKnife!"))
                log.info("Promo codes updated: %s", current)
            else:
                log.info("Promo codes unchanged")
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Promo check failed; retrying later")
        await asyncio.sleep(CHECK_INTERVAL)


async def health(_request: web.Request) -> web.Response:
    return web.json_response({"status": "ok", "service": "standknife-promobot"})


async def main():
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


if __name__ == "__main__":
    asyncio.run(main())
