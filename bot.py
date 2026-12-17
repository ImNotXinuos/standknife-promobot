import asyncio
import json
import logging
import os
from pathlib import Path
from typing import Any

from aiogram import Bot, Dispatcher
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.types import Message
from playwright.async_api import async_playwright

TOKEN = os.environ["BOT_TOKEN"]
PROMO_PAGE = "https://standknife.org/ru/promo"
CHECK_INTERVAL = int(os.getenv("CHECK_INTERVAL_SECONDS", "300"))
DATA_FILE = Path(os.getenv("DATA_FILE", "data/bot_data.json"))

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("standknife-promo")
bot = Bot(TOKEN)
dp = Dispatcher()

def load_data() -> dict[str, Any]:
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    if DATA_FILE.exists():
        try:
            return json.loads(DATA_FILE.read_text(encoding="utf-8"))
        except Exception:
            log.exception("Could not read persistent data; starting with empty state")
    return {"users": [], "codes": {}}

data = load_data()

def save_data() -> None:
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = DATA_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(DATA_FILE)

def extract_codes(payload: Any) -> dict[str, str]:
    """Extract known promo fields from the site's JSON response without bypassing challenges."""
    if isinstance(payload, dict):
        nested = payload.get("data")
        obj = nested if isinstance(nested, dict) else payload
        result: dict[str, str] = {}
        # The site's case code field was observed in the previous project implementation.
        for key, label in (
            ("caseCoupon", "case"),
            ("itemCoupon", "item"),
            ("timeCoupon", "item"),
            ("dayCoupon", "item"),
            ("dailyCoupon", "item"),
            ("case", "case"),
            ("item", "item"),
        ):
            value = obj.get(key)
            if isinstance(value, dict):
                value = value.get("code")
            if isinstance(value, str) and value.strip():
                result[label] = value.strip()
        return result
    return {}

async def read_codes() -> dict[str, str]:
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, args=["--no-sandbox"])
        page = await browser.new_page(locale="ru-RU")
        captured: list[Any] = []

        async def on_response(response):
            if "/api/promo/codes" in response.url and response.ok:
                try:
                    captured.append(await response.json())
                except Exception:
                    log.warning("Promo API response was not JSON")

        page.on("response", on_response)
        try:
            await page.goto(PROMO_PAGE, wait_until="domcontentloaded", timeout=45000)
            # Give the public page's normal scripts time to request promo data.
            await page.wait_for_timeout(5000)
        finally:
            await browser.close()

    for payload in reversed(captured):
        codes = extract_codes(payload)
        if codes:
            return codes
    raise RuntimeError(
        "Could not read promo codes from the public page. The site may have changed "
        "its API or may currently require a CAPTCHA."
    )

def format_message(codes: dict[str, str], title: str) -> str:
    lines = [title, ""]
    if "case" in codes:
        lines.append(f"🎁 Промокод на игровой кейс: <code>{codes['case']}</code>")
    if "item" in codes:
        lines.append(f"⏳ Промокод на предмет на 24 часа: <code>{codes['item']}</code>")
    lines.extend(["", f"Источник: {PROMO_PAGE}"])
    return "\n".join(lines)

async def send_to_users(text: str) -> None:
    users = list(data.get("users", []))
    for user_id in users:
        try:
            await bot.send_message(int(user_id), text, parse_mode=ParseMode.HTML, disable_web_page_preview=True)
        except Exception as exc:
            # Keep IDs on transient Telegram errors; users can /start again if they blocked the bot.
            log.warning("Delivery to %s failed: %s", user_id, exc)
        await asyncio.sleep(0.05)

@dp.message(CommandStart())
async def start(message: Message):
    user_id = message.from_user.id
    users = set(data.get("users", []))
    users.add(user_id)
    data["users"] = sorted(users)
    save_data()
    try:
        codes = await read_codes()
        data["codes"] = codes
        save_data()
        await message.answer(
            format_message(codes, "Актуальные промокоды StandKnife:"),
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
    except Exception:
        log.exception("Initial promo lookup failed")
        cached = data.get("codes", {})
        if cached:
            await message.answer(
                format_message(cached, "Последние сохранённые промокоды StandKnife:"),
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
            )
        else:
            await message.answer("Пока не удалось получить промокоды. Бот продолжит автоматические проверки.")

async def monitor():
    # Save the current codes as a baseline on first launch; do not broadcast old codes.
    if not data.get("codes"):
        try:
            data["codes"] = await read_codes()
            save_data()
            log.info("Initial promo codes saved as baseline")
        except Exception:
            log.exception("Could not establish initial promo-code baseline")

    while True:
        await asyncio.sleep(CHECK_INTERVAL)
        try:
            current = await read_codes()
            previous = data.get("codes", {})
            changed = {key: value for key, value in current.items() if previous.get(key) != value}
            if changed:
                data["codes"] = current
                save_data()
                await send_to_users(format_message(current, "🆕 Обновились промокоды StandKnife!"))
                log.info("New promo codes broadcast: %s", sorted(changed))
            else:
                log.info("No promo-code changes")
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Promo check failed; will retry on next interval")

async def main():
    monitor_task = asyncio.create_task(monitor())
    try:
        await dp.start_polling(bot)
    finally:
        monitor_task.cancel()
        await asyncio.gather(monitor_task, return_exceptions=True)
        await bot.session.close()

if __name__ == "__main__":
    asyncio.run(main())
