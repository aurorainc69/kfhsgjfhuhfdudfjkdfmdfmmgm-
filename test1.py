import random
import cv2
import numpy as np
import io
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters
)
import gspread
from oauth2client.service_account import ServiceAccountCredentials
from datetime import datetime

# === Telegram Bot Token ===
BOT_TOKEN = "8336345467:AAFiLfDth7r8pE9fhp_xHZGkTSUGLooJzaI"

# === Google Sheets Setup ===
GOOGLE_TABLE_ID = "1SLWzbGv6aS5HdpGGMMduOoDMApMVgATf6V9uRTk8vxU"
battery_map = {
    "000000000000001": "Samsung_18650",
    "000000000000002": "LG_HG2",
    "000000000000003": "Panasonic_NCR",
    "000000000000004": "Sony_VTC6",
    "LN2059S059Z1A0": "accum N4"
}

# === Авторизация в Google Sheets ===
scope = ['https://spreadsheets.google.com/feeds', 'https://www.googleapis.com/auth/drive']
creds = ServiceAccountCredentials.from_json_keyfile_name('credentials.json', scope)
client = gspread.authorize(creds)
spreadsheet = client.open_by_key(GOOGLE_TABLE_ID)

# === Создание листов, если не существуют ===
existing_sheets = [ws.title for ws in spreadsheet.worksheets()]
for sheet_title in battery_map.values():
    if sheet_title not in existing_sheets:
        spreadsheet.add_worksheet(title=sheet_title, rows="100", cols="10")
        print(f"✅ Лист '{sheet_title}' создан.")

# === Глобальное состояние ===
global_state = {
    "line": "Не указано",
    "name": "Не указано",
    "position": "Не указано",
    "contact": "Не указано",
    "qr": None
}

# === Меню кнопок ===
def get_main_keyboard():
    keyboard = [
        [InlineKeyboardButton("🛠 Установить линию", callback_data="set_line")],
        [InlineKeyboardButton("👤 Установить имя", callback_data="set_name")],
        [InlineKeyboardButton("📌 Установить должность", callback_data="set_position")],
        [InlineKeyboardButton("📞 Установить контакт", callback_data="set_contact")],
        [InlineKeyboardButton("📷 Отправить QR-код", callback_data="send_qr")]
    ]
    return InlineKeyboardMarkup(keyboard)

def format_state():
    return (
        f"🛠 Вы работаете на: {global_state['line']}\n"
        f"🔍 Информация из таблицы по QR: {global_state['qr'] or 'Не указано'}\n\n"
        f"📌 QR-код: {global_state['qr'] or 'Не считан'}\n"
        f"📌 Имя: {global_state['name']}\n"
        f"📌 Должность: {global_state['position']}\n"
        f"📌 Контакт: {global_state['contact']}"
    )

# === Команда /start ===
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Привет! Настрой профиль:", reply_markup=get_main_keyboard())
    await update.message.reply_text(format_state())

# === Обработка нажатий кнопок ===
async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data["waiting_for"] = query.data

    prompts = {
        "set_line": "Введите название линии:",
        "set_name": "Введите имя:",
        "set_position": "Введите должность:",
        "set_contact": "Введите номер телефона:",
        "send_qr": "Пожалуйста, отправьте фото QR-кода."
    }

    await query.message.reply_text(prompts.get(query.data, "Ожидаю ввод..."))

# === Обработка текста ===
async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    waiting_for = context.user_data.get("waiting_for")
    message = update.message.text.strip()

    if waiting_for == "set_line":
        global_state["line"] = message
    elif waiting_for == "set_name":
        global_state["name"] = message
    elif waiting_for == "set_position":
        global_state["position"] = message
    elif waiting_for == "set_contact":
        global_state["contact"] = message
    elif message.isdigit():
        await handle_weight(update, int(message))
        return
    else:
        await update.message.reply_text("⚠️ Неизвестная команда или формат.")

    context.user_data["waiting_for"] = None
    await update.message.reply_text("✅ Обновлено!\n\n" + format_state())

# === Обработка веса ===
async def handle_weight(update: Update, weight: int):
    now = datetime.now()
    date_str = now.strftime("%Y-%m-%d")
    time_str = now.strftime("%H:%M:%S")

    sheet_name = battery_map.get(global_state["qr"], random.choice(list(battery_map.values())))
    sheet = spreadsheet.worksheet(sheet_name)

    # ➕ Запись строки в таблицу
    sheet.append_row([
        global_state["line"],
        weight,
        date_str,
        time_str,
        global_state["name"],
        global_state["position"],
        global_state["contact"]
    ])

    await update.message.reply_text(
        f"✅ Вес {weight} г записан в лист '{sheet_name}'\n📅 {date_str} ⏰ {time_str}"
    )

# === Обработка QR через OpenCV ===
async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    photo = await update.message.photo[-1].get_file()
    byte_stream = io.BytesIO()
    await photo.download_to_memory(out=byte_stream)

    byte_array = np.asarray(bytearray(byte_stream.getvalue()), dtype=np.uint8)
    img = cv2.imdecode(byte_array, cv2.IMREAD_COLOR)

    detector = cv2.QRCodeDetector()
    data, bbox, _ = detector.detectAndDecode(img)

    if data:
        global_state["qr"] = data.strip()
        await update.message.reply_text(f"📦 QR-код распознан: {data.strip()}")
        await update.message.reply_text(format_state())
    else:
        await update.message.reply_text("❌ Не удалось распознать QR-код. Убедитесь, что изображение чёткое.")

# === Запуск ===
def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    print("🤖 Бот запущен и слушает...")
    app.run_polling()

if __name__ == "__main__":
    main()
