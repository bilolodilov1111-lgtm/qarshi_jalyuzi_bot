import asyncio
import logging
from pathlib import Path
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

# Load .env file
load_dotenv(Path(__file__).parent / ".env")

from config import BOT_TOKEN
from handlers import start, astatka, ai_generate
from handlers import general_questions, admin, model_images

# Logging configuration
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

async def main():
    """Main function to start the bot"""
    if not BOT_TOKEN:
        logger.error("BOT_TOKEN is not set! Please set it in environment variables or config.py")
        return

    # Initialize bot and dispatcher
    bot = Bot(
        token=BOT_TOKEN,
        parse_mode="HTML"   # Aiogram 3.0.0b7 uchun to'g'ri
    )
    dp = Dispatcher(storage=MemoryStorage())

    # Register routers
    dp.include_router(start.router)
    dp.include_router(astatka.router)
    dp.include_router(ai_generate.router)
    dp.include_router(general_questions.router)
    dp.include_router(admin.router)
    dp.include_router(model_images.router)

    # Start polling
    logger.info("Bot is starting...")
    try:
        await bot.delete_webhook(drop_pending_updates=True)
        await dp.start_polling(bot)
    except Exception as e:
        logger.error(f"Error starting bot: {e}")
    finally:
        await bot.session.close()


if __name__=="__main__":
    asyncio.run(main())
