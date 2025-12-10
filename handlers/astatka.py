import logging
from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, BufferedInputFile
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.exceptions import TelegramBadRequest
from typing import Optional

from services.google_sheet import GoogleSheetService
from services.product_utils import normalize_code
from services.message_utils import is_result_message_text, delete_main_menu_message, delete_message_safe, store_content_message

try:
    from config import DEFAULT_IMAGE_URL
except ImportError:
    DEFAULT_IMAGE_URL = ""

router = Router()
logger = logging.getLogger(__name__)

# In-memory tracking (chat_id -> message_id)
_MENU_MESSAGES: dict[int, int] = {}      # faqat hozirgi "menu" xabarining id sini saqlaydi
_RESULT_MESSAGES: dict[int, int] = {}    # oxirgi natija xabarini saqlaydi (saqlansin)
_ERROR_MESSAGES: dict[int, int] = {}     # "Ma'lumot topilmadi" xabarlarini saqlaydi

from config import HELP_PHONE
from services.settings import get_error_message, get_contact_phone, is_user_blocked, increment_user_request_count

def get_error_message_with_request(error_request: str = "") -> str:
    """
    Get error message from settings and add user request if provided.
    
    Args:
        error_request: User's request text or button (optional)
    
    Returns:
        Formatted error message
    """
    contact_phone = get_contact_phone()
    error_text = (
        f"❌ Bu mahsulot topilmadi yoki kodni noto'g'ri yozdingiz.\n\n"
        f"📞 Mahsulot omborda qolgan-qolmaganini bilish uchun:\n"
        f"{contact_phone}"
    )
    if error_request:
        error_text = f"{error_text}\n\n🔎 Kiritilgan so'rov: {error_request}"
    return error_text


async def _edit_menu_message(bot: Bot, chat_id: int, new_text: str, new_keyboard: InlineKeyboardMarkup):
    """
    Menu xabarini edit qilish (afzal usul).
    Agar edit muvaffaqiyatsiz bo'lsa, delete qilish (oxirgi chora).
    """
    msg_id = _MENU_MESSAGES.get(chat_id)
    if not msg_id:
        return False
    
    try:
        # Avval edit qilishga urinish (afzal usul)
        await bot.edit_message_text(
            chat_id=chat_id,
            message_id=msg_id,
            text=new_text,
            reply_markup=new_keyboard
        )
        return True
    except TelegramBadRequest:
        # Edit muvaffaqiyatsiz bo'lsa, delete qilish (oxirgi chora)
        try:
            await bot.delete_message(chat_id, msg_id)
        except Exception:
            pass
        _MENU_MESSAGES.pop(chat_id, None)
        return False
    except Exception as e:
        logger.warning(f"Edit menu message failed: {e}")
        # Edit muvaffaqiyatsiz bo'lsa, delete qilish (oxirgi chora)
        try:
            await bot.delete_message(chat_id, msg_id)
        except Exception:
            pass
        _MENU_MESSAGES.pop(chat_id, None)
        return False


async def _delete_menu_message(bot: Bot, chat_id: int):
    """Agar chat uchun oldingi menu message mavjud bo'lsa, uni tozalaydi (o'chiradi yoki reply_markupni olib qo'yadi)."""
    msg_id = _MENU_MESSAGES.get(chat_id)
    if not msg_id:
        return
    
    try:
        await bot.delete_message(chat_id, msg_id)
    except TelegramBadRequest:
        # Agar delete bo'lmasa — reply_markup ni olib tashlashga urinish
        try:
            await bot.edit_message_reply_markup(chat_id, msg_id, reply_markup=None)
        except TelegramBadRequest:
            pass
    except Exception as e:
        logger.warning(f"Delete menu message failed: {e}")
    finally:
        _MENU_MESSAGES.pop(chat_id, None)


def _store_menu_message(chat_id: int, message_obj):
    """Yangi menu xabarini store qiling."""
    if message_obj and hasattr(message_obj, "message_id"):
        _MENU_MESSAGES[chat_id] = message_obj.message_id


def _store_result_message(chat_id: int, message_obj):
    """Oxirgi natija message id sini saqlash (natija saqlansin)."""
    if message_obj and hasattr(message_obj, "message_id"):
        _RESULT_MESSAGES[chat_id] = message_obj.message_id


def _store_error_message(chat_id: int, message_obj):
    """'Ma'lumot topilmadi' xabarini saqlash."""
    if message_obj and hasattr(message_obj, "message_id"):
        _ERROR_MESSAGES[chat_id] = message_obj.message_id


async def _delete_error_message(bot: Bot, chat_id: int):
    """'Ma'lumot topilmadi' xabarini o'chirish."""
    error_msg_id = _ERROR_MESSAGES.get(chat_id)
    if error_msg_id:
        try:
            await bot.delete_message(chat_id, error_msg_id)
        except TelegramBadRequest:
            pass
        except Exception as e:
            logger.warning(f"Delete error message failed: {e}")
        finally:
            _ERROR_MESSAGES.pop(chat_id, None)


def make_back_keyboard() -> InlineKeyboardMarkup:
    """Create keyboard with back button"""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🔙 Orqaga",
                    callback_data="menu_astatka"
                )
            ],
            [
                InlineKeyboardButton(
                    text="🔙 Asosiy menyu",
                    callback_data="menu_main"
                )
            ]
        ]
    )


def make_astatka_menu_keyboard() -> InlineKeyboardMarkup:
    """Create Astatka main menu keyboard"""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📊 Umumiy qoldiqdan bilish",
                    callback_data="astatka_general"
                )
            ],
            [
                InlineKeyboardButton(
                    text="📁 Kolleksiya bo'yicha bilish",
                    callback_data="astatka_collection"
                )
            ],
            [
                InlineKeyboardButton(
                    text="🔍 O'xshash kodlar bo'yicha qoldiqni bilish",
                    callback_data="astatka_similar_codes"
                )
            ],
            [
                InlineKeyboardButton(
                    text="🔙 Orqaga",
                    callback_data="BACK"
                )
            ]
        ]
    )


def make_result_keyboard_general() -> InlineKeyboardMarkup:
    """Create keyboard for general result"""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="⬅️ Orqaga",
                    callback_data="astatka_general"
                )
            ]
        ]
    )


class AstatkaStates(StatesGroup):
    waiting_for_code_general = State()  # Umumiy qoldiqdan bilish
    waiting_for_code_similar = State()  # O'xshash kodlar bo'yicha qoldiqni bilish


@router.callback_query(F.data == "menu_astatka")
async def callback_astatka_menu(callback_query: CallbackQuery, state: FSMContext, bot: Bot):
    """Handle Astatka menu selection - UI menu doim edit qilinadi"""
    await state.clear()
    chat_id = callback_query.message.chat.id
    
    keyboard = make_astatka_menu_keyboard()
    menu_text = (
        "🟩 <b>Astatka</b>\n\n"
        "Qanday usulda qidirmoqchisiz?"
    )
    
    # UI menu doim edit qilinadi (yangi xabar yuborilmaydi)
    try:
        await bot.edit_message_text(
            chat_id=chat_id,
            message_id=callback_query.message.message_id,
            text=menu_text,
            reply_markup=keyboard
        )
        # Edit muvaffaqiyatli bo'lsa, menyu xabarini yangilash
        _store_menu_message(chat_id, callback_query.message)
        await callback_query.answer()
    except Exception:
        # Edit muvaffaqiyatsiz bo'lsa (masalan, xabar CONTENT bo'lsa), yangi menyu yuborish
        # Avvalgi menu xabarlarini tozalash
        await _delete_menu_message(bot, chat_id)
        
        # Yangi menyu yuborish
        menu_msg = await bot.send_message(
            chat_id=chat_id,
            text=menu_text,
            reply_markup=keyboard
        )
        _store_menu_message(chat_id, menu_msg)
        await callback_query.answer()


@router.callback_query(F.data == "astatka_general")
async def callback_astatka_general(callback_query: CallbackQuery, state: FSMContext, bot: Bot):
    """Start general astatka mode - UI menu doim edit qilinadi"""
    await state.set_state(AstatkaStates.waiting_for_code_general)
    chat_id = callback_query.message.chat.id
    
    # "Ma'lumot topilmadi" xabarini o'chirish
    await _delete_error_message(bot, chat_id)
    
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🔙 Orqaga",
                    callback_data="menu_astatka"
                )
            ],
            [
                InlineKeyboardButton(
                    text="🔙 Asosiy menyu",
                    callback_data="menu_main"
                )
            ]
        ]
    )

    menu_text = (
        "📊 <b>Umumiy qoldiqdan bilish</b>\n\n"
        "Mahsulot kodini yuboring:"
    )
    
    # UI menu doim edit qilinadi (yangi xabar yuborilmaydi)
    try:
        await bot.edit_message_text(
            chat_id=chat_id,
            message_id=callback_query.message.message_id,
            text=menu_text,
            reply_markup=keyboard
        )
        # Edit muvaffaqiyatli bo'lsa, menyu xabarini yangilash
        _store_menu_message(chat_id, callback_query.message)
        await callback_query.answer()
    except Exception:
        # Edit muvaffaqiyatsiz bo'lsa (masalan, xabar CONTENT bo'lsa), yangi menyu yuborish
        # Avvalgi menu xabarlarini tozalash
        await _delete_menu_message(bot, chat_id)
        
        # Yangi menyu yuborish
        menu_msg = await bot.send_message(
            chat_id=chat_id,
            text=menu_text,
            reply_markup=keyboard
        )
        _store_menu_message(chat_id, menu_msg)
        await callback_query.answer()


@router.message(AstatkaStates.waiting_for_code_general)
async def process_product_code(message: Message, state: FSMContext, bot: Bot):
    """Process product code and fetch data from Google Sheets"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    # Check if user is blocked
    if is_user_blocked(user_id):
        await message.answer("❌ Siz bloklangan foydalanuvchisiz.")
        return
    
    # Check user limit
    if not increment_user_request_count(user_id):
        await message.answer("❌ Kunlik so'rovlar limitiga yetdingiz. Ertaga qayta urinib ko'ring.")
        return
    
    # Foydalanuvchi kiritgan kodni normalizatsiya qilish
    user_raw = message.text
    user_code = normalize_code(user_raw or "")
    
    if not user_code:
        await message.answer("❌ Iltimos, to'g'ri mahsulot kodini yuboring.")
        return

    try:
        # Foydalanuvchi xabarini o'chirish
        try:
            await message.delete()
        except Exception:
            pass
        
        # Oldingi menu xabarlarini tozalash (faqat menu)
        await _delete_menu_message(bot, chat_id)
        
        # Fetch data from Google Sheets
        sheet_service = GoogleSheetService()
        product_data = await sheet_service.get_product_data(user_raw)
        
        # Record statistics
        from services.stats import record_request
        matched_rows = product_data.get("matched_rows", []) if product_data else []
        matched_count = len(matched_rows) if matched_rows else 0
        record_request(
            chat_id, 
            user_code, 
            found=bool(product_data and matched_rows),
            username=message.from_user.username,
            first_name=message.from_user.first_name,
            matched_count=matched_count
        )

        # CONTENT natijasi uchun reply_markup (tugmalar)
        result_keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="⬅️ Orqaga",
                        callback_data="astatka_back"
                    ),
                    InlineKeyboardButton(
                        text="🏠 Asosiy menyu",
                        callback_data="menu_main"
                    )
                ]
            ]
        )

        if not product_data:
            error_text = get_error_message_with_request(user_raw)
            result_msg = await bot.send_message(
                chat_id,
                error_text,
                reply_markup=result_keyboard
            )
            _store_error_message(chat_id, result_msg)
            await state.set_state(AstatkaStates.waiting_for_code_general)
            return

        matched_rows = product_data.get("matched_rows", [])
        if not matched_rows:
            error_text = get_error_message_with_request(user_raw)
            result_msg = await bot.send_message(
                chat_id,
                error_text,
                reply_markup=result_keyboard
            )
            _store_error_message(chat_id, result_msg)
            await state.set_state(AstatkaStates.waiting_for_code_general)
            return

        # Rasm URL ni olish - matched_rows dan (get_product_data() allaqachon image_url qo'shgan)
        # Birinchi matched_row dan image_url ni olish
        image_url = ""
        if matched_rows and len(matched_rows) > 0:
            # Birinchi qatordan image_url ni olish
            image_url = matched_rows[0].get("image_url", "")
            # Agar bo'sh bo'lsa, boshqa qatorlardan qidirish
            if not image_url:
                for row in matched_rows:
                    img = row.get("image_url", "")
                    if img and img.strip():
                        image_url = img
                        break
        
        # Agar hali ham image_url bo'sh bo'lsa, DEFAULT_IMAGE_URL ishlatish
        if not image_url or not image_url.strip():
            image_url = DEFAULT_IMAGE_URL
        
        # Google Drive linkini to'g'ri formatga o'tkazish (har qanday link format uchun)
        if image_url and image_url.strip():
            image_url = sheet_service._convert_google_drive_link(image_url)

        # Har bir qatorni alohida ko'rsatish (quantity original string sifatida)
        lines = []
        for row in matched_rows:
            code_disp = row.get("code_original") or row.get("code") or user_code
            qty = row.get("quantity") or ""
            # Quantity ni original string sifatida saqlash (hech qanday o'zgartirishsiz)
            qty_str = str(qty) if qty is not None else ""
            lines.append(f"- {code_disp} — {qty_str}")
        
        collection = product_data.get("collection") or "N/A"
        date = product_data.get("date") or "N/A"
        original_code = product_data.get("original_code") or product_data.get("code") or user_code

        # Header va qatorlar
        header = f"📦 Model: {original_code}\n📁 Colleksiya: {collection}\n📅 Sana: {date}\n\nUmumiy qoldiq:\n"
        text = header + "\n".join(lines)

        # CONTENT natijasi uchun reply_markup (tugmalar)
        result_keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="⬅️ Orqaga",
                        callback_data="astatka_back"
                    ),
                    InlineKeyboardButton(
                        text="🏠 Asosiy menyu",
                        callback_data="menu_main"
                    )
                ]
            ]
        )

        # Rasm bilan yoki rasmisiz natija yuborish (rasm faqat kod bo'yicha qidirilganda chiqadi)
        # Natija CONTENT sifatida yuboriladi (reply_markup bilan)
        if image_url and image_url.strip():
            try:
                # Agar image_url bytes bo'lsa, BufferedInputFile ga o'rab yuborish
                if isinstance(image_url, bytes):
                    photo = BufferedInputFile(image_url, filename="image.jpg")
                    result_msg = await bot.send_photo(
                        chat_id=chat_id,
                        photo=photo,
                        caption=text,
                        reply_markup=result_keyboard
                    )
                else:
                    result_msg = await bot.send_photo(
                        chat_id=chat_id,
                        photo=image_url,
                        caption=text,
                        reply_markup=result_keyboard
                    )
            except Exception as photo_error:
                logger.error(f"Error sending photo: {photo_error}, sending text instead")
                result_msg = await bot.send_message(
                    chat_id,
                    text,
                    reply_markup=result_keyboard
                )
        else:
            result_msg = await bot.send_message(
                chat_id,
                text,
                reply_markup=result_keyboard
            )
        
        # Astatka natijasini CONTENT sifatida belgilash (hech qachon o'chirilmaydi)
        store_content_message(chat_id, result_msg.message_id)
        _store_result_message(chat_id, result_msg)
        await state.set_state(AstatkaStates.waiting_for_code_general)

    except Exception as e:
        logger.error(f"Error processing product code: {e}", exc_info=True)
        result_msg = await bot.send_message(
            chat_id,
            f"❌ Xatolik yuz berdi: {str(e)}\n\nIltimos, qayta urinib ko'ring."
        )
        _store_result_message(chat_id, result_msg)
        await state.set_state(AstatkaStates.waiting_for_code_general)


def make_collection_keyboard() -> InlineKeyboardMarkup:
    """Create collection selection keyboard"""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="0-start",
                    callback_data="collection_0-start"
                )
            ],
            [
                InlineKeyboardButton(
                    text="1-stage",
                    callback_data="collection_1-stage"
                )
            ],
            [
                InlineKeyboardButton(
                    text="2-middle",
                    callback_data="collection_2-middle"
                )
            ],
            [
                InlineKeyboardButton(
                    text="3-optimal",
                    callback_data="collection_3-optimal"
                )
            ],
            [
                InlineKeyboardButton(
                    text="4-top",
                    callback_data="collection_4-top"
                )
            ],
            [
                InlineKeyboardButton(
                    text="5-perfect",
                    callback_data="collection_5-perfect"
                )
            ],
            [
                InlineKeyboardButton(
                    text="6-exclusive",
                    callback_data="collection_6-exclusive"
                )
            ],
            [
                InlineKeyboardButton(
                    text="Плиссе 1-коллекция",
                    callback_data="collection_Плиссе 1-коллекция"
                )
            ],
            [
                InlineKeyboardButton(
                    text="Плиссе 2-коллекция",
                    callback_data="collection_Плиссе 2-коллекция"
                )
            ],
            [
                InlineKeyboardButton(
                    text="Плиссе 3-коллекция",
                    callback_data="collection_Плиссе 3-коллекция"
                )
            ],
            [
                InlineKeyboardButton(
                    text="Плиссе 4-коллекция",
                    callback_data="collection_Плиссе 4-коллекция"
                )
            ],
            [
                InlineKeyboardButton(
                    text="Турк лента 1 (ески турклар)",
                    callback_data="collection_Турк лента 1 (ески турклар)"
                )
            ],
            [
                InlineKeyboardButton(
                    text="Турк лента 2 (йанги турклар)",
                    callback_data="collection_Турк лента 2 (йанги турклар)"
                )
            ],
            [
                InlineKeyboardButton(
                    text="Ролло штор",
                    callback_data="collection_Ролло штор"
                )
            ],
            [
                InlineKeyboardButton(
                    text="Дикей",
                    callback_data="collection_Дикей"
                )
            ],
            [
                InlineKeyboardButton(
                    text="🔙 Orqaga",
                    callback_data="menu_astatka"
                )
            ],
            [
                InlineKeyboardButton(
                    text="🔙 Asosiy menyu",
                    callback_data="menu_main"
                )
            ]
        ]
    )


@router.callback_query(F.data == "astatka_collection")
async def callback_astatka_collection(callback_query: CallbackQuery, state: FSMContext, bot: Bot):
    """Start collection-based astatka mode - UI menu doim edit qilinadi"""
    await state.clear()
    chat_id = callback_query.message.chat.id
    
    # "Ma'lumot topilmadi" xabarini o'chirish
    await _delete_error_message(bot, chat_id)
    
    keyboard = make_collection_keyboard()
    menu_text = (
        "📁 <b>Kolleksiya bo'yicha bilish</b>\n\n"
        "Kolleksiyani tanlang:"
    )
    
    # UI menu doim edit qilinadi (yangi xabar yuborilmaydi)
    try:
        await bot.edit_message_text(
            chat_id=chat_id,
            message_id=callback_query.message.message_id,
            text=menu_text,
            reply_markup=keyboard
        )
        # Edit muvaffaqiyatli bo'lsa, menyu xabarini yangilash
        _store_menu_message(chat_id, callback_query.message)
        await callback_query.answer()
    except Exception:
        # Edit muvaffaqiyatsiz bo'lsa (masalan, xabar CONTENT bo'lsa), yangi menyu yuborish
        # Avvalgi menu xabarlarini tozalash
        await _delete_menu_message(bot, chat_id)
        
        # Yangi menyu yuborish
        menu_msg = await bot.send_message(
            chat_id=chat_id,
            text=menu_text,
            reply_markup=keyboard
        )
        _store_menu_message(chat_id, menu_msg)
        await callback_query.answer()


@router.callback_query(F.data.startswith("collection_"))
async def callback_collection_selected(callback_query: CallbackQuery, state: FSMContext, bot: Bot):
    """Handle collection selection - immediately search and show all products in collection"""
    collection_key = callback_query.data.replace("collection_", "")
    chat_id = callback_query.message.chat.id
    user_id = callback_query.from_user.id
    
    # Check if user is blocked
    if is_user_blocked(user_id):
        await callback_query.answer("❌ Siz bloklangan foydalanuvchisiz.", show_alert=True)
        return
    
    # Check user limit
    if not increment_user_request_count(user_id):
        await callback_query.answer("❌ Kunlik so'rovlar limitiga yetdingiz. Ertaga qayta urinib ko'ring.", show_alert=True)
        return
    
    # Hozirgi xabarni tekshirish - CONTENT bo'lsa o'chirilmaydi
    callback_text = callback_query.message.text or callback_query.message.caption or ""
    from services.message_utils import is_result_message_text
    
    # Agar hozirgi xabar CONTENT bo'lsa, faqat natija yuboriladi (menu o'chirilmaydi)
    if is_result_message_text(callback_text):
        # CONTENT xabar saqlanib qoladi, faqat natija yuboriladi
        pass
    else:
        # Hozirgi kategoriya menyusini o'chirish (natija yuborishdan OLDIN) - faqat agar CONTENT bo'lmasa
        await delete_message_safe(bot, chat_id, callback_query.message.message_id, callback_text)
    
    # Oldingi menu xabarlarini tozalash (faqat menu)
    await _delete_menu_message(bot, chat_id)
    
    try:
        # Kolleksiya bo'yicha barcha mahsulotlarni qidirish
        sheet_service = GoogleSheetService()
        products = await sheet_service.read_products()  # sheets1 dan barcha mahsulotlarni olish
        
        # Tanlangan kolleksiyaga tegishli qatorlarni topish
        matched = []
        for p in products:
            row_collection = p.get("collection", "")
            if normalize_collection(row_collection) == normalize_collection(collection_key):
                matched.append(p)
        
        # Record collection selection statistics (before checking if matched)
        from services.stats import record_collection_selection
        matched_count = len(matched) if matched else 0
        record_collection_selection(
            user_id,
            collection_key,
            found=bool(matched),
            username=callback_query.from_user.username,
            first_name=callback_query.from_user.first_name,
            matched_count=matched_count
        )
        
        # CONTENT natijasi uchun reply_markup (tugmalar)
        result_keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="⬅️ Orqaga",
                        callback_data="astatka_back"
                    ),
                    InlineKeyboardButton(
                        text="🏠 Asosiy menyu",
                        callback_data="menu_main"
                    )
                ]
            ]
        )

        if not matched:
            error_text = get_error_message_with_request(collection_key)
            result_msg = await bot.send_message(
                chat_id,
                error_text,
                reply_markup=result_keyboard
            )
            _store_error_message(chat_id, result_msg)
            await callback_query.answer()
            return
        
        # Har bir qatorni formatlash - faqat code — quantity (quantity original string sifatida)
        lines = []
        for p in matched:
            code_disp = p.get("code_original") or p.get("code") or ""
            qty = p.get("quantity") or ""
            # Quantity ni original string sifatida saqlash (hech qanday o'zgartirishsiz)
            qty_str = str(qty) if qty is not None else ""
            lines.append(f"- {code_disp} — {qty_str}")
        
        # Sana ni olish (birinchi topilgan qatordagi date)
        date_value = matched[0].get("date") or "N/A" if matched else "N/A"
        
        # Xabar formatini yaratish
        header = f"📁 Kolleksiya: {collection_key}\n📅 Sana: {date_value}\n\nTopilgan mahsulotlar:\n\n"
        text = header + "\n".join(lines)
        
        # CONTENT natijasi uchun reply_markup (tugmalar)
        result_keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="⬅️ Orqaga",
                        callback_data="astatka_back"
                    ),
                    InlineKeyboardButton(
                        text="🏠 Asosiy menyu",
                        callback_data="menu_main"
                    )
                ]
            ]
        )
        
        # Telegram xabar uzunligi cheklovini tekshirish (4096 belgi)
        if len(text) > 4096:
            # Bir nechta xabarga bo'lish
            chunk_size = 4000
            current_chunk = header
            first_chunk_sent = False
            result_msg = None
            
            for line in lines:
                if len(current_chunk) + len(line) + 1 > chunk_size:
                    if not first_chunk_sent:
                        result_msg = await bot.send_message(
                            chat_id,
                            current_chunk,
                            reply_markup=result_keyboard
                        )
                        first_chunk_sent = True
                    else:
                        await bot.send_message(
                            chat_id,
                            current_chunk
                        )
                    current_chunk = header
                current_chunk += line + "\n"
            
            if current_chunk != header:
                if not first_chunk_sent:
                    result_msg = await bot.send_message(
                        chat_id,
                        current_chunk,
                        reply_markup=result_keyboard
                    )
                else:
                    await bot.send_message(
                        chat_id,
                        current_chunk
                    )
        else:
            # Natija CONTENT sifatida yuboriladi (reply_markup bilan)
            result_msg = await bot.send_message(
                chat_id,
                text,
                reply_markup=result_keyboard
            )
        
        # Astatka natijasini CONTENT sifatida belgilash (hech qachon o'chirilmaydi)
        store_content_message(chat_id, result_msg.message_id)
        _store_result_message(chat_id, result_msg)
        await callback_query.answer()
        
    except Exception as e:
        logger.error(f"Error processing collection: {e}", exc_info=True)
        result_msg = await bot.send_message(
            chat_id,
            f"❌ Xatolik yuz berdi: {str(e)}\n\nIltimos, qayta urinib ko'ring."
        )
        _store_result_message(chat_id, result_msg)
        await callback_query.answer()


@router.callback_query(F.data == "astatka_similar_codes")
async def callback_astatka_similar_codes(callback_query: CallbackQuery, state: FSMContext, bot: Bot):
    """Start similar codes astatka mode - UI menu doim edit qilinadi"""
    await state.set_state(AstatkaStates.waiting_for_code_similar)
    chat_id = callback_query.message.chat.id
    
    # "Ma'lumot topilmadi" xabarini o'chirish
    await _delete_error_message(bot, chat_id)
    
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🔙 Orqaga",
                    callback_data="menu_astatka"
                )
            ],
            [
                InlineKeyboardButton(
                    text="🔙 Asosiy menyu",
                    callback_data="menu_main"
                )
            ]
        ]
    )
    
    menu_text = (
        "🔍 <b>O'xshash kodlar bo'yicha qoldiqni bilish</b>\n\n"
        "Kod yuboring:"
    )
    
    # UI menu doim edit qilinadi (yangi xabar yuborilmaydi)
    try:
        await bot.edit_message_text(
            chat_id=chat_id,
            message_id=callback_query.message.message_id,
            text=menu_text,
            reply_markup=keyboard
        )
        # Edit muvaffaqiyatli bo'lsa, menyu xabarini yangilash va state ga saqlash
        _store_menu_message(chat_id, callback_query.message)
        await state.update_data(bot_message_id=callback_query.message.message_id)
        await callback_query.answer()
    except Exception:
        # Edit muvaffaqiyatsiz bo'lsa (masalan, xabar CONTENT bo'lsa), yangi menyu yuborish
        # Avvalgi menu xabarlarini tozalash
        await _delete_menu_message(bot, chat_id)
        
        # Yangi menyu yuborish
        menu_msg = await bot.send_message(
            chat_id=chat_id,
            text=menu_text,
            reply_markup=keyboard
        )
        _store_menu_message(chat_id, menu_msg)
        await state.update_data(bot_message_id=menu_msg.message_id)
        await callback_query.answer()


def normalize_collection(value: str) -> str:
    """
    Normalize collection value for comparison:
    - lowercase
    - strip
    - multiple spaces to single space
    - ё → е
    """
    if not value:
        return ""
    value = str(value).lower()
    value = value.replace("ё", "е")
    value = " ".join(value.split())
    return value.strip()


def find_similar_codes(query: str, records: list) -> list:
    """
    Find records where code_normalized contains the query.
    
    Args:
        query: Search query (normalized and uppercased)
        records: List of product records from sheets1
        
    Returns:
        List of matched records
    """
    matched = []
    query_upper = query.strip().upper()
    
    for row in records:
        code_norm = row.get("code_normalized", "")
        if code_norm and query_upper in code_norm:
            matched.append(row)
    
    return matched


@router.message(AstatkaStates.waiting_for_code_similar)
async def process_similar_code_query(message: Message, state: FSMContext, bot: Bot):
    """Process similar code query and fetch data from Google Sheets"""
    chat_id = message.chat.id
    user_query = message.text.strip()
    
    # Foydalanuvchi xabarini o'chirish
    try:
        await message.delete()
    except Exception:
        pass
    
    # Bot xabarining message_id ni state dan olish
    state_data = await state.get_data()
    bot_message_id = state_data.get("bot_message_id")
    
    # Oldingi menu xabarlarini tozalash (faqat menu)
    await _delete_menu_message(bot, chat_id)
    
    try:
        # Foydalanuvchi kiritgan query ni normalizatsiya qilish
        query_normalized = user_query.strip().upper()
        if not query_normalized:
            error_text = "❌ Kod kiritilmadi. Iltimos, kod yuboring."
            if bot_message_id:
                try:
                    result_msg = await bot.edit_message_text(
                        chat_id=chat_id,
                        message_id=bot_message_id,
                        text=error_text
                    )
                    _store_result_message(chat_id, result_msg)
                except Exception:
                    result_msg = await bot.send_message(chat_id, error_text)
                    _store_result_message(chat_id, result_msg)
            else:
                result_msg = await bot.send_message(chat_id, error_text)
                _store_result_message(chat_id, result_msg)
            await state.set_state(AstatkaStates.waiting_for_code_similar)
            return
        
        # sheets1 dan barcha mahsulotlarni olish
        sheet_service = GoogleSheetService()
        products = await sheet_service.read_products()
        
        # O'xshash kodlarni topish
        matched = find_similar_codes(query_normalized, products)
        
        # CONTENT natijasi uchun reply_markup (tugmalar)
        result_keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="⬅️ Orqaga",
                        callback_data="astatka_back"
                    ),
                    InlineKeyboardButton(
                        text="🏠 Asosiy menyu",
                        callback_data="menu_main"
                    )
                ]
            ]
        )

        if not matched:
            error_text = get_error_message_with_request(user_query)
            # Bot xabarini edit qilish
            if bot_message_id:
                try:
                    result_msg = await bot.edit_message_text(
                        chat_id=chat_id,
                        message_id=bot_message_id,
                        text=error_text,
                        reply_markup=result_keyboard
                    )
                    _store_error_message(chat_id, result_msg)
                except Exception:
                    # Edit muvaffaqiyatsiz bo'lsa, yangi xabar yuborish
                    result_msg = await bot.send_message(
                        chat_id,
                        error_text,
                        reply_markup=result_keyboard
                    )
                    _store_error_message(chat_id, result_msg)
            else:
                result_msg = await bot.send_message(
                    chat_id,
                    error_text,
                    reply_markup=result_keyboard
                )
                _store_error_message(chat_id, result_msg)
            await state.set_state(AstatkaStates.waiting_for_code_similar)
            return
        
        # Sana ni olish (birinchi topilgan qatordagi date)
        date_value = matched[0].get("date") or "N/A"
        
        # Har bir qatorni formatlash - faqat code — quantity
        lines = []
        for p in matched:
            code_disp = p.get("code_original") or p.get("code") or ""
            qty = p.get("quantity") or ""
            # Quantity ni original string sifatida saqlash (hech qanday o'zgartirishsiz)
            qty_str = str(qty) if qty is not None else ""
            lines.append(f"- {code_disp} — {qty_str}")
        
        # Xabar formatini yaratish
        header = f"📦 Model: {user_query}\n📅 Sana: {date_value}\n\nUmumiy qoldiq:\n"
        text = header + "\n".join(lines)
        
        # CONTENT natijasi uchun reply_markup (tugmalar)
        result_keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="⬅️ Orqaga",
                        callback_data="astatka_back"
                    ),
                    InlineKeyboardButton(
                        text="🏠 Asosiy menyu",
                        callback_data="menu_main"
                    )
                ]
            ]
        )
        
        # Telegram xabar uzunligi cheklovini tekshirish (4096 belgi)
        if len(text) > 4096:
            # Bir nechta xabarga bo'lish
            chunk_size = 4000
            current_chunk = header
            first_chunk_sent = False
            result_msg = None
            
            for line in lines:
                if len(current_chunk) + len(line) + 1 > chunk_size:
                    if not first_chunk_sent:
                        result_msg = await bot.send_message(
                            chat_id,
                            current_chunk,
                            reply_markup=result_keyboard
                        )
                        first_chunk_sent = True
                    else:
                        await bot.send_message(chat_id, current_chunk)
                    current_chunk = line + "\n"
                else:
                    current_chunk += line + "\n"
            
            # Oxirgi qismni yuborish
            if current_chunk.strip() != header.strip():
                if not first_chunk_sent:
                    result_msg = await bot.send_message(
                        chat_id,
                        current_chunk,
                        reply_markup=result_keyboard
                    )
                else:
                    await bot.send_message(chat_id, current_chunk)
        else:
            # Natija CONTENT sifatida yuboriladi (reply_markup bilan)
            result_msg = await bot.send_message(
                chat_id,
                text,
                reply_markup=result_keyboard
            )
        
        # Astatka natijasini CONTENT sifatida belgilash (hech qachon o'chirilmaydi)
        if result_msg:
            store_content_message(chat_id, result_msg.message_id)
        _store_result_message(chat_id, result_msg)
        
        # Foydalanuvchi xabarini o'chirish
        try:
            await message.delete()
        except Exception as e:
            logger.warning(f"Could not delete user message: {e}")
        
        await state.set_state(AstatkaStates.waiting_for_code_similar)
        
    except Exception as e:
        logger.error(f"Error processing similar code query: {e}", exc_info=True)
        result_msg = await bot.send_message(
            chat_id,
            f"❌ Xatolik yuz berdi: {str(e)}\n\nIltimos, qayta urinib ko'ring."
        )
        _store_result_message(chat_id, result_msg)
        await state.set_state(AstatkaStates.waiting_for_code_similar)


# --- astatka_back tugma handleri (CONTENT natijalaridan orqaga qaytish) ---
@router.callback_query(F.data == "astatka_back")
async def on_astatka_back(callback_query: CallbackQuery, bot: Bot, state: FSMContext):
    """
    Astatka natijalaridan orqaga qaytish: Astatka menyusiga qaytadi.
    CONTENT xabar saqlanib qoladi, faqat menyu ko'rsatiladi.
    "Mahsulot topilmadi" xabari edit bo'lib o'chadi.
    """
    await state.clear()
    chat_id = callback_query.message.chat.id
    
    # Hozirgi xabarni tekshirish
    callback_text = callback_query.message.text or callback_query.message.caption or ""
    from services.message_utils import is_result_message_text
    
    keyboard = make_astatka_menu_keyboard()
    menu_text = (
        "🟩 <b>Astatka</b>\n\n"
        "Qanday usulda qidirmoqchisiz?"
    )
    
    # "Mahsulot topilmadi" xabari error message, edit qilinishi kerak
    if callback_text and ("Bu mahsulot topilmadi" in callback_text or "Ma'lumot topilmadi" in callback_text or "Hech qanday mahsulot topilmadi" in callback_text):
        # Error xabarni edit qilib Astatka menyusiga o'zgartirish
        try:
            await bot.edit_message_text(
                chat_id=chat_id,
                message_id=callback_query.message.message_id,
                text=menu_text,
                reply_markup=keyboard
            )
            _store_menu_message(chat_id, callback_query.message)
            await callback_query.answer()
            return
        except Exception:
            # Edit muvaffaqiyatsiz bo'lsa, yangi menyu yuborish va eski xabarni o'chirish
            try:
                await bot.delete_message(chat_id=chat_id, message_id=callback_query.message.message_id)
            except Exception:
                pass
            await _delete_menu_message(bot, chat_id)
            menu_msg = await bot.send_message(
                chat_id=chat_id,
                text=menu_text,
                reply_markup=keyboard
            )
            _store_menu_message(chat_id, menu_msg)
            await callback_query.answer()
            return
    
    # CONTENT xabar saqlanib qoladi, faqat menyu ko'rsatiladi
    # Yangi menyu yuborish (CONTENT xabar saqlanib qoladi)
    menu_msg = await bot.send_message(
        chat_id=chat_id,
        text=menu_text,
        reply_markup=keyboard
    )
    _store_menu_message(chat_id, menu_msg)
    
    await callback_query.answer()


# --- BACK tugma handleri (hamma joyda bitta qadam orqaga) ---
@router.callback_query(F.data.in_(["BACK", "BACK_COLL"]))
async def on_back(callback_query: CallbackQuery, bot: Bot, state: FSMContext):
    """
    Astatka bo'limidan chiqish: CONTENT xabarlar saqlanib qoladi, faqat MENU o'zgaradi (1 step back).
    """
    await state.clear()
    chat_id = callback_query.message.chat.id
    
    # Hozirgi xabarni tekshirish - CONTENT bo'lsa o'chirilmaydi
    callback_text = callback_query.message.text or callback_query.message.caption or ""
    from services.message_utils import is_result_message_text, store_main_menu_message
    
    # Agar hozirgi xabar CONTENT bo'lsa, faqat yangi menu yuboriladi
    if is_result_message_text(callback_text):
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="🟩 Astatka",
                        callback_data="menu_astatka"
                    )
                ],
                [
                    InlineKeyboardButton(
                        text="🟥 AI Generatsiya",
                        callback_data="menu_ai_generate"
                    )
                ],
                [
                    InlineKeyboardButton(
                        text="❓ Savol berish",
                        callback_data="menu_questions"
                    )
                ]
            ]
        )
        text = (
            "👋 Assalomu alaykum! Botga xush kelibsiz.\n\n"
            "Quyidagi menyulardan birini tanlang:"
        )
        sent = await bot.send_message(chat_id, text, reply_markup=keyboard)
        store_main_menu_message(chat_id, sent.message_id)
        await callback_query.answer()
        return
    
    # Agar menu bo'lsa, o'chirish yoki edit qilish
    # Hozirgi ekranni o'chirish (1 step back uchun) - faqat agar CONTENT bo'lmasa
    await delete_message_safe(bot, chat_id, callback_query.message.message_id, callback_text)
    
    # Oldingi menu xabarlarini tozalash (faqat menu)
    await _delete_menu_message(bot, chat_id)
    
    # Asosiy menyuni yuborish
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🟩 Astatka",
                    callback_data="menu_astatka"
                )
            ],
            [
                InlineKeyboardButton(
                    text="🟥 AI Generatsiya",
                    callback_data="menu_ai_generate"
                )
            ],
            [
                InlineKeyboardButton(
                    text="❓ Savol berish",
                    callback_data="menu_questions"
                )
            ]
        ]
    )
    text = (
        "👋 Assalomu alaykum! Botga xush kelibsiz.\n\n"
        "Quyidagi menyulardan birini tanlang:"
    )
    sent = await bot.send_message(chat_id, text, reply_markup=keyboard)
    store_main_menu_message(chat_id, sent.message_id)
    
    await callback_query.answer()
