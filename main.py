import asyncio
from botpkg.runtime import bot, dp
from botpkg.db import init_db
from botpkg import handlers_blackjack, handlers_dice, handlers_jackpot, handlers_admin, handlers_promo, handlers_withdraw, handlers_support, handlers_baraka, handlers_misc  # noqa: F401

async def main():
    await init_db()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
