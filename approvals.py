"""'Ask Boss first': every outside action becomes a card with ✅ / ❌ buttons.

Nothing runs until you tap ✅. Cards expire after 7 days and can only be used once.
"""
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

import config
import db


def keyboard(pending_id, yes="✅ Do it", no="❌ Cancel"):
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=yes, callback_data=f"ok:{pending_id}"),
        InlineKeyboardButton(text=no, callback_data=f"no:{pending_id}"),
    ]])


async def ask(bot, kind, payload, preview, yes="✅ Do it", no="❌ Cancel"):
    """Save the action and send the approval card."""
    pid = await db.add_pending(kind, payload)
    await bot.send_message(config.OWNER_ID, f"🔐 Boss, may I?\n\n{preview}", reply_markup=keyboard(pid, yes, no))
    return pid
