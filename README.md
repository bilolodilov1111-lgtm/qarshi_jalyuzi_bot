# Telegram Bot - Astatka va AI Generatsiya

Professional Telegram bot aiogram 3 asosida yaratilgan. Bot 2 ta asosiy funksiyaga ega:
- 🟩 Astatka (Google Sheets'dan qoldiq olish)
- 🟥 AI Generatsiya (OpenAI Vision orqali jalyuzi montaj qilish)

## 📁 Loyiha tuzilmasi

```
.
├── main.py
├── config.py
├── requirements.txt
├── handlers/
│   ├── __init__.py
│   ├── start.py
│   ├── astatka.py
│   └── ai_generate.py
├── services/
│   ├── __init__.py
│   ├── google_sheet.py
│   └── ai_generator.py
└── service_account.json (siz yaratasiz)
```

## 🚀 O'rnatish

1. **Dependencies o'rnatish:**
```bash
pip install -r requirements.txt
```

2. **Environment variables sozlash:**
   
   `.env` faylida quyidagilarni saqlang:
   - `BOT_TOKEN` - Telegram bot token
   - `GOOGLE_SHEET_ID` - Google Sheets ID
   - `SERVICE_ACCOUNT_FILE` - service_account.json fayl nomi (default: "service_account.json")
   - `OPENAI_API_KEY` - OpenAI Responses API kaliti
   - `OPENAI_MODEL` - OpenAI modeli (default: `gpt-4o-mini-vision`)

3. **Google Sheets sozlash:**
   - Google Cloud Console'dan service account yarating
   - service_account.json faylini yuklab oling va loyiha ildiziga qo'ying
   - Google Sheets'ni service account email bilan baham ko'ring

4. **Botni ishga tushirish:**
```bash
python main.py
```

## 📝 Google Sheets formati

Google Sheets'da quyidagi ustunlar bo'lishi kerak:
- `code` yoki `product_code` - Mahsulot kodi
- `quantity` - Qoldiq
- `color` - Rang
- `image_url` - Rasm URL (ixtiyoriy)
- `price` - Narx

## 🤖 OpenAI Vision (Responses API)

- Deraza rasmi va pattern rasmi OpenAI Responses API'ga yuboriladi
- Model: `gpt-4o-mini-vision` (standart)
- Chiqish: full-resolution render + qisqa matnli tavsif

## 📞 Foydalanish

1. Botni `/start` buyrug'i bilan ishga tushiring
2. **Astatka** uchun: Tugmani bosing → Mahsulot kodini yuboring
3. **AI Generatsiya** uchun: Tugmani bosing → Tur tanlang → Rasm yuboring → Model kodini yuboring

## ⚠️ Eslatmalar

- `service_account.json` faylini `.gitignore` ga qo'shing
- BOT_TOKEN va boshqa secret ma'lumotlarni environment variables orqali boshqaring
- Google Sheets ustun nomlarini o'z Google Sheets'ingizga moslashtiring

"# qarshi_jalyuzi_bot" 
