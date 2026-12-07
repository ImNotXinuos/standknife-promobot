import asyncio
import json
import logging
import os
import time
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
#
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
print(f"Ошибка сохранения базы пользователей: {e}")

subscribers = load_subscribers()

current_case_code = None
current_time_code = None

async def is_subscribed(user_id: int) -> bool:
"""Проверяет подписку человека на канал."""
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
"""Кнопки подписки и проверки."""
builder = InlineKeyboardBuilder()
builder.row(types.InlineKeyboardButton(text="📢 Подписаться на канал", url=CHANNEL_LINK))
builder.row(types.InlineKeyboardButton(text="✅ Проверить подписку", callback_data="check_sub"))
return builder.as_markup()

def format_promo_message(case_code: str, time_code: str) -> str:
"""Текст сообщения с промокодами."""
return (
"🔥 <b>СВЕЖИЕ ПРОМОКОДЫ STANDKNIFE</b>\n"
"<i>(обновляются каждые 2 часа)</i>\n\n"
f"📦 <b>Кейс:</b> <code>{case_code}</code>\n"
f"⏳ <b>Временный скин:</b> <code>{time_code}</code>\n\n"
"📌 <i>Нажми на код, чтобы скопировать его в буфер!</i>\n"
"🎮 Активация: Инвентарь ➔ Магазин ➔ Промокод\n\n"
"🔔 <i>Новые коды придут сюда автоматически через 2 часа!</i>"
)

async def send_promo_to_user(chat_id: int, text: str):
"""Отправка промокода с картинкой."""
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
print(f"Не удалось отправить пользователю {chat_id}: {e}")

@dp.message(CommandStart())
async def cmd_start(message: types.Message):
"""Реакция на команду /start."""
user_id = message.chat.id
subscribed = await is_subscribed(user_id)

if not subscribed:
await message.answer(
"🔒 <b>Доступ ограничен!</b>\n\n"
"Чтобы получить свежие промокоды StandKnife, подпишитесь на наш канал.\n\n"
"После подписки нажмите кнопку <b>«Проверить подписку»</b> ниже:",
parse_mode=ParseMode.HTML,
reply_markup=get_sub_keyboard(),
)
return

if user_id not in subscribers:
subscribers.add(user_id)
save_subscribers(subscribers)

if current_case_code and current_time_code:
text = format_promo_message(current_case_code, current_time_code)
await send_promo_to_user(user_id, text)
else:
await message.answer("⏳ Вы подписаны! Бот прямо сейчас считывает промокоды с сайта, подождите минуту...")

@dp.callback_query(F.data == "check_sub")
async def callback_check_sub(callback: types.CallbackQuery):
"""Реакция на нажатие кнопки 'Проверить подписку'."""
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

await callback.answer("✅ Подписка подтверждена!", show_alert=False)

if current_case_code and current_time_code:
text = format_promo_message(current_case_code, current_time_code)
await send_promo_to_user(user_id, text)
else:
await callback.message.answer("✅ Подписка подтверждена! Ожидайте промокоды, они скоро придут.")
else:
await callback.answer("❌ Вы ещё не подписались на канал! Подпишитесь и нажмите снова.", show_alert=True)

async def fetch_codes_from_site():
"""Заходит на сайт и забирает промокоды."""
global current_case_code, current_time_code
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
print("❌ Не удалось получить промокоды с сайта.")
return

case_coupon = captured_data.get("caseCoupon")
time_coupon = captured_data.get("timeCoupon")

if not case_coupon or not time_coupon:
return

is_new = (case_coupon != current_case_code or time_coupon != current_time_code)
current_case_code = case_coupon
current_time_code = time_coupon

print(f" Найдены коды: Кейс={case_coupon}, Временный={time_coupon}")

if is_new:
print(f"📢 Рассылка обновленных кодов {len(subscribers)} подписчикам...")
msg_text = format_promo_message(case_coupon, time_coupon)
for uid in list(subscribers):
if await is_subscribed(uid):
await send_promo_to_user(uid, msg_text)
await asyncio.sleep(0.05)

async def scheduler_loop():
"""Цикл авто-проверки сайта каждые 2 часа."""
while True:
try:
await fetch_codes_from_site()
except Exception as err:
print(f"Сбой цикла: {err}")
print("⏳ Ожидание 2 часа до следующей проверки...")
await asyncio.sleep(7200)

async def main():
print("🚀 Бот запущен и готов к работе!")
asyncio.create_task(scheduler_loop())
await dp.start_polling(bot)

if __name__ == "__main__":
asyncio.run(main())
