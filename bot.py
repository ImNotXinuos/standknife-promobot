import asyncio
import json
import logging
import os
import time
from aiohttp import web
from aiogram import Bot, Dispatcher, types, F
from aiogram.enums import ParseMode, ChatMemberStatus
from aiogram.filters import CommandStart
from aiogram.utils.keyboard import InlineKeyboardBuilder
from playwright.async_api import async_playwright
BOT_TOKEN = "9113725228:AAECoE6Qsc5dpbtriKy8B1w1vrklDslRE90"
CHANNEL_USERNAME = "@tokyona228"
CHANNEL_LINK = "https://t.me/tokyona228"
IMAGE_URL = "https://i.ibb.co/TxQ5r0yd/GPT-Image-2-6-26-12-07-d438a0be.png"
PAGE_URL = "https://standknife.org/ru/promo"
logging.basicConfig(level=logging.INFO)

bot = Bot(token=***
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
ChatMemberStatus.RESTRICTED,
]
except Exception as e:
print(f"Ошибка проверки подписки: {e}")
return False

def get_sub_keyboard():
builder = InlineKeyboardBuilder()
builder.row(types.InlineKeyboardButton(text="подписаться на канал", url=CHANNEL_LINK))
builder.row(types.InlineKeyboardButton(text="проверить подписку", callback_data="check_sub"))
return builder.as_markup()

def format_promo_message(case_code: str) -> str:
return (
"🔥 <b>СВЕЖИЙ ПРОМОКОД STANDKNIFE</b>\n"
"<i>(обновляется каждые 2 часа)</i>\n\n"
f"📦 <b>Промокод на кейс:</b> <code>{case_code}</code>\n\n"
"📌 <i>Нажми на код, чтобы скопировать!</i>\n"
"🎮 Активация: Инвентарь ➔ Магазин ➔ Промокод\n\n"
"🔔 <i>Новый код придёт сюда автоматически через 2 часа!</i>"
)

async def send_promo_to_user(chat_id: int, text: str):
try:
if IMAGE_URL and IMAGE_URL.startswith("http"):
await bot.send_photo(
chat_id=chat_id,
photo=IMAGE_URL,
caption=text,
parse_mode=ParseMode.HTML,
)
else:
await bot.send_message(
chat_id=chat_id,
text=text,
parse_mode=ParseMode.HTML,
disable_web_page_preview=True,
)
except Exception as e:
print(f"Ошибка отправки: {e}")

@dp.message(CommandStart())
async def cmd_start(message: types.Message):
user_id = message.chat.id
subscribed = await is_subscribed(user_id)

if not subscribed:
await message.answer(
"🔒 <b>Доступ ограничен!</b>\n\n"
"чтобы получить промокод, подпишись на мой канал.\n\n"
"после подписки нажмите кнопку <b>«проверить подписку»</b>:",
parse_mode=ParseMode.HTML,
reply_markup=get_sub_keyboard(),
)
return

if user_id not in subscribers:
subscribers.add(user_id)
save_subscribers(subscribers)

if current_case_code:
text = format_promo_message(current_case_code)
await send_promo_to_user(user_id, text)
else:
await message.answer("вы подписаны!бот получает промокод с сайта, подождите минуту...")

@dp.callback_query(F.data == "check_sub")
async def callback_check_sub(callback: types.CallbackQuery):
user_id = callback.from_user.id
subscribed = await is_subscribed(user_id)

if subscribed:
try:
await callback.message.delete()
except Exception:
pass

if user_id not in subscribers:
subscribers.add(user_id)
save_subscribers(subscribers)

await callback.answer("подписка подтверждена", show_alert=False)ccurrentcurrent_case_code:
text = format_promo_message(current_case_code)sendit send_promo_to_user(user_id, text)
else:
await callback.message.answer("✅ Подписка подтверждена! Ожидайте промокод.")
else:
await callback.answer("❌ Вы ещё не подписались на канал!", show_alert=True)

async def fetch_codes_from_site():
global current_case_code
captured_data = None
print(f"\n[{time.strftime('%H:%M:%S')}] Проверка сайта standknife.org...")

async with async_playwright() as p:
browser = await p.chromium.launch(
headless=True,
args=["--no-sandbox", "--disable-setuid-sandbox"],
)
context = await browser.new_context(
user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
locale="ru-RU",
)
page = await context.new_page()

async def handle_response(response):
nonlocal captured_data
if "/api/promo/codes" in response.url and response.status == 200:
try:
data = await response.json()
captured_data = data.get("data", data)
except Exception:
pass

page.on("response", handle_response)

try:
await page.goto(PAGE_URL, wait_until="domcontentloaded", timeout=45000)
for _ in range(35):
if captured_data:
break
await asyncio.sleep(1)
except Exception as e:
print(f"Ошибка загрузки: {e}")
finally:
await browser.close()

if not captured_data:
print("❌ Не удалось получить промокод с сайта.")
return

case_coupon = captured_data.get("caseCoupon")
if not case_coupon:
return

is_new = (case_coupon != current_case_code)
current_case_code = case_coupon
print(f" Найден промокод на кейс: {case_coupon}")

if is_new:
print(f"📢 Рассылка обновленного промокода {len(subscribers)} подписчикам...")
msg_text = format_promo_message(case_coupon)
for uid in list(subscribers):
if await is_subscribed(uid):
await send_promo_to_user(uid, msg_text)
await asyncio.sleep(0.05)

async def scheduler_loop():
while True:
try:
await fetch_codes_from_site()
except Exception as err:
print(f"Сбой: {err}")
print("⏳ Ожидание 2 часа до следующей проверки...")
await asyncio.sleep(7200)

Мини веб-сервер, чтобы Render дал бесплатный тариф ($0)
async def handle_ping(request):
return web.Response(text="Bot is running!")

async def start_web_server():
app = web.Application()
app.router.add_get("/", handle_ping)
runner = web.AppRunner(app)
await runner.setup()
port = int(os.environ.get("PORT", 8080))
site = web.TCPSite(runner, "0.0.0.0", port)
await site.start()
print(f"Веб-сервер запущен на порту {port}")

async def main():
print("🚀 Бот запущен!")
await start_web_server()
asyncio.create_task(scheduler_loop())
await dp.start_polling(bot)

if __name__ == "__main__":
asyncio.run(main())
