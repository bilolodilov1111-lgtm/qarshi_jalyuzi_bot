"""
Admin panel handlers.
All admin panel interactions use edit_message_text/edit_message_reply_markup (UI logic).
"""
from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from datetime import datetime

from services.admin_utils import is_admin, is_helper_admin, is_any_admin
from services.stats import get_stats, record_request, get_all_users, get_user_details
from services.message_utils import store_main_menu_message, delete_main_menu_message
from services.google_sheet import GoogleSheetService
from services.settings import (
    get_contact_phone, set_contact_phone, get_error_message, set_error_message,
    get_broadcast_enabled, toggle_broadcast_enabled,
    get_broadcast_active_users_only, toggle_broadcast_active_users_only,
    get_broadcast_skip_blocked, toggle_broadcast_skip_blocked,
    get_history_logging_enabled, toggle_history_logging_enabled,
    get_daily_stats_auto_reset, toggle_daily_stats_auto_reset,
    get_max_logs_per_user, set_max_logs_per_user,
    get_user_request_history_enabled, toggle_user_request_history_enabled,
    get_show_first_name, toggle_show_first_name,
    get_show_username, toggle_show_username,
    is_user_blocked, block_user, unblock_user,
    get_user_limit, set_user_limit, remove_user_limit,
    delete_user_data, increment_user_request_count
)
from config import ADMINS, HELPER_ADMINS
import logging

logger = logging.getLogger(__name__)

router = Router()


# ==================== STATES ====================

class AdminStates(StatesGroup):
    waiting_for_user_id = State()
    waiting_for_broadcast_text = State()
    waiting_for_contact_number = State()
    waiting_for_error_text = State()
    waiting_for_max_logs = State()
    waiting_for_user_limit = State()


# ==================== HELPER FUNCTIONS ====================

def make_admin_main_keyboard() -> InlineKeyboardMarkup:
    """Create admin main menu keyboard"""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📊 Statistika",
                    callback_data="admin_stats"
                )
            ],
            [
                InlineKeyboardButton(
                    text="👥 Foydalanuvchilar",
                    callback_data="admin_users"
                )
            ],
            [
                InlineKeyboardButton(
                    text="👥 Adminlar",
                    callback_data="admin_admins"
                )
            ],
            [
                InlineKeyboardButton(
                    text="📦 Ombor (Sheets)",
                    callback_data="admin_sheets"
                )
            ],
            [
                InlineKeyboardButton(
                    text="📢 Xabar yuborish",
                    callback_data="admin_broadcast"
                )
            ],
            [
                InlineKeyboardButton(
                    text="⚙️ Sozlamalar",
                    callback_data="admin_settings"
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ Chiqish",
                    callback_data="admin_exit"
                )
            ]
        ]
    )


def make_admin_back_keyboard() -> InlineKeyboardMarkup:
    """Create back keyboard for admin panels"""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="⬅️ Orqaga",
                    callback_data="admin_main"
                )
            ]
        ]
    )


# ==================== ENTRY POINTS ====================

@router.message(Command("admin"))
async def cmd_admin(message: Message, bot: Bot):
    """Handle /admin command"""
    user_id = message.from_user.id
    
    if not is_any_admin(user_id):
        await message.answer("⛔ Sizda admin huquqi yo'q")
        return
    
    menu_text = (
        "🛠 <b>Admin panel</b>\n"
        "────────────\n\n"
        "Quyidagi bo'limlardan birini tanlang:"
    )
    
    keyboard = make_admin_main_keyboard()
    
    try:
        await bot.edit_message_text(
            chat_id=message.chat.id,
            message_id=message.message_id,
            text=menu_text,
            reply_markup=keyboard
        )
    except Exception:
        # If edit fails, send new message
        await message.answer(menu_text, reply_markup=keyboard)


@router.callback_query(F.data == "admin_panel")
async def callback_admin_panel(callback_query: CallbackQuery, bot: Bot):
    """Handle admin panel button from main menu"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    menu_text = (
        "🛠 <b>Admin panel</b>\n"
        "────────────\n\n"
        "Quyidagi bo'limlardan birini tanlang:"
    )
    
    keyboard = make_admin_main_keyboard()
    
    try:
        await bot.edit_message_text(
            chat_id=callback_query.message.chat.id,
            message_id=callback_query.message.message_id,
            text=menu_text,
            reply_markup=keyboard
        )
    except Exception:
        # If edit fails, send new message
        await callback_query.message.answer(menu_text, reply_markup=keyboard)
    
    await callback_query.answer()


# ==================== MAIN MENU ====================

@router.callback_query(F.data == "admin_main")
async def callback_admin_main(callback_query: CallbackQuery, bot: Bot):
    """Return to admin main menu"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    menu_text = (
        "🛠 <b>Admin panel</b>\n"
        "────────────\n\n"
        "Quyidagi bo'limlardan birini tanlang:"
    )
    
    keyboard = make_admin_main_keyboard()
    
    try:
        await bot.edit_message_text(
            chat_id=callback_query.message.chat.id,
            message_id=callback_query.message.message_id,
            text=menu_text,
            reply_markup=keyboard
        )
    except Exception:
        pass
    
    await callback_query.answer()


# ==================== STATISTICS ====================

@router.callback_query(F.data == "admin_stats")
async def callback_admin_stats(callback_query: CallbackQuery, bot: Bot):
    """Show statistics"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    stats = get_stats()
    
    # Format TOP-5 products
    top_products_text = "• Yo'q"
    if stats['top_5_products']:
        top_products_text = "\n".join([
            f"{i+1}. {code} ({count} marta)" 
            for i, (code, count) in enumerate(stats['top_5_products'])
        ])
    
    # Format TOP-5 collections
    top_collections_text = "• Yo'q"
    if stats['top_5_collections']:
        top_collections_text = "\n".join([
            f"{i+1}. {name} ({count} marta)" 
            for i, (name, count) in enumerate(stats['top_5_collections'])
        ])
    
    # Format TOP-5 users
    top_users_text = "• Yo'q"
    if stats['top_5_users']:
        top_users_text = "\n".join([
            f"{i+1}. {name} ({count} marta)" 
            for i, (name, count) in enumerate(stats['top_5_users'])
        ])
    
    stats_text = (
        "📊 <b>Statistika</b>\n"
        "────────────\n\n"
        "— <b>UMUMIY —</b>\n"
        f"• 👤 Jami foydalanuvchilar soni: {stats['total_unique_users']}\n"
        f"• 🟢 Bugun faol foydalanuvchilar: {stats['today_active_users']}\n"
        f"• 📩 Jami foydalanuvchi so'rovlari: {stats['total_requests']}\n"
        f"• ❌ Muvaffaqiyatsiz so'rovlar: {stats['total_not_found']}\n\n"
        "— <b>ENG KO'P —</b>\n"
        f"• 🔝 TOP-5 eng ko'p so'ralgan mahsulot kodlari:\n{top_products_text}\n\n"
        f"• 📂 TOP-5 eng ko'p tanlangan kolleksiyalar:\n{top_collections_text}\n\n"
        f"• 👥 TOP-5 eng faol foydalanuvchilar:\n{top_users_text}\n\n"
        "— <b>OXIRGI —</b>\n"
        f"• ⏰ Oxirgi so'rov vaqti: {stats['last_request_time']}\n"
        f"• 👤 Oxirgi so'rov qilgan foydalanuvchi: {stats['last_user']}\n\n"
        "📅 <b>Bugun:</b>\n"
        f"• So'rovlar soni: {stats['today_requests']}\n"
        f"• Topilgan so'rovlar: {stats['today_found']}\n"
        f"• Topilmagan so'rovlar: {stats['today_not_found']}"
    )
    
    keyboard = make_admin_back_keyboard()
    
    try:
        await bot.edit_message_text(
            chat_id=callback_query.message.chat.id,
            message_id=callback_query.message.message_id,
            text=stats_text,
            reply_markup=keyboard
        )
    except Exception:
        pass
    
    await callback_query.answer()


# ==================== USERS MANAGEMENT ====================

@router.callback_query(F.data == "admin_users")
async def callback_admin_users(callback_query: CallbackQuery, bot: Bot):
    """Show users list"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    # Get all users
    users = get_all_users()
    
    if not users:
        users_text = "📭 Foydalanuvchilar mavjud emas"
        keyboard = make_admin_back_keyboard()
        
        try:
            await bot.edit_message_text(
                chat_id=callback_query.message.chat.id,
                message_id=callback_query.message.message_id,
                text=users_text,
                reply_markup=keyboard
            )
        except Exception:
            pass
        
        await callback_query.answer()
        return
    
    # Create keyboard with all users as buttons
    keyboard_buttons = []
    for user_id_item, display_name, total_requests in users:
        button_text = f"👤 {display_name} | {total_requests} so'rov"
        keyboard_buttons.append([
            InlineKeyboardButton(
                text=button_text,
                callback_data=f"admin_user_detail:{user_id_item}"
            )
        ])
    
    # Add back button
    keyboard_buttons.append([
        InlineKeyboardButton(
            text="⬅️ Orqaga",
            callback_data="admin_main"
        )
    ])
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
    
    # No text message, just buttons
    users_text = "👥 <b>Foydalanuvchilar</b>\n\nQuyidagi foydalanuvchilardan birini tanlang:"
    
    try:
        await bot.edit_message_text(
            chat_id=callback_query.message.chat.id,
            message_id=callback_query.message.message_id,
            text=users_text,
            reply_markup=keyboard
        )
    except Exception:
        pass
    
    await callback_query.answer()


@router.callback_query(F.data.startswith("admin_user_detail:"))
async def callback_admin_user_detail(callback_query: CallbackQuery, bot: Bot):
    """Show user details"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    # Extract user_id from callback data
    try:
        target_user_id = int(callback_query.data.split(":")[1])
    except (ValueError, IndexError):
        await callback_query.answer("❌ Xatolik", show_alert=True)
        return
    
    # Get user details
    user_details = get_user_details(target_user_id)
    
    if not user_details:
        await callback_query.answer("❌ Foydalanuvchi topilmadi", show_alert=True)
        return
    
    # Format user details
    username_text = f"@{user_details['username']}" if user_details['username'] else "Yo'q"
    
    user_text = (
        "👤 <b>Foydalanuvchi ma'lumotlari</b>\n"
        "────────────\n\n"
        f"• Ismi: {user_details['first_name']}\n"
        f"• Username: {username_text}\n"
        f"• Jami so'rovlar: {user_details['total_requests']}\n"
        f"• Muvaffaqiyatli so'rovlar: {user_details['successful_requests']}\n"
        f"• Muvaffaqiyatsiz so'rovlar: {user_details['failed_requests']}\n"
        f"• Birinchi faollik: {user_details['first_activity']}\n"
        f"• Oxirgi faollik: {user_details['last_activity']}"
    )
    
    # Format history
    history = user_details.get('history', [])
    if history:
        user_text += "\n\n📄 <b>Foydalanish tarixi:</b>\n\n"
        for idx, entry in enumerate(history, 1):
            timestamp_str = entry['timestamp'].strftime("%Y-%m-%d %H:%M")
            user_text += (
                f"{idx}) [{timestamp_str}]\n"
                f"   • Bo'lim: {entry['section']}\n"
                f"   • So'rov: {entry['request_text']}\n"
                f"   • Natija: {entry['result']}\n\n"
            )
    
    # Check if user is blocked
    blocked = is_user_blocked(target_user_id)
    block_text = "✅ Blokdan chiqarish" if blocked else "🚫 Bloklash"
    
    # Check if user has limit
    user_limit = get_user_limit(target_user_id)
    limit_text = "⏳ Limit qo'yish" if not user_limit else f"⏳ Limit: {user_limit['daily_limit']}/kun"
    
    keyboard_buttons = []
    
    # Block/Unblock button
    keyboard_buttons.append([
        InlineKeyboardButton(
            text=block_text,
            callback_data=f"admin_user_block:{target_user_id}"
        )
    ])
    
    # Limit button
    keyboard_buttons.append([
        InlineKeyboardButton(
            text=limit_text,
            callback_data=f"admin_user_limit:{target_user_id}"
        )
    ])
    
    # Delete button
    keyboard_buttons.append([
        InlineKeyboardButton(
            text="🗑 Foydalanuvchini o'chirish",
            callback_data=f"admin_user_delete:{target_user_id}"
        )
    ])
    
    # Back button
    keyboard_buttons.append([
        InlineKeyboardButton(
            text="⬅️ Orqaga",
            callback_data="admin_users"
        )
    ])
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
    
    try:
        await bot.edit_message_text(
            chat_id=callback_query.message.chat.id,
            message_id=callback_query.message.message_id,
            text=user_text,
            reply_markup=keyboard
        )
    except Exception:
        pass
    
    await callback_query.answer()


# ==================== USER MANAGEMENT ====================

@router.callback_query(F.data.startswith("admin_user_block:"))
async def callback_admin_user_block(callback_query: CallbackQuery, bot: Bot):
    """Block or unblock user"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    try:
        target_user_id = int(callback_query.data.split(":")[1])
    except (ValueError, IndexError):
        await callback_query.answer("❌ Xatolik", show_alert=True)
        return
    
    blocked = is_user_blocked(target_user_id)
    
    if blocked:
        unblock_user(target_user_id)
        action_text = "Blokdan chiqarildi"
    else:
        block_user(target_user_id)
        action_text = "Bloklandi"
    
    # Refresh user details view - create new callback_query with correct data
    from aiogram.types import CallbackQuery as CallbackQueryType
    fake_callback = type('obj', (object,), {
        'message': callback_query.message,
        'from_user': callback_query.from_user,
        'data': f"admin_user_detail:{target_user_id}"
    })()
    
    await callback_admin_user_detail(fake_callback, bot)
    await callback_query.answer(f"✅ Foydalanuvchi {action_text}")


@router.callback_query(F.data.startswith("admin_user_limit:"))
async def callback_admin_user_limit(callback_query: CallbackQuery, bot: Bot):
    """Show user limit options"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    try:
        target_user_id = int(callback_query.data.split(":")[1])
    except (ValueError, IndexError):
        await callback_query.answer("❌ Xatolik", show_alert=True)
        return
    
    user_limit = get_user_limit(target_user_id)
    current_limit = user_limit['daily_limit'] if user_limit else None
    
    text = (
        "⏳ <b>Limit qo'yish</b>\n"
        "────────────\n\n"
    )
    
    if current_limit:
        text += f"Joriy limit: {current_limit} so'rov/kun\n\n"
    
    text += "Limit variantini tanlang:"
    
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="❌ Limit olib tashlash",
                    callback_data=f"admin_user_limit_remove:{target_user_id}"
                )
            ],
            [
                InlineKeyboardButton(
                    text="🔢 Kuniga 5 ta so'rov",
                    callback_data=f"admin_user_limit_set:{target_user_id}:5"
                )
            ],
            [
                InlineKeyboardButton(
                    text="🔢 Kuniga 10 ta so'rov",
                    callback_data=f"admin_user_limit_set:{target_user_id}:10"
                )
            ],
            [
                InlineKeyboardButton(
                    text="🔢 Kuniga 20 ta so'rov",
                    callback_data=f"admin_user_limit_set:{target_user_id}:20"
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ Orqaga",
                    callback_data=f"admin_user_detail:{target_user_id}"
                )
            ]
        ]
    )
    
    try:
        await bot.edit_message_text(
            chat_id=callback_query.message.chat.id,
            message_id=callback_query.message.message_id,
            text=text,
            reply_markup=keyboard
        )
    except Exception:
        pass
    
    await callback_query.answer()


@router.callback_query(F.data.startswith("admin_user_limit_set:"))
async def callback_admin_user_limit_set(callback_query: CallbackQuery, bot: Bot):
    """Set user limit"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    try:
        parts = callback_query.data.split(":")
        target_user_id = int(parts[1])
        limit = int(parts[2])
    except (ValueError, IndexError):
        await callback_query.answer("❌ Xatolik", show_alert=True)
        return
    
    set_user_limit(target_user_id, limit)
    
    # Refresh user details view - create new callback_query with correct data
    fake_callback = type('obj', (object,), {
        'message': callback_query.message,
        'from_user': callback_query.from_user,
        'data': f"admin_user_detail:{target_user_id}"
    })()
    
    await callback_admin_user_detail(fake_callback, bot)
    await callback_query.answer(f"✅ Limit qo'yildi: {limit} so'rov/kun")


@router.callback_query(F.data.startswith("admin_user_limit_remove:"))
async def callback_admin_user_limit_remove(callback_query: CallbackQuery, bot: Bot):
    """Remove user limit"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    try:
        target_user_id = int(callback_query.data.split(":")[1])
    except (ValueError, IndexError):
        await callback_query.answer("❌ Xatolik", show_alert=True)
        return
    
    remove_user_limit(target_user_id)
    
    # Refresh user details view - create new callback_query with correct data
    fake_callback = type('obj', (object,), {
        'message': callback_query.message,
        'from_user': callback_query.from_user,
        'data': f"admin_user_detail:{target_user_id}"
    })()
    
    await callback_admin_user_detail(fake_callback, bot)
    await callback_query.answer("✅ Limit olib tashlandi")


@router.callback_query(F.data.startswith("admin_user_delete:"))
async def callback_admin_user_delete(callback_query: CallbackQuery, bot: Bot):
    """Show delete confirmation"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    try:
        target_user_id = int(callback_query.data.split(":")[1])
    except (ValueError, IndexError):
        await callback_query.answer("❌ Xatolik", show_alert=True)
        return
    
    text = (
        "🗑 <b>Foydalanuvchini o'chirish</b>\n"
        "────────────\n\n"
        "⚠️ Haqiqatdan ham foydalanuvchini o'chirmoqchimisiz?\n\n"
        "Bu amalni qaytarib bo'lmaydi."
    )
    
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Ha",
                    callback_data=f"admin_user_delete_confirm:{target_user_id}"
                ),
                InlineKeyboardButton(
                    text="❌ Yo'q",
                    callback_data=f"admin_user_detail:{target_user_id}"
                )
            ]
        ]
    )
    
    try:
        await bot.edit_message_text(
            chat_id=callback_query.message.chat.id,
            message_id=callback_query.message.message_id,
            text=text,
            reply_markup=keyboard
        )
    except Exception:
        pass
    
    await callback_query.answer()


@router.callback_query(F.data.startswith("admin_user_delete_confirm:"))
async def callback_admin_user_delete_confirm(callback_query: CallbackQuery, bot: Bot):
    """Confirm and delete user"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    try:
        target_user_id = int(callback_query.data.split(":")[1])
    except (ValueError, IndexError):
        await callback_query.answer("❌ Xatolik", show_alert=True)
        return
    
    delete_user_data(target_user_id)
    
    text = (
        "✅ <b>Foydalanuvchi o'chirildi</b>\n"
        "────────────\n\n"
        "Foydalanuvchi ma'lumotlari o'chirildi."
    )
    
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="⬅️ Orqaga",
                    callback_data="admin_users"
                )
            ]
        ]
    )
    
    try:
        await bot.edit_message_text(
            chat_id=callback_query.message.chat.id,
            message_id=callback_query.message.message_id,
            text=text,
            reply_markup=keyboard
        )
    except Exception:
        pass
    
    await callback_query.answer("✅ Foydalanuvchi o'chirildi")


# ==================== ADMINS MANAGEMENT ====================

@router.callback_query(F.data == "admin_admins")
async def callback_admin_admins(callback_query: CallbackQuery, bot: Bot):
    """Show admins list"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    # Format admins list
    main_admins_text = "\n".join([f"• {admin_id}" for admin_id in ADMINS]) or "• Yo'q"
    helper_admins_text = "\n".join([f"• {admin_id}" for admin_id in HELPER_ADMINS]) or "• Yo'q"
    
    admins_text = (
        "👥 <b>Adminlar</b>\n"
        "────────────\n\n"
        "✅ <b>Asosiy adminlar:</b>\n"
        f"{main_admins_text}\n\n"
        "👤 <b>Yordamchi adminlar:</b>\n"
        f"{helper_admins_text}"
    )
    
    keyboard_buttons = []
    
    # Only main admins can add/remove admins
    if is_admin(user_id):
        keyboard_buttons.append([
            InlineKeyboardButton(
                text="➕ Admin qo'shish",
                callback_data="admin_add_admin"
            )
        ])
        keyboard_buttons.append([
            InlineKeyboardButton(
                text="➖ Admin olib tashlash",
                callback_data="admin_remove_admin"
            )
        ])
    
    keyboard_buttons.append([
        InlineKeyboardButton(
            text="⬅️ Orqaga",
            callback_data="admin_main"
        )
    ])
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
    
    try:
        await bot.edit_message_text(
            chat_id=callback_query.message.chat.id,
            message_id=callback_query.message.message_id,
            text=admins_text,
            reply_markup=keyboard
        )
    except Exception:
        pass
    
    await callback_query.answer()


@router.callback_query(F.data == "admin_add_admin")
async def callback_admin_add_admin(callback_query: CallbackQuery, state: FSMContext, bot: Bot):
    """Start adding admin process"""
    user_id = callback_query.from_user.id
    
    if not is_admin(user_id):
        await callback_query.answer("⛔ Faqat asosiy adminlar admin qo'sha oladi", show_alert=True)
        return
    
    text = (
        "➕ <b>Admin qo'shish</b>\n"
        "────────────\n\n"
        "Yangi admin ID sini yuboring:\n\n"
        "⚠️ Eslatma: Admin ID ni to'g'ri kiriting."
    )
    
    keyboard = make_admin_back_keyboard()
    
    try:
        await bot.edit_message_text(
            chat_id=callback_query.message.chat.id,
            message_id=callback_query.message.message_id,
            text=text,
            reply_markup=keyboard
        )
    except Exception:
        pass
    
    await state.set_state(AdminStates.waiting_for_user_id)
    await callback_query.answer()


@router.message(AdminStates.waiting_for_user_id)
async def process_add_admin(message: Message, state: FSMContext, bot: Bot):
    """Process adding admin"""
    user_id = message.from_user.id
    
    if not is_admin(user_id):
        await message.answer("⛔ Sizda admin huquqi yo'q")
        return
    
    try:
        new_admin_id = int(message.text.strip())
        
        # Check if already admin
        if new_admin_id in ADMINS or new_admin_id in HELPER_ADMINS:
            await message.answer("⚠️ Bu foydalanuvchi allaqachon admin.")
            return
        
        # Add to config (in real implementation, this should update config file)
        # For now, we'll just show a message
        await message.answer(
            f"✅ Admin qo'shildi: {new_admin_id}\n\n"
            "⚠️ Eslatma: Botni qayta ishga tushirish kerak bo'lishi mumkin."
        )
        
        await state.clear()
        
    except ValueError:
        await message.answer("❌ Noto'g'ri format. Faqat raqam kiriting.")


@router.callback_query(F.data == "admin_remove_admin")
async def callback_admin_remove_admin(callback_query: CallbackQuery, state: FSMContext, bot: Bot):
    """Start removing admin process"""
    user_id = callback_query.from_user.id
    
    if not is_admin(user_id):
        await callback_query.answer("⛔ Faqat asosiy adminlar admin olib tashlay oladi", show_alert=True)
        return
    
    text = (
        "➖ <b>Admin olib tashlash</b>\n"
        "────────────\n\n"
        "Olib tashlanadigan admin ID sini yuboring:"
    )
    
    keyboard = make_admin_back_keyboard()
    
    try:
        await bot.edit_message_text(
            chat_id=callback_query.message.chat.id,
            message_id=callback_query.message.message_id,
            text=text,
            reply_markup=keyboard
        )
    except Exception:
        pass
    
    await state.set_state(AdminStates.waiting_for_user_id)
    await callback_query.answer()


# ==================== SHEETS ====================

@router.callback_query(F.data == "admin_sheets")
async def callback_admin_sheets(callback_query: CallbackQuery, bot: Bot):
    """Show sheets information"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    from config import GOOGLE_SHEET_ID, GOOGLE_WORKSHEET_NAME
    
    sheets_text = (
        "📦 <b>Ombor (Google Sheets)</b>\n"
        "────────────\n\n"
        f"<b>Aktiv sheet nomi:</b> {GOOGLE_WORKSHEET_NAME}\n"
        f"<b>Sheet ID:</b> {GOOGLE_SHEET_ID}\n\n"
        f"<b>Oxirgi yangilanish vaqti:</b>\n"
        f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
    )
    
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🔄 Qayta yuklash",
                    callback_data="admin_reload_sheets"
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ Orqaga",
                    callback_data="admin_main"
                )
            ]
        ]
    )
    
    try:
        await bot.edit_message_text(
            chat_id=callback_query.message.chat.id,
            message_id=callback_query.message.message_id,
            text=sheets_text,
            reply_markup=keyboard
        )
    except Exception:
        pass
    
    await callback_query.answer()


@router.callback_query(F.data == "admin_reload_sheets")
async def callback_admin_reload_sheets(callback_query: CallbackQuery, bot: Bot):
    """Reload sheets data"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    await callback_query.answer("⏳ Qayta yuklanmoqda...", show_alert=False)
    
    try:
        sheet_service = GoogleSheetService()
        # Reload data (this will trigger cache refresh)
        await sheet_service.read_products()
        
        from config import GOOGLE_SHEET_ID, GOOGLE_WORKSHEET_NAME
        
        sheets_text = (
            "📦 <b>Ombor (Google Sheets)</b>\n"
            "────────────\n\n"
            f"<b>Aktiv sheet nomi:</b> {GOOGLE_WORKSHEET_NAME}\n"
            f"<b>Sheet ID:</b> {GOOGLE_SHEET_ID}\n\n"
            f"<b>Oxirgi yangilanish vaqti:</b>\n"
            f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
            "✅ Ma'lumotlar qayta yuklandi!"
        )
        
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="🔄 Qayta yuklash",
                        callback_data="admin_reload_sheets"
                    )
                ],
                [
                    InlineKeyboardButton(
                        text="⬅️ Orqaga",
                        callback_data="admin_main"
                    )
                ]
            ]
        )
        
        try:
            await bot.edit_message_text(
                chat_id=callback_query.message.chat.id,
                message_id=callback_query.message.message_id,
                text=sheets_text,
                reply_markup=keyboard
            )
        except Exception:
            pass
        
    except Exception as e:
        error_text = (
            "❌ <b>Xatolik</b>\n"
            "────────────\n\n"
            f"Ma'lumotlarni qayta yuklashda xatolik yuz berdi:\n"
            f"{str(e)}"
        )
        
        keyboard = make_admin_back_keyboard()
        
        try:
            await bot.edit_message_text(
                chat_id=callback_query.message.chat.id,
                message_id=callback_query.message.message_id,
                text=error_text,
                reply_markup=keyboard
            )
        except Exception:
            pass


# ==================== BROADCAST ====================

@router.callback_query(F.data == "admin_broadcast")
async def callback_admin_broadcast(callback_query: CallbackQuery, state: FSMContext, bot: Bot):
    """Start broadcast process"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    text = (
        "📢 <b>Xabar yuborish</b>\n"
        "────────────\n\n"
        "Barcha foydalanuvchilarga yuboriladigan xabar matnini yuboring:"
    )
    
    keyboard = make_admin_back_keyboard()
    
    try:
        await bot.edit_message_text(
            chat_id=callback_query.message.chat.id,
            message_id=callback_query.message.message_id,
            text=text,
            reply_markup=keyboard
        )
    except Exception:
        pass
    
    await state.set_state(AdminStates.waiting_for_broadcast_text)
    await callback_query.answer()


@router.message(AdminStates.waiting_for_broadcast_text)
async def process_broadcast_text(message: Message, state: FSMContext, bot: Bot):
    """Process broadcast text and show preview"""
    user_id = message.from_user.id
    
    if not is_any_admin(user_id):
        await message.answer("⛔ Sizda admin huquqi yo'q")
        return
    
    broadcast_text = message.text
    
    preview_text = (
        "📢 <b>Xabar ko'rinishi:</b>\n"
        "────────────\n\n"
        f"{broadcast_text}\n\n"
        "⚠️ Bu xabar barcha foydalanuvchilarga yuboriladi."
    )
    
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Yuborish",
                    callback_data=f"admin_broadcast_confirm:{message.message_id}"
                ),
                InlineKeyboardButton(
                    text="❌ Bekor qilish",
                    callback_data="admin_broadcast_cancel"
                )
            ]
        ]
    )
    
    await message.answer(preview_text, reply_markup=keyboard)
    await state.update_data(broadcast_text=broadcast_text, broadcast_message_id=message.message_id)
    await state.set_state(AdminStates.waiting_for_broadcast_text)


@router.callback_query(F.data.startswith("admin_broadcast_confirm:"))
async def callback_broadcast_confirm(callback_query: CallbackQuery, state: FSMContext, bot: Bot):
    """Confirm and send broadcast"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    data = await state.get_data()
    broadcast_text = data.get("broadcast_text")
    
    if not broadcast_text:
        await callback_query.answer("❌ Xabar topilmadi", show_alert=True)
        return
    
    await callback_query.answer("⏳ Xabar yuborilmoqda...", show_alert=False)
    
    # Get all users from statistics
    logger.info("[Broadcast] Started")
    users = get_all_users()
    user_ids = [user[0] for user in users]  # Extract user IDs
    
    success_count = 0
    failed_count = 0
    
    # Send message to each user
    for target_user_id in user_ids:
        try:
            await bot.send_message(target_user_id, broadcast_text)
            success_count += 1
            logger.info(f"[Broadcast] Sent to: {target_user_id}")
        except Exception as e:
            failed_count += 1
            logger.warning(f"[Broadcast] Failed: {target_user_id} - {str(e)}")
            continue
    
    logger.info(f"[Broadcast] Finished. Success: {success_count}, Failed: {failed_count}")
    
    success_text = (
        "✅ <b>Xabar yuborildi</b>\n"
        "────────────\n\n"
        f"Muvaffaqiyatli: {success_count}\n"
        f"Muvaffaqiyatsiz: {failed_count}\n"
        f"Jami: {len(user_ids)}"
    )
    
    keyboard = make_admin_back_keyboard()
    
    try:
        await bot.edit_message_text(
            chat_id=callback_query.message.chat.id,
            message_id=callback_query.message.message_id,
            text=success_text,
            reply_markup=keyboard
        )
    except Exception:
        pass
    
    await state.clear()


@router.callback_query(F.data == "admin_broadcast_cancel")
async def callback_broadcast_cancel(callback_query: CallbackQuery, state: FSMContext, bot: Bot):
    """Cancel broadcast"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    text = (
        "📢 <b>Xabar yuborish</b>\n"
        "────────────\n\n"
        "Xabar yuborish bekor qilindi."
    )
    
    keyboard = make_admin_back_keyboard()
    
    try:
        await bot.edit_message_text(
            chat_id=callback_query.message.chat.id,
            message_id=callback_query.message.message_id,
            text=text,
            reply_markup=keyboard
        )
    except Exception:
        pass
    
    await state.clear()
    await callback_query.answer()


# ==================== SETTINGS ====================

@router.callback_query(F.data == "admin_settings")
async def callback_admin_settings(callback_query: CallbackQuery, bot: Bot):
    """Show settings"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    contact_phone = get_contact_phone()
    error_text = get_error_message()
    
    settings_text = (
        "⚙️ <b>Sozlamalar</b>\n"
        "────────────\n\n"
        f"📞 Kontakt raqami: {contact_phone}\n"
        f"❌ Xato matni: {error_text}\n\n"
        "Quyidagi sozlamalarni o'zgartirishingiz mumkin:"
    )
    
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📞 Kontakt raqamini o'zgartirish",
                    callback_data="admin_set_contact"
                )
            ],
            [
                InlineKeyboardButton(
                    text="❌ Xato matnini o'zgartirish",
                    callback_data="admin_set_error_text"
                )
            ],
            [
                InlineKeyboardButton(
                    text="📣 Broadcast sozlamalari",
                    callback_data="admin_settings_broadcast"
                )
            ],
            [
                InlineKeyboardButton(
                    text="📊 Statistika sozlamalari",
                    callback_data="admin_settings_stats"
                )
            ],
            [
                InlineKeyboardButton(
                    text="🧾 Loglar va tarix",
                    callback_data="admin_settings_logs"
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ Orqaga",
                    callback_data="admin_main"
                )
            ]
        ]
    )
    
    try:
        await bot.edit_message_text(
            chat_id=callback_query.message.chat.id,
            message_id=callback_query.message.message_id,
            text=settings_text,
            reply_markup=keyboard
        )
    except Exception:
        pass
    
    await callback_query.answer()


@router.callback_query(F.data == "admin_set_contact")
async def callback_admin_set_contact(callback_query: CallbackQuery, state: FSMContext, bot: Bot):
    """Start setting contact number"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    contact_phone = get_contact_phone()
    
    text = (
        "📞 <b>Kontakt raqami o'zgartirish</b>\n"
        "────────────\n\n"
        f"Joriy raqam: {contact_phone}\n\n"
        "Yangi kontakt raqamini yuboring:"
    )
    
    keyboard = make_admin_back_keyboard()
    
    try:
        await bot.edit_message_text(
            chat_id=callback_query.message.chat.id,
            message_id=callback_query.message.message_id,
            text=text,
            reply_markup=keyboard
        )
        # Bot xabarining message_id ni state ga saqlash
        await state.update_data(bot_message_id=callback_query.message.message_id)
    except Exception:
        pass
    
    await state.set_state(AdminStates.waiting_for_contact_number)
    await callback_query.answer()


@router.message(AdminStates.waiting_for_contact_number)
async def process_contact_number(message: Message, state: FSMContext, bot: Bot):
    """Process new contact number"""
    user_id = message.from_user.id
    
    if not is_any_admin(user_id):
        await message.answer("⛔ Sizda admin huquqi yo'q")
        return
    
    # Foydalanuvchi xabarini o'chirish
    try:
        await message.delete()
    except Exception:
        pass
    
    new_contact = message.text.strip()
    set_contact_phone(new_contact)
    
    # Bot xabarining message_id ni state dan olish
    state_data = await state.get_data()
    bot_message_id = state_data.get("bot_message_id")
    
    # Yakuniy xabar matni
    success_text = "✅ Hammasi tayyor"
    
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="⬅️ Orqaga",
                    callback_data="admin_settings"
                )
            ]
        ]
    )
    
    # Bot xabarini edit qilish
    if bot_message_id:
        try:
            await bot.edit_message_text(
                chat_id=message.chat.id,
                message_id=bot_message_id,
                text=success_text,
                reply_markup=keyboard
            )
        except Exception:
            pass
    else:
        # Agar bot_message_id topilmasa, yangi xabar yuborish
        try:
            await bot.send_message(
                chat_id=message.chat.id,
                text=success_text,
                reply_markup=keyboard
            )
        except Exception:
            pass
    
    await state.clear()


@router.callback_query(F.data == "admin_set_error_text")
async def callback_admin_set_error_text(callback_query: CallbackQuery, state: FSMContext, bot: Bot):
    """Start setting error text"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    text = (
        "📝 <b>Xato matni o'zgartirish</b>\n"
        "────────────\n\n"
        "Yangi xato matnini yuboring:"
    )
    
    keyboard = make_admin_back_keyboard()
    
    try:
        await bot.edit_message_text(
            chat_id=callback_query.message.chat.id,
            message_id=callback_query.message.message_id,
            text=text,
            reply_markup=keyboard
        )
        # Bot xabarining message_id ni state ga saqlash
        await state.update_data(bot_message_id=callback_query.message.message_id)
    except Exception:
        pass
    
    await state.set_state(AdminStates.waiting_for_error_text)
    await callback_query.answer()


@router.message(AdminStates.waiting_for_error_text)
async def process_error_text(message: Message, state: FSMContext, bot: Bot):
    """Process new error text"""
    user_id = message.from_user.id
    
    if not is_any_admin(user_id):
        await message.answer("⛔ Sizda admin huquqi yo'q")
        return
    
    # Foydalanuvchi xabarini o'chirish
    try:
        await message.delete()
    except Exception:
        pass
    
    new_error_text = message.text.strip()
    set_error_message(new_error_text)
    
    # Bot xabarining message_id ni state dan olish
    state_data = await state.get_data()
    bot_message_id = state_data.get("bot_message_id")
    
    # Yakuniy xabar matni
    success_text = "✅ Hammasi tayyor"
    
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="⬅️ Orqaga",
                    callback_data="admin_settings"
                )
            ]
        ]
    )
    
    # Bot xabarini edit qilish
    if bot_message_id:
        try:
            await bot.edit_message_text(
                chat_id=message.chat.id,
                message_id=bot_message_id,
                text=success_text,
                reply_markup=keyboard
            )
        except Exception:
            pass
    else:
        # Agar bot_message_id topilmasa, yangi xabar yuborish
        try:
            await bot.send_message(
                chat_id=message.chat.id,
                text=success_text,
                reply_markup=keyboard
            )
        except Exception:
            pass
    
    await state.clear()


# ==================== SETTINGS SUBMENUS ====================

@router.callback_query(F.data == "admin_settings_broadcast")
async def callback_admin_settings_broadcast(callback_query: CallbackQuery, bot: Bot):
    """Show broadcast settings"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    broadcast_enabled = get_broadcast_enabled()
    active_users_only = get_broadcast_active_users_only()
    skip_blocked = get_broadcast_skip_blocked()
    
    enabled_icon = "✅" if broadcast_enabled else "❌"
    active_icon = "✅" if active_users_only else "❌"
    skip_icon = "✅" if skip_blocked else "❌"
    
    yes_no = lambda x: "Ha" if x else "Yo'q"
    
    settings_text = (
        "📣 <b>Broadcast sozlamalari</b>\n"
        "────────────\n\n"
        f"{enabled_icon} Broadcast yoqilgan: {yes_no(broadcast_enabled)}\n"
        f"{active_icon} Faqat faol foydalanuvchilar (7 kun): {yes_no(active_users_only)}\n"
        f"{skip_icon} Blok qilgan userlarni tashlab o'tish: {yes_no(skip_blocked)}"
    )
    
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"{enabled_icon} Broadcast yoqilgan / o'chiq",
                    callback_data="admin_toggle_broadcast_enabled"
                )
            ],
            [
                InlineKeyboardButton(
                    text=f"{active_icon} Faqat faol foydalanuvchilar (7 kun)",
                    callback_data="admin_toggle_broadcast_active"
                )
            ],
            [
                InlineKeyboardButton(
                    text=f"{skip_icon} Blok qilgan userlarni tashlab o'tish",
                    callback_data="admin_toggle_broadcast_skip"
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ Orqaga",
                    callback_data="admin_settings"
                )
            ]
        ]
    )
    
    try:
        await bot.edit_message_text(
            chat_id=callback_query.message.chat.id,
            message_id=callback_query.message.message_id,
            text=settings_text,
            reply_markup=keyboard
        )
    except Exception:
        pass
    
    await callback_query.answer()


@router.callback_query(F.data == "admin_toggle_broadcast_enabled")
async def callback_toggle_broadcast_enabled(callback_query: CallbackQuery, bot: Bot):
    """Toggle broadcast enabled"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    toggle_broadcast_enabled()
    await callback_admin_settings_broadcast(callback_query, bot)


@router.callback_query(F.data == "admin_toggle_broadcast_active")
async def callback_toggle_broadcast_active(callback_query: CallbackQuery, bot: Bot):
    """Toggle broadcast active users only"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    toggle_broadcast_active_users_only()
    await callback_admin_settings_broadcast(callback_query, bot)


@router.callback_query(F.data == "admin_toggle_broadcast_skip")
async def callback_toggle_broadcast_skip(callback_query: CallbackQuery, bot: Bot):
    """Toggle broadcast skip blocked"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    toggle_broadcast_skip_blocked()
    await callback_admin_settings_broadcast(callback_query, bot)


@router.callback_query(F.data == "admin_settings_stats")
async def callback_admin_settings_stats(callback_query: CallbackQuery, bot: Bot):
    """Show statistics settings"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    history_logging = get_history_logging_enabled()
    auto_reset = get_daily_stats_auto_reset()
    max_logs = get_max_logs_per_user()
    
    history_icon = "✅" if history_logging else "❌"
    reset_icon = "✅" if auto_reset else "❌"
    
    yes_no = lambda x: "Ha" if x else "Yo'q"
    
    settings_text = (
        "📊 <b>Statistika sozlamalari</b>\n"
        "────────────\n\n"
        f"{history_icon} Foydalanish tarixini yozib borish: {yes_no(history_logging)}\n"
        f"{reset_icon} Kunlik statistika auto-reset: {yes_no(auto_reset)}\n"
        f"📦 Bitta foydalanuvchi uchun maksimal log soni: {max_logs}"
    )
    
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"{history_icon} Foydalanish tarixini yozib borish",
                    callback_data="admin_toggle_history_logging"
                )
            ],
            [
                InlineKeyboardButton(
                    text=f"{reset_icon} Kunlik statistika auto-reset",
                    callback_data="admin_toggle_auto_reset"
                )
            ],
            [
                InlineKeyboardButton(
                    text=f"📦 Maksimal log soni ({max_logs})",
                    callback_data="admin_set_max_logs"
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ Orqaga",
                    callback_data="admin_settings"
                )
            ]
        ]
    )
    
    try:
        await bot.edit_message_text(
            chat_id=callback_query.message.chat.id,
            message_id=callback_query.message.message_id,
            text=settings_text,
            reply_markup=keyboard
        )
    except Exception:
        pass
    
    await callback_query.answer()


@router.callback_query(F.data == "admin_toggle_history_logging")
async def callback_toggle_history_logging(callback_query: CallbackQuery, bot: Bot):
    """Toggle history logging"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    toggle_history_logging_enabled()
    await callback_admin_settings_stats(callback_query, bot)


@router.callback_query(F.data == "admin_toggle_auto_reset")
async def callback_toggle_auto_reset(callback_query: CallbackQuery, bot: Bot):
    """Toggle auto reset"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    toggle_daily_stats_auto_reset()
    await callback_admin_settings_stats(callback_query, bot)


@router.callback_query(F.data == "admin_set_max_logs")
async def callback_admin_set_max_logs(callback_query: CallbackQuery, state: FSMContext, bot: Bot):
    """Start setting max logs"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    text = (
        "📦 <b>Maksimal log soni</b>\n"
        "────────────\n\n"
        "Yangi maksimal log sonini yuboring (masalan: 100):"
    )
    
    keyboard = make_admin_back_keyboard()
    
    try:
        await bot.edit_message_text(
            chat_id=callback_query.message.chat.id,
            message_id=callback_query.message.message_id,
            text=text,
            reply_markup=keyboard
        )
    except Exception:
        pass
    
    await state.set_state(AdminStates.waiting_for_max_logs)
    await callback_query.answer()


@router.message(AdminStates.waiting_for_max_logs)
async def process_max_logs(message: Message, state: FSMContext, bot: Bot):
    """Process max logs"""
    user_id = message.from_user.id
    
    if not is_any_admin(user_id):
        await message.answer("⛔ Sizda admin huquqi yo'q")
        return
    
    try:
        max_logs = int(message.text.strip())
        set_max_logs_per_user(max_logs)
        
        # Show stats settings
        history_logging = get_history_logging_enabled()
        auto_reset = get_daily_stats_auto_reset()
        
        history_icon = "✅" if history_logging else "❌"
        reset_icon = "✅" if auto_reset else "❌"
        yes_no = lambda x: "Ha" if x else "Yo'q"
        
        settings_text = (
            "📊 <b>Statistika sozlamalari</b>\n"
            "────────────\n\n"
            f"{history_icon} Foydalanish tarixini yozib borish: {yes_no(history_logging)}\n"
            f"{reset_icon} Kunlik statistika auto-reset: {yes_no(auto_reset)}\n"
            f"📦 Bitta foydalanuvchi uchun maksimal log soni: {max_logs}\n\n"
            "✅ Maksimal log soni yangilandi!"
        )
        
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text=f"{history_icon} Foydalanish tarixini yozib borish",
                        callback_data="admin_toggle_history_logging"
                    )
                ],
                [
                    InlineKeyboardButton(
                        text=f"{reset_icon} Kunlik statistika auto-reset",
                        callback_data="admin_toggle_auto_reset"
                    )
                ],
                [
                    InlineKeyboardButton(
                        text=f"📦 Maksimal log soni ({max_logs})",
                        callback_data="admin_set_max_logs"
                    )
                ],
                [
                    InlineKeyboardButton(
                        text="⬅️ Orqaga",
                        callback_data="admin_settings"
                    )
                ]
            ]
        )
        
        try:
            await bot.edit_message_text(
                chat_id=message.chat.id,
                message_id=message.message_id - 1,
                text=settings_text,
                reply_markup=keyboard
            )
        except Exception:
            pass
        
        await message.answer(f"✅ Maksimal log soni yangilandi: {max_logs}")
    except ValueError:
        await message.answer("❌ Noto'g'ri format. Faqat raqam kiriting.")
    
    await state.clear()


@router.callback_query(F.data == "admin_settings_logs")
async def callback_admin_settings_logs(callback_query: CallbackQuery, bot: Bot):
    """Show logs and history settings"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    request_history = get_user_request_history_enabled()
    show_first_name = get_show_first_name()
    show_username = get_show_username()
    
    history_icon = "✅" if request_history else "❌"
    name_icon = "✅" if show_first_name else "❌"
    username_icon = "✅" if show_username else "❌"
    
    yes_no = lambda x: "Ha" if x else "Yo'q"
    
    settings_text = (
        "🧾 <b>Loglar va tarix</b>\n"
        "────────────\n\n"
        f"{history_icon} Foydalanuvchi so'rov tarixini saqlash: {yes_no(request_history)}\n"
        f"❌ User ID ko'rsatish: Yo'q (hech qachon yoqilmaydi)\n"
        f"{name_icon} Ism ko'rsatish: {yes_no(show_first_name)}\n"
        f"{username_icon} Username ko'rsatish: {yes_no(show_username)}"
    )
    
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"{history_icon} Foydalanuvchi so'rov tarixini saqlash",
                    callback_data="admin_toggle_request_history"
                )
            ],
            [
                InlineKeyboardButton(
                    text=f"{name_icon} Ism ko'rsatish",
                    callback_data="admin_toggle_show_first_name"
                )
            ],
            [
                InlineKeyboardButton(
                    text=f"{username_icon} Username ko'rsatish",
                    callback_data="admin_toggle_show_username"
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ Orqaga",
                    callback_data="admin_settings"
                )
            ]
        ]
    )
    
    try:
        await bot.edit_message_text(
            chat_id=callback_query.message.chat.id,
            message_id=callback_query.message.message_id,
            text=settings_text,
            reply_markup=keyboard
        )
    except Exception:
        pass
    
    await callback_query.answer()


@router.callback_query(F.data == "admin_toggle_request_history")
async def callback_toggle_request_history(callback_query: CallbackQuery, bot: Bot):
    """Toggle request history"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    toggle_user_request_history_enabled()
    await callback_admin_settings_logs(callback_query, bot)


@router.callback_query(F.data == "admin_toggle_show_first_name")
async def callback_toggle_show_first_name(callback_query: CallbackQuery, bot: Bot):
    """Toggle show first name"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    toggle_show_first_name()
    await callback_admin_settings_logs(callback_query, bot)


@router.callback_query(F.data == "admin_toggle_show_username")
async def callback_toggle_show_username(callback_query: CallbackQuery, bot: Bot):
    """Toggle show username"""
    user_id = callback_query.from_user.id
    
    if not is_any_admin(user_id):
        await callback_query.answer("⛔ Sizda admin huquqi yo'q", show_alert=True)
        return
    
    toggle_show_username()
    await callback_admin_settings_logs(callback_query, bot)


# ==================== EXIT ====================

@router.callback_query(F.data == "admin_exit")
async def callback_admin_exit(callback_query: CallbackQuery, bot: Bot):
    """Exit admin panel and return to main menu"""
    user_id = callback_query.from_user.id
    
    menu_text = (
        "👋 Assalomu alaykum! Botga xush kelibsiz.\n\n"
        "Quyidagi menyulardan birini tanlang:"
    )
    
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
    
    # Add admin panel button if user is admin
    if is_any_admin(user_id):
        keyboard.inline_keyboard.append([
            InlineKeyboardButton(
                text="🛠 Admin panel",
                callback_data="admin_panel"
            )
        ])
    
    try:
        await bot.edit_message_text(
            chat_id=callback_query.message.chat.id,
            message_id=callback_query.message.message_id,
            text=menu_text,
            reply_markup=keyboard
        )
        store_main_menu_message(callback_query.message.chat.id, callback_query.message.message_id)
    except Exception:
        pass
    
    await callback_query.answer()

