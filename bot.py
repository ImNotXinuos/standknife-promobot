import asyncio
import json
import logging
import os
from aiohttp import web
from aiogram import Bot, Dispatcher, types, F
from aiogram.enums import ParseMode, ChatMemberStatus
from aiogram.filters import CommandStart
from aiogram.utils.keyboard import InlineKeyboardBuilder
from playwright.async_api import async_playwright

BOT_TOKEN = "9113725228:AAECoE6Qsc5dpbtriKy8B1w1vrklDslRE90"
CHANNEL_USERNAME = "@tokyona228"
CHANNEL_LINK = "https://t.me/tokyona228"
IMAGE_URL = "https://i.ibb.co/TxQ5r0yd/GPT-Image-2-6-26-12-07-d438a0be.jpg"
PAGE_URL = "https://standknife.org/ru/promo"

logging.basicConfig(level=logging.INFO)

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

USERS_FILE = "subscribers.json"


def load_subscribers() -> set:
    if os.path.exists(USERS_FILE):
        try:
            with open(USERS_FILE, "r", encoding="utf-8") as f:
                return set(json.load(f))
        except Exception:
            return set()
    return set()


def save_subscribers(subs: set):
    try:
        with open(USERS_FILE, "w", encoding="utf-8") as f:
            json.dump(list(subs), f)
    except Exception as e:
        print(f"Ошибка сохранения: {e}")


subscribers = load_subscribers()
current_case_code = None


async def is_subscribed(user_id: int) -> bool:
    try:
        member = await bot.get_chat_member(chat_id=CHANNEL_USERNAME, user_id=user_id)
        return member.status in [
            ChatMemberStatus.MEMBER,
            ChatMemberStatus.ADMINISTRATOR,
            ChatMemberStatus.CREATOR,
        ]
    except Exception as e:
        logging.error(f"Ошибка проверки подписки: {e}")
        return False


def get_sub_keyboard():
    builder = InlineKeyboardBuilder()
    builder.row(types.InlineKeyboardButton(text="📢 Подписаться на канал", url=CHANNEL_LINK))
    builder.row(types.InlineKeyboardButton(text="✅ Проверить подписку", callback_data="check_sub"))
    return builder.as_markup()


@dp.message(CommandStart())
async def start_handler(message: types.Message):
    user_id = message.from_user.id
    if not await is_subscribed(user_id):
        await message.answer(
            "👋 Привет! Чтобы получать свежие промокоды StandKnife, подпишись на наш официальный канал:",
            reply_markup=get_sub_keyboard(),
        )
        return

    subscribers.add(user_id)
    save_subscribers(subscribers)

    text = "✅ **Ты успешно подписан на рассылку промокодов StandKnife!**\n\nКак только появится новый код на кейс, я сразу пришлю его сюда."
    if current_case_code:
        text += f"\n\n🔥 **Текущий активный промокод на кейс:**\n`{current_case_code}`"
    else:
        text += "\n\n⏳ *Идет получение актуального промокода с сайта, подожди минуту...*"

    await message.answer(text, parse_mode=ParseMode.MARKDOWN)


@dp.callback_query(F.data == "check_sub")
async def check_sub_handler(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    if await is_subscribed(user_id):
        subscribers.add(user_id)
        save_subscribers(subscribers)
        text = "✅ **Подписка подтверждена!**\n\nТы добавлен в рассылку. Ожидай новые промокоды!"
        if current_case_code:
            text += f"\n\n🔥 **Текущий активный промокод на кейс:**\n`{current_case_code}`"
        else:
            text += "\n\n⏳ *Идет получение актуального промокода с сайта, подожди минуту...*"
        await callback.message.edit_text(text, parse_mode=ParseMode.MARKDOWN)
    else:
        await callback.answer("❌ Ты ещё не подписался на канал!", show_alert=True)


async def broadcast_code(code: str):
    caption = (
        f"🎁 **НОВЫЙ ПРОМОКОД НА КЕЙС STANDKNIFE!**\n\n"
        f"Код: `{code}`\n\n"
        f"⚡ Успей активировать в игре!\n"
        f"📢 Канал: {CHANNEL_USERNAME}"
    )

    dead_users = set()
    for user_id in subscribers:
        try:
            if IMAGE_URL:
                await bot.send_photo(
                    chat_id=user_id,
                    photo=IMAGE_URL,
                    caption=caption,
                    parse_mode=ParseMode.MARKDOWN,
                )
            else:
                await bot.send_message(
                    chat_id=user_id,
                    text=caption,
                    parse_mode=ParseMode.MARKDOWN,
                )
        except Exception:
            dead_users.add(user_id)
        await asyncio.sleep(0.05)

    if dead_users:
        subscribers.difference_update(dead_users)
        save_subscribers(subscribers)


async def parser_loop():
    global current_case_code
    while True:
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(
                    headless=True,
                    args=[
                        "--no-sandbox",
                        "--disable-setuid-sandbox",
                        "--disable-blink-features=AutomationControlled",
                        "--disable-infobars",
                        "--window-size=1280,720",
                    ],
                )

                context = await browser.new_context(
                    user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
                    viewport={"width": 1280, "height": 720},
                    locale="ru-RU",
                )

                await context.add_init_script("""
                    Object.defineProperty(navigator, 'webdriver', {
                        get: () => undefined
                    });
                    window.chrome = {
                        runtime: {},
                        loadTimes: function() {},
                        csi: function() {},
                        app: {}
                    };
                    Object.defineProperty(navigator, 'plugins', {
                        get: () => [1, 2, 3, 4, 5]
                    });
                    Object.defineProperty(navigator, 'languages', {
                        get: () => ['ru-RU', 'ru', 'en-US', 'en']
                    });
                """)

                page = await context.new_page()

                captured_data = {}

                async def handle_response(response):
                    if "/api/promo/codes" in response.url:
                        logging.info(f"Ответ от сайта получен! Статус: {response.status}")
                        try:
                            data = await response.json()
                            logging.info(f"Данные промокодов: {data}")
                            captured_data["codes"] = data
                        except Exception as err:
                            logging.error(f"Ошибка разбора ответа: {err}")

                page.on("response", handle_response)

                try:
                    logging.info("Идем за промокодами на сайт...")
                    await page.goto(PAGE_URL, wait_until="domcontentloaded", timeout=30000)

                    clicked_turnstile = False
                    for attempt in range(35):
                        if "codes" in captured_data:
                            break

                        for frame in page.frames:
                            if "cloudflare" in frame.url or "turnstile" in frame.url or "challenges" in frame.url:
                                try:
                                    checkbox = await frame.query_selector("input[type='checkbox'], .ctp-checkbox-label, #cf-stage, [role='checkbox']")
                                    if checkbox:
                                        if not clicked_turnstile or attempt % 5 == 0:
                                            logging.info("Кликаем по проверке Cloudflare Turnstile...")
                                            try:
                                                await checkbox.click(timeout=2000)
                                            except Exception:
                                                pass
                                            box = await checkbox.bounding_box()
                                            if box:
                                                await page.mouse.click(box['x'] + box['width']/2, box['y'] + box['height']/2)
                                            clicked_turnstile = True
                                except Exception:
                                    pass

                        await asyncio.sleep(1)

                except Exception as e:
                    logging.warning(f"Ошибка ожидания: {e}")

                await browser.close()

                if "codes" in captured_data:
                    data = captured_data["codes"]
                    inner_data = data.get("data", data) if isinstance(data, dict) else data
                    case_coupon = inner_data.get("caseCoupon") if isinstance(inner_data, dict) else None

                    if case_coupon and isinstance(case_coupon, dict):
                        code = case_coupon.get("code")
                        if code:
                            if not current_case_code:
                                current_case_code = code
                                logging.info(f"Первичный промокод на кейс успешно получен: {code}")
                                await broadcast_code(code)
                            elif code != current_case_code:
                                current_case_code = code
                                logging.info(f"Найден новый промокод на кейс: {code}")
                                await broadcast_code(code)
                else:
                    logging.warning("Промокоды пока не пойманы на этой итерации.")

        except Exception as e:
            logging.error(f"Ошибка в цикле парсера: {e}")

        await asyncio.sleep(60)


async def handle_health_check(request):
    return web.Response(text="Bot is running OK", status=200)


async def start_web_server():
    app = web.Application()
    app.router.add_get("/", handle_health_check)
    port = int(os.environ.get("PORT", 8080))
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    logging.info(f"Web server started on port {port}")


async def main():
    await start_web_server()
    asyncio.create_task(parser_loop())
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())

const i = setInterval(()=>{
if (window.turnstile) {
    clearInterval(i)
    window.turnstile.render = (a,b) => {
    let p = {
        type: "TurnstileTaskProxyless",
        websiteKey: b.sitekey,
        websiteURL: window.location.href,
        data: b.cData,
        pagedata: b.chlPageData,
        action: b.action,
        userAgent: navigator.userAgent
    }
    console.log(JSON.stringify(p))
    window.tsCallback = b.callback
    return 'foo'
    }
}
},10)  
