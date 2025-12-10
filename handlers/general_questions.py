import logging
from typing import Optional

from aiogram import F, Router, Bot
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from services.ai_service import get_openai_service
from handlers.start import make_main_menu_keyboard

logger = logging.getLogger(__name__)

router = Router()


class QuestionStates(StatesGroup):
    waiting_for_question = State()


def question_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🔙 Orqaga", callback_data="questions_back"),
            ]
        ]
    )


@router.callback_query(F.data == "menu_questions")
async def callback_questions(callback_query: CallbackQuery, state: FSMContext, bot: Bot):
    # FAQAT QuestionState ishlasin, boshqa statelarga tegilmasin
    await state.set_state(QuestionStates.waiting_for_question)
    
    # Savol-javob xabarlari ro'yxatini boshlash
    await state.update_data(question_message_ids=[])
    
    text = "❓ Savolingizni yozing."
    chat_id = callback_query.message.chat.id

    # UI menu doim edit qilinadi (yangi xabar yuborilmaydi)
    try:
        await bot.edit_message_text(
            chat_id=chat_id,
            message_id=callback_query.message.message_id,
            text=text,
            reply_markup=question_keyboard()
        )
        # "Savolingizni yozing" xabar ID sini track qilish
        data = await state.get_data()
        question_message_ids = data.get("question_message_ids", [])
        question_message_ids.append(callback_query.message.message_id)
        await state.update_data(question_message_ids=question_message_ids)
        await callback_query.answer()
    except Exception:
        # Edit muvaffaqiyatsiz bo'lsa (masalan, xabar CONTENT bo'lsa), yangi menyu yuborish
        sent = await bot.send_message(
            chat_id=chat_id,
            text=text,
            reply_markup=question_keyboard()
        )
        # "Savolingizni yozing" xabar ID sini track qilish
        data = await state.get_data()
        question_message_ids = data.get("question_message_ids", [])
        question_message_ids.append(sent.message_id)
        await state.update_data(question_message_ids=question_message_ids)
        await callback_query.answer()


@router.message(QuestionStates.waiting_for_question, F.text)
async def handle_text_question(message: Message, state: FSMContext, bot: Bot):
    await _process_question(message, state=state, bot=bot, text=message.text)


@router.message(QuestionStates.waiting_for_question)
async def handle_invalid_question(message: Message):
    await message.answer("❌ Savolingizni matn ko'rinishida yuboring.")


async def _process_question(message: Message, state: FSMContext, bot: Bot, text: Optional[str] = None):
    chat_id = message.chat.id
    
    try:
        # Foydalanuvchi xabarini saqlash (o'chirilmaydi)
        # Foydalanuvchi savolini chatda qoldiramiz
        
        # Foydalanuvchi savol xabar ID sini track qilish
        data = await state.get_data()
        question_message_ids = data.get("question_message_ids", [])
        question_message_ids.append(message.message_id)
        await state.update_data(question_message_ids=question_message_ids)
        
        # "Ishlanmoqda..." xabarini yuborish
        waiting_msg = await bot.send_message(
            chat_id=chat_id,
            text="⏳ Savolingiz ishlanmoqda, iltimos kuting..."
        )
        waiting_message_id = waiting_msg.message_id
        
        # Waiting message ID ni ham track qilish
        question_message_ids.append(waiting_message_id)
        await state.update_data(question_message_ids=question_message_ids)

        try:
            ai_service = get_openai_service()
        except ValueError:
            # Waiting xabarini o'chirish va xatolik xabarini yuborish
            try:
                await bot.delete_message(chat_id=chat_id, message_id=waiting_message_id)
                question_message_ids.remove(waiting_message_id)
            except Exception:
                pass
            
            error_msg = await bot.send_message(
                chat_id=chat_id,
                text="❌ OPENAI_API_KEY sozlanmagan. Admin bilan bog'laning.",
                reply_markup=question_keyboard()
            )
            question_message_ids.append(error_msg.message_id)
            await state.update_data(question_message_ids=question_message_ids)
            await state.set_state(QuestionStates.waiting_for_question)
            return

        try:
            response_text = await ai_service.ai_generate_answer(text=text)
        except Exception as exc:
            logger.error("Savolga javob generatsiyasida xatolik: %s", exc, exc_info=True)
            # Waiting xabarini o'chirish va xatolik xabarini yuborish
            try:
                await bot.delete_message(chat_id=chat_id, message_id=waiting_message_id)
                question_message_ids.remove(waiting_message_id)
            except Exception:
                pass
            
            error_msg = await bot.send_message(
                chat_id=chat_id,
                text="❌ AI javob berishda xatolik yuz berdi. Keyinroq urinib ko'ring.",
                reply_markup=question_keyboard()
            )
            question_message_ids.append(error_msg.message_id)
            await state.update_data(question_message_ids=question_message_ids)
            await state.set_state(QuestionStates.waiting_for_question)
            return

        # Waiting xabarini o'chirish
        try:
            await bot.delete_message(chat_id=chat_id, message_id=waiting_message_id)
            question_message_ids.remove(waiting_message_id)
        except Exception:
            pass

        # AI javobini YANGI xabar sifatida yuborish (EDIT emas)
        result_msg = await bot.send_message(
            chat_id=chat_id,
            text=response_text or "❗️ Javob olinmadi.",
            reply_markup=question_keyboard()
        )
        
        # AI javob xabar ID sini track qilish
        question_message_ids.append(result_msg.message_id)
        await state.update_data(question_message_ids=question_message_ids)
        
        # State ni qayta waiting_for_question holatiga qaytarish (ketma-ket savollar uchun)
        await state.set_state(QuestionStates.waiting_for_question)
        
    except Exception as exc:
        logger.error("Savolni qayta ishlashda xatolik: %s", exc, exc_info=True)
        # Xatolik bo'lsa ham state ni qayta tiklash
        try:
            await state.set_state(QuestionStates.waiting_for_question)
        except Exception:
            pass
    finally:
        # Har doim state ni waiting_for_question holatiga qaytarish (xatolik bo'lsa ham)
        # Bu "Update is not handled" muammosini oldini oladi
        try:
            current_state = await state.get_state()
            if current_state != QuestionStates.waiting_for_question:
                await state.set_state(QuestionStates.waiting_for_question)
        except Exception:
            pass


@router.callback_query(F.data == "questions_back")
async def callback_questions_back(callback_query: CallbackQuery, state: FSMContext, bot: Bot):
    """Orqaga bosilganda: Barcha savol-javob xabarlarini o'chirish va state ni tozalash"""
    chat_id = callback_query.message.chat.id
    
    # Track qilingan barcha xabarlarni olish
    data = await state.get_data()
    question_message_ids = data.get("question_message_ids", [])
    
    # Hozirgi xabar ID sini ham ro'yxatga qo'shish (agar yo'q bo'lsa)
    current_msg_id = callback_query.message.message_id
    if current_msg_id not in question_message_ids:
        question_message_ids.append(current_msg_id)
    
    # Barcha track qilingan xabarlarni o'chirish (foydalanuvchi savollari, AI javoblari, "Savolingizni yozing" xabari)
    for msg_id in question_message_ids:
        try:
            await bot.delete_message(chat_id=chat_id, message_id=msg_id)
        except Exception:
            # Xabar allaqachon o'chirilgan yoki o'chirib bo'lmaydi
            pass
    
    # State ni tozalash
    await state.clear()
    
    # Asosiy menyuni yangi xabar sifatida yuborish
    from services.admin_utils import is_any_admin
    user_id = callback_query.from_user.id
    keyboard = make_main_menu_keyboard(user_id)
    
    menu_text = (
        "👋 Assalomu alaykum! Botga xush kelibsiz.\n\n"
        "Quyidagi menyulardan birini tanlang:"
    )
    
    from services.message_utils import store_main_menu_message
    sent = await bot.send_message(
        chat_id=chat_id,
        text=menu_text,
        reply_markup=keyboard
    )
    store_main_menu_message(chat_id, sent.message_id)
    
    await callback_query.answer()

