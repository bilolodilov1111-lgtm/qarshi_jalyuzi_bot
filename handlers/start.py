from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.exceptions import TelegramBadRequest

from services.message_utils import delete_message_safe, store_main_menu_message, delete_main_menu_message
from services.admin_utils import is_any_admin

router = Router()

def make_main_menu_keyboard(user_id: int = None) -> InlineKeyboardMarkup:
    """Create main menu keyboard with optional admin panel button"""
    keyboard_buttons = [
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
        ],
        [
            InlineKeyboardButton(
                text="📷 Modellar rasmi",
                callback_data="menu_model_images"
            )
        ]
    ]
    
    # Add admin panel button if user is admin
    if user_id and is_any_admin(user_id):
        keyboard_buttons.append([
            InlineKeyboardButton(
                text="🛠 Admin panel",
                callback_data="admin_panel"
            )
        ])
    
    return InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)

@router.message(Command("start"))
async def cmd_start(message: Message):
    """Handle /start command and show main menu"""
    user_id = message.from_user.id
    keyboard = make_main_menu_keyboard(user_id)

    sent = await message.answer(
        "👋 Assalomu alaykum! Botga xush kelibsiz.\n\n"
        "Quyidagi menyulardan birini tanlang:",
        reply_markup=keyboard
    )

    # Yangi menyu xabarini saqlash
    store_main_menu_message(message.chat.id, sent.message_id)


@router.callback_query(F.data == "menu_main")
async def callback_main_menu(callback_query: CallbackQuery, state: FSMContext, bot: Bot):
    """Return to main menu - CONTENT xabarlar edit qilinmaydi"""
    await state.clear()

    chat_id = callback_query.message.chat.id
    from services.message_utils import is_result_message_text
    
    user_id = callback_query.from_user.id
    keyboard = make_main_menu_keyboard(user_id)

    menu_text = (
        "👋 Assalomu alaykum! Botga xush kelibsiz.\n\n"
        "Quyidagi menyulardan birini tanlang:"
    )

    # Hozirgi xabarni tekshirish - CONTENT bo'lsa edit QILINMAYDI
    callback_text = callback_query.message.text or callback_query.message.caption or ""
    
    # "Mahsulot topilmadi" xabari error message, edit qilinishi kerak
    if callback_text and ("Bu mahsulot topilmadi" in callback_text or "Ma'lumot topilmadi" in callback_text or "Hech qanday mahsulot topilmadi" in callback_text):
        # Error xabarni edit qilib asosiy menyuga o'zgartirish
        try:
            await bot.edit_message_text(
                chat_id=chat_id,
                message_id=callback_query.message.message_id,
                text=menu_text,
                reply_markup=keyboard
            )
            store_main_menu_message(chat_id, callback_query.message.message_id)
            await callback_query.answer()
            return
        except Exception:
            # Edit muvaffaqiyatsiz bo'lsa, yangi menyu yuborish va eski xabarni o'chirish
            try:
                await bot.delete_message(chat_id=chat_id, message_id=callback_query.message.message_id)
            except Exception:
                pass
            await delete_main_menu_message(bot, chat_id)
            sent = await bot.send_message(
                chat_id=chat_id,
                text=menu_text,
                reply_markup=keyboard
            )
            store_main_menu_message(chat_id, sent.message_id)
            await callback_query.answer()
            return
    
    # Agar hozirgi xabar CONTENT bo'lsa, edit qilmaslik (YANGI xabar yuborish)
    if is_result_message_text(callback_text):
        # CONTENT xabar saqlanib qoladi, faqat yangi menyu yuboriladi
        # Eski UI MENU xabari (agar mavjud bo'lsa) o'chirish
        await delete_main_menu_message(bot, chat_id)
        
        # YANGI asosiy menyu send_message orqali YANGI XABAR bo'lib chiqadi
        sent = await bot.send_message(
            chat_id=chat_id,
            text=menu_text,
            reply_markup=keyboard
        )
        store_main_menu_message(chat_id, sent.message_id)
        await callback_query.answer()
        return
    
    # Agar menu bo'lsa, edit qilishga urinish (afzal)
    from services.message_utils import get_main_menu_message_id
    main_menu_id = get_main_menu_message_id(chat_id)
    if main_menu_id and main_menu_id == callback_query.message.message_id:
        # Hozirgi xabar asosiy menyu bo'lsa, edit qilish
        try:
            await bot.edit_message_text(
                chat_id=chat_id,
                message_id=callback_query.message.message_id,
                text=menu_text,
                reply_markup=keyboard
            )
            # Edit muvaffaqiyatli bo'lsa, menyu xabarini yangilash
            store_main_menu_message(chat_id, callback_query.message.message_id)
            await callback_query.answer()
            return
        except Exception:
            # Edit muvaffaqiyatsiz bo'lsa, yangi menyu yuborish
            pass
    
    # Avvalgi asosiy menyu xabarini o'chirish
    await delete_main_menu_message(bot, chat_id)
    
    # Yangi menyu yuborish
    sent = await bot.send_message(
        chat_id=chat_id,
        text=menu_text,
        reply_markup=keyboard
    )
    store_main_menu_message(chat_id, sent.message_id)
    await callback_query.answer()

