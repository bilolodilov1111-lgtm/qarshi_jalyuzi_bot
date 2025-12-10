import logging
import asyncio

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    Message,
)
from aiogram.exceptions import TelegramBadRequest

from services.google_sheet import GoogleSheetService
from services.product_utils import normalize_code
from handlers.start import make_main_menu_keyboard

logger = logging.getLogger(__name__)

router = Router()

# Menu xabarlarni track qilish (Astatka kabi)
_MENU_MESSAGES: dict[int, int] = {}


class ModelImageStates(StatesGroup):
    ModelImageMenu = State()
    SingleModelImage = State()
    SimilarModelImages = State()


def back_keyboard() -> InlineKeyboardMarkup:
    """Orqaga tugmasi - Modellar rasmi menyusiga qaytaradi"""
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="⬅️ Orqaga", callback_data="model_images_back")]]
    )


def menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🖼 Bitta model rasmi", callback_data="model_single")],
            [InlineKeyboardButton(text="📸 O'xshash modelllar", callback_data="model_similar")],
            [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="model_images_back")],
        ]
    )


def _store_menu_message(chat_id: int, message_obj):
    """Yangi menu xabarini store qilish (Astatka kabi)"""
    if message_obj and hasattr(message_obj, "message_id"):
        _MENU_MESSAGES[chat_id] = message_obj.message_id


async def _delete_menu_message(bot: Bot, chat_id: int):
    """Menu xabarini o'chirish (Astatka kabi)"""
    msg_id = _MENU_MESSAGES.get(chat_id)
    if not msg_id:
        return
    
    try:
        await bot.delete_message(chat_id, msg_id)
    except TelegramBadRequest:
        try:
            await bot.edit_message_reply_markup(chat_id, msg_id, reply_markup=None)
        except TelegramBadRequest:
            pass
    except Exception as e:
        logger.warning(f"Delete menu message failed: {e}")
    finally:
        _MENU_MESSAGES.pop(chat_id, None)


def result_keyboard() -> InlineKeyboardMarkup:
    """Natija uchun keyboard - Orqaga va Asosiy menyu"""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="⬅️ Orqaga", callback_data="model_images_back"),
                InlineKeyboardButton(text="🏠 Asosiy menyu", callback_data="menu_main"),
            ]
        ]
    )




@router.callback_query(F.data == "menu_model_images")
async def callback_model_images_menu(callback_query: CallbackQuery, state: FSMContext, bot: Bot):
    """Modellar rasmi bo'limiga kirish - UI menu doim edit qilinadi"""
    await state.set_state(ModelImageStates.ModelImageMenu)
    
    text = "📷 Modellar rasmi\n\nQuyidagi bo'limlardan birini tanlang:"
    chat_id = callback_query.message.chat.id
    
    # UI menu doim edit qilinadi (yangi xabar yuborilmaydi)
    try:
        await bot.edit_message_text(
            chat_id=chat_id,
            message_id=callback_query.message.message_id,
            text=text,
            reply_markup=menu_keyboard()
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
            text=text,
            reply_markup=menu_keyboard()
        )
        _store_menu_message(chat_id, menu_msg)
        await callback_query.answer()


@router.callback_query(F.data == "model_single")
async def callback_single_model(callback_query: CallbackQuery, state: FSMContext, bot: Bot):
    """Bitta model rasmi bo'limiga kirish - UI menu doim edit qilinadi"""
    await state.set_state(ModelImageStates.SingleModelImage)
    
    text = "🖼 Bitta model rasmi\n\nModel kodini yuboring:"
    chat_id = callback_query.message.chat.id
    
    # UI menu doim edit qilinadi (yangi xabar yuborilmaydi)
    try:
        await bot.edit_message_text(
            chat_id=chat_id,
            message_id=callback_query.message.message_id,
            text=text,
            reply_markup=back_keyboard()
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
            text=text,
            reply_markup=back_keyboard()
        )
        _store_menu_message(chat_id, menu_msg)
        await state.update_data(bot_message_id=menu_msg.message_id)
        await callback_query.answer()


@router.message(ModelImageStates.SingleModelImage, F.text)
async def process_single_model_code(message: Message, state: FSMContext, bot: Bot):
    """Bitta model kodini qayta ishlash - Astatkadagi qidiruv logikasi bilan"""
    user_raw = message.text.strip()
    chat_id = message.chat.id
    
    # 1. Foydalanuvchi xabarini o'chirish
    try:
        await message.delete()
    except Exception:
        pass
    
    # 2. Bot xabarining message_id ni state dan olish va o'chirish
    state_data = await state.get_data()
    bot_message_id = state_data.get("bot_message_id")
    if bot_message_id:
        try:
            await bot.delete_message(chat_id=chat_id, message_id=bot_message_id)
        except Exception:
            pass
    
    # 3. Oldingi menu xabarlarini tozalash (faqat menu)
    await _delete_menu_message(bot, chat_id)
    
    try:
        # 4. Model kodini normalizatsiya qilish (Astatka kabi - normalize_code funksiyasini ishlat)
        user_code_norm = normalize_code(user_raw or "")
        
        if not user_code_norm:
            error_text = "❌ Bu model topilmadi. Kodni tekshirib qayta urinib ko'ring."
            await bot.send_message(
                chat_id=chat_id,
                text=error_text,
                reply_markup=result_keyboard()
            )
            return
        
        sheet_service = GoogleSheetService()
        await sheet_service._ensure_client()
        
        # 5. Sheets2 dan model va rasm mavjudligini tekshirish (Astatkadagi get_product_data logikasi)
        def _find_best_matching_model():
            """
            Astatkadagi get_product_data logikasini qayta ishlat:
            - Exact match (eng yuqori prioritet)
            - startswith
            - endswith  
            - contains
            """
            try:
                spreadsheet = sheet_service.client.open_by_key(sheet_service.sheet_id)
                worksheet = spreadsheet.worksheet(sheet_service.images_sheet_name)
                raw_values = worksheet.get_all_values()
                if not raw_values or len(raw_values) < 2:
                    return None, None, None
                
                headers = raw_values[0]
                code_idx = None
                image_idx = None
                
                for idx, header in enumerate(headers):
                    header_lower = (header or "").strip().lower()
                    if header_lower == "code":
                        code_idx = idx
                    elif header_lower in ["image_url", "imageurl", "image url", "image"]:
                        image_idx = idx
                
                if code_idx is None:
                    return None, None, None
                
                # Barcha mos keladigan modellarni topish (Astatka kabi 4 ta shart)
                matched_models = []
                
                for row in raw_values[1:]:
                    if code_idx >= len(row):
                        continue
                    code_value = row[code_idx] if code_idx < len(row) else ""
                    if not code_value:
                        continue
                    
                    # Sheet'dagi kodni normalizatsiya qilish
                    code_original = code_value.strip()
                    sheet_code_norm = normalize_code(code_original)
                    
                    if not sheet_code_norm:
                        continue
                    
                    # Universal qidiruv qoidasi - 4 ta shartdan biri bajarilsa kifoya (Astatka kabi)
                    match_priority = None  # 1=exact, 2=startswith, 3=endswith, 4=contains
                    
                    # Shart 1: Exact match (eng yuqori prioritet)
                    if sheet_code_norm == user_code_norm:
                        match_priority = 1
                    # Shart 2: startswith
                    elif sheet_code_norm.startswith(user_code_norm):
                        match_priority = 2
                    # Shart 3: endswith
                    elif sheet_code_norm.endswith(user_code_norm):
                        match_priority = 3
                    # Shart 4: contains
                    elif user_code_norm in sheet_code_norm:
                        match_priority = 4
                    
                    if match_priority:
                        # Rasmni olish
                        image_url = ""
                        if image_idx is not None and image_idx < len(row):
                            image_url = (row[image_idx] or "").strip()
                        
                        matched_models.append({
                            'code_original': code_original,
                            'code_normalized': sheet_code_norm,
                            'image_url': image_url,
                            'priority': match_priority
                        })
                
                if not matched_models:
                    return None, None, None
                
                # ENG MOS KELADIGAN BITTA MODELNI TANLASH (prioritet bo'yicha tartiblash)
                # 1. Exact match
                # 2. startswith (qisqa kodlar uchun)
                # 3. endswith
                # 4. contains
                matched_models.sort(key=lambda x: (x['priority'], len(x['code_normalized'])))
                best_match = matched_models[0]
                
                return best_match['code_original'], best_match['code_normalized'], best_match['image_url']
                
            except Exception as e:
                logger.error(f"Error finding model: {e}")
                return None, None, None
        
        found_code_original, found_code_norm, image_url = await asyncio.to_thread(_find_best_matching_model)
        
        # 6. 3 ta holatni tekshirish
        
        # ❌ MODEL TOPILMADI
        if found_code_original is None:
            error_text = "❌ Bu model topilmadi. Kodni tekshirib qayta urinib ko'ring."
            await bot.send_message(
                chat_id=chat_id,
                text=error_text,
                reply_markup=result_keyboard()
            )
            return
        
        # ✅ MODEL BOR + RASM BOR
        if image_url:
            # Google Drive linkini formatlash
            converted_url = sheet_service._convert_google_drive_link(image_url)
            
            # 1 TA RASM yubor, caption: faqat model kodi (original)
            await bot.send_photo(
                chat_id=chat_id,
                photo=converted_url,
                caption=found_code_original,
                reply_markup=result_keyboard()
            )
        
        # ⚠️ MODEL BOR, LEKIN RASM YO'Q
        else:
            warning_text = "⚠️ Bu model uchun rasm mavjud emas."
            await bot.send_message(
                chat_id=chat_id,
                text=warning_text,
                reply_markup=result_keyboard()
            )
    
    except Exception as exc:
        logger.error(f"Error processing single model code: {exc}", exc_info=True)
        error_text = "❌ Xatolik yuz berdi."
        await bot.send_message(
            chat_id=chat_id,
            text=error_text,
            reply_markup=result_keyboard()
        )


@router.callback_query(F.data == "model_similar")
async def callback_similar_models(callback_query: CallbackQuery, state: FSMContext, bot: Bot):
    """O'xshash modellar bo'limiga kirish - UI menu doim edit qilinadi"""
    await state.set_state(ModelImageStates.SimilarModelImages)
    chat_id = callback_query.message.chat.id
    
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="⬅️ Orqaga", callback_data="model_images_back")]]
    )
    
    menu_text = (
        "📸 O'xshash modelllar\n\n"
        "Model kodini yuboring:"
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


@router.message(ModelImageStates.SimilarModelImages, F.text)
async def process_similar_models_code(message: Message, state: FSMContext, bot: Bot):
    """O'xshash modellar kodini qayta ishlash"""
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
        # Foydalanuvchi kiritgan query ni normalizatsiya qilish (Astatka kabi)
        query_normalized = normalize_code(user_query)
        if not query_normalized:
            error_text = "❌ O'xshash modelllar topilmadi"
            if bot_message_id:
                try:
                    await bot.edit_message_text(
                        chat_id=chat_id,
                        message_id=bot_message_id,
                        text=error_text,
                        reply_markup=result_keyboard()
                    )
                except Exception:
                    await bot.send_message(chat_id, error_text, reply_markup=result_keyboard())
            else:
                await bot.send_message(chat_id, error_text, reply_markup=result_keyboard())
            await state.set_state(ModelImageStates.SimilarModelImages)
            return
        
        sheet_service = GoogleSheetService()
        await sheet_service._ensure_client()
        
        # Sheets2 dan barcha modellarni olish va o'xshash kodlarni topish (Astatka kabi)
        def _find_all_matching_models():
            try:
                spreadsheet = sheet_service.client.open_by_key(sheet_service.sheet_id)
                worksheet = spreadsheet.worksheet(sheet_service.images_sheet_name)
                raw_values = worksheet.get_all_values()
                if not raw_values or len(raw_values) < 2:
                    return []
                
                headers = raw_values[0]
                code_idx = None
                image_idx = None
                
                for idx, header in enumerate(headers):
                    header_lower = (header or "").strip().lower()
                    if header_lower == "code":
                        code_idx = idx
                    elif header_lower in ["image_url", "imageurl", "image url", "image"]:
                        image_idx = idx
                
                if code_idx is None:
                    return []
                
                matching_models = []
                for row in raw_values[1:]:
                    if code_idx >= len(row):
                        continue
                    code_value = row[code_idx] if code_idx < len(row) else ""
                    if not code_value:
                        continue
                    
                    # Normalizatsiya qilish va o'xshashlikni tekshirish (Astatka kabi)
                    code_norm = normalize_code(code_value)
                    # Kod boshlanishi baza kod bilan mos bo'lsin (query_normalized in code_norm)
                    if code_norm and query_normalized in code_norm:
                        # Model topildi
                        image_url = ""
                        if image_idx is not None and image_idx < len(row):
                            image_url = (row[image_idx] or "").strip()
                        
                        # Original kodni saqlash (display uchun)
                        code_original = code_value.strip()
                        matching_models.append((code_original, code_norm, image_url))
                
                return matching_models
            except Exception as e:
                logger.error(f"Error finding matching models: {e}")
                return []
        
        matching_models = await asyncio.to_thread(_find_all_matching_models)
        
        # 3 ta holatni tekshirish
        
        # ❌ HECH NIMA TOPILMADI
        if not matching_models:
            error_text = "❌ O'xshash modelllar topilmadi"
            if bot_message_id:
                try:
                    await bot.edit_message_text(
                        chat_id=chat_id,
                        message_id=bot_message_id,
                        text=error_text,
                        reply_markup=result_keyboard()
                    )
                except Exception:
                    await bot.send_message(chat_id, error_text, reply_markup=result_keyboard())
            else:
                await bot.send_message(chat_id, error_text, reply_markup=result_keyboard())
            await state.set_state(ModelImageStates.SimilarModelImages)
            return
        
        # Rasmlari bo'lgan modellarni ajratish
        models_with_images = [(code_orig, code_norm, img) for code_orig, code_norm, img in matching_models if img]
        
        # ✅ AGAR 1+ MODEL TOPILSA VA ULARNING image_url BOR BO'LSA
        if models_with_images:
            # Har bir model uchun image_url ni rasm sifatida yubor
            # Bir nechta rasmni media_group (album) sifatida jo'nat
            if len(models_with_images) > 1:
                media_group = []
                for code_orig, code_norm, image_url in models_with_images:
                    converted_url = sheet_service._convert_google_drive_link(image_url)
                    # Har bir rasm captioni: model kodi (original)
                    media_group.append(InputMediaPhoto(media=converted_url, caption=code_orig))
                
                # sendMediaGroup orqali yuborish
                try:
                    await bot.send_media_group(chat_id=chat_id, media=media_group)
                except Exception as e:
                    logger.error(f"Error sending media group: {e}")
                    # Agar media group muvaffaqiyatsiz bo'lsa, har birini alohida yuborish
                    for code_orig, code_norm, image_url in models_with_images:
                        converted_url = sheet_service._convert_google_drive_link(image_url)
                        await bot.send_photo(chat_id=chat_id, photo=converted_url, caption=code_orig)
            else:
                # Faqat 1 ta rasm bo'lsa, oddiy yuborish
                code_orig, code_norm, image_url = models_with_images[0]
                converted_url = sheet_service._convert_google_drive_link(image_url)
                await bot.send_photo(chat_id=chat_id, photo=converted_url, caption=code_orig)
            
            # NATIJA XABARIDAN KEYIN INLINE TUGMALAR
            await bot.send_message(
                chat_id=chat_id,
                text="•",
                reply_markup=result_keyboard()
            )
        
        # ⚠️ AGAR BAZA KODGA MOS MODELLAR TOPILSA-YU, LEKIN ULARDA image_url BO'LMASA
        else:
            warning_text = "⚠️ O'xshash modelllar topildi, lekin rasmlar mavjud emas"
            if bot_message_id:
                try:
                    await bot.edit_message_text(
                        chat_id=chat_id,
                        message_id=bot_message_id,
                        text=warning_text,
                        reply_markup=result_keyboard()
                    )
                except Exception:
                    await bot.send_message(chat_id, warning_text, reply_markup=result_keyboard())
            else:
                await bot.send_message(chat_id, warning_text, reply_markup=result_keyboard())
            await state.set_state(ModelImageStates.SimilarModelImages)
    
    except Exception as exc:
        logger.error(f"Error processing similar models code: {exc}", exc_info=True)
        error_text = "❌ Xatolik yuz berdi."
        await bot.send_message(
            chat_id=chat_id,
            text=error_text,
            reply_markup=result_keyboard()
        )


@router.callback_query(F.data == "model_images_back")
async def callback_model_images_back(callback_query: CallbackQuery, state: FSMContext, bot: Bot):
    """Orqaga bosilganda: Modellar rasmi menyusiga qaytaradi"""
    await state.set_state(ModelImageStates.ModelImageMenu)
    
    text = "📷 Modellar rasmi\n\nQuyidagi bo'limlardan birini tanlang:"
    chat_id = callback_query.message.chat.id
    
    # UI menu doim edit qilinadi (yangi xabar yuborilmaydi)
    try:
        await bot.edit_message_text(
            chat_id=chat_id,
            message_id=callback_query.message.message_id,
            text=text,
            reply_markup=menu_keyboard()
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
            text=text,
            reply_markup=menu_keyboard()
        )
        _store_menu_message(chat_id, menu_msg)
        await callback_query.answer()

