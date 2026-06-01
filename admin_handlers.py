"""
Admin commands — all guarded by ADMIN_ID check
/admin  /user  /give  /take  /ban  /unban  /broadcast  /ban_inactive
"""

import os
import logging
import aiosqlite
from aiogram import Router
from aiogram.types import Message
from aiogram.filters import Command

from database import (
    get_user, get_user_by_username, ban_user, unban_user,
    get_stats, get_all_active_users, ban_inactive_users,
    get_subscription, get_tracked_accounts,
)

logger   = logging.getLogger(__name__)
router   = Router()
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
DB_PATH  = os.getenv("DATABASE_PATH", "data/bot.db")


def _is_admin(msg: Message) -> bool:
    return msg.from_user.id == ADMIN_ID


async def _resolve(identifier: str):
    if identifier.startswith("@"):
        return await get_user_by_username(identifier[1:])
    try:
        return await get_user(int(identifier))
    except ValueError:
        return await get_user_by_username(identifier)


# ── /admin ────────────────────────────────────────────────

@router.message(Command("admin"))
async def cmd_admin(msg: Message):
    if not _is_admin(msg):
        return
    s = await get_stats()
    await msg.answer(
        f"📊 <b>Статистика бота</b>\n\n"
        f"👥 Всего: {s['total_users']}\n"
        f"✅ Активных: {s['active_users']}\n"
        f"💎 Платных подписок: {s['paid_subs']}\n"
        f"🆓 Триалов: {s['trial_subs']}\n"
        f"🐦 Уникальных аккаунтов: {s['unique_tracked']}\n"
        f"📋 Всего отслеживаний: {s['total_tracked']}\n"
        f"💰 Общий доход: ${s['total_revenue']:.2f}\n\n"
        f"<b>Команды:</b>\n"
        f"/user @u          — инфо о пользователе\n"
        f"/give @u 50 USDT  — выдать баланс\n"
        f"/take @u 50 USDT  — забрать баланс\n"
        f"/ban  @u          — забанить\n"
        f"/unban @u         — разбанить\n"
        f"/broadcast текст  — рассылка\n"
        f"/ban_inactive 30  — бан неактивных (дни)",
        parse_mode="HTML",
    )


# ── /user ─────────────────────────────────────────────────

@router.message(Command("user"))
async def cmd_user(msg: Message):
    if not _is_admin(msg):
        return
    args = msg.text.split(maxsplit=1)
    if len(args) < 2:
        return await msg.answer("Использование: /user @username или ID")

    user = await _resolve(args[1].strip())
    if not user:
        return await msg.answer("❌ Пользователь не найден")

    sub      = await get_subscription(user["tg_id"])
    accounts = await get_tracked_accounts(user["tg_id"])

    sub_text = "нет"
    if sub and sub["is_active"]:
        sub_text = f"{sub['plan']} (до {sub['expires_at'][:10]})"

    acc_list = (
        ", ".join(f"@{a['twitter_username']}" for a in accounts)
        if accounts else "нет"
    )

    await msg.answer(
        f"👤 <b>Пользователь</b>\n\n"
        f"🆔 ID: <code>{user['tg_id']}</code>\n"
        f"👤 Username: @{user['username'] or 'нет'}\n"
        f"📝 Имя: {user['first_name'] or 'нет'}\n"
        f"📅 Регистрация: {user['joined_at'][:10]}\n"
        f"🕐 Активность: {user['last_active'][:16]}\n"
        f"🚫 Бан: {'Да' if user['is_banned'] else 'Нет'}\n"
        f"💎 Подписка: {sub_text}\n"
        f"🐦 Аккаунты ({len(accounts)}): {acc_list}",
        parse_mode="HTML",
    )


# ── /give ─────────────────────────────────────────────────

@router.message(Command("give"))
async def cmd_give(msg: Message):
    if not _is_admin(msg):
        return
    parts = msg.text.split()
    if len(parts) < 4:
        return await msg.answer("Использование: /give @username 50 USDT")

    user = await _resolve(parts[1])
    if not user:
        return await msg.answer("❌ Пользователь не найден")

    try:
        amount   = float(parts[2])
        currency = parts[3].upper()
    except ValueError:
        return await msg.answer("❌ Некорректные параметры")

    field = "ton_balance" if currency in ("TON", "TONCOIN") else "usdt_balance"
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            f"UPDATE balances SET {field}={field}+? WHERE tg_id=?", (amount, user["tg_id"])
        )
        await db.commit()

    await msg.answer(
        f"✅ Выдано {amount} {currency} → @{user['username'] or user['tg_id']}"
    )


# ── /take ─────────────────────────────────────────────────

@router.message(Command("take"))
async def cmd_take(msg: Message):
    if not _is_admin(msg):
        return
    parts = msg.text.split()
    if len(parts) < 4:
        return await msg.answer("Использование: /take @username 50 USDT")

    user = await _resolve(parts[1])
    if not user:
        return await msg.answer("❌ Пользователь не найден")

    try:
        amount   = float(parts[2])
        currency = parts[3].upper()
    except ValueError:
        return await msg.answer("❌ Некорректные параметры")

    field = "ton_balance" if currency in ("TON", "TONCOIN") else "usdt_balance"
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            f"UPDATE balances SET {field}=MAX(0,{field}-?) WHERE tg_id=?", (amount, user["tg_id"])
        )
        await db.commit()

    await msg.answer(
        f"✅ Забрано {amount} {currency} у @{user['username'] or user['tg_id']}"
    )


# ── /ban & /unban ─────────────────────────────────────────

@router.message(Command("ban"))
async def cmd_ban(msg: Message):
    if not _is_admin(msg):
        return
    args = msg.text.split(maxsplit=1)
    if len(args) < 2:
        return await msg.answer("Использование: /ban @username или ID")
    user = await _resolve(args[1].strip())
    if not user:
        return await msg.answer("❌ Пользователь не найден")
    await ban_user(user["tg_id"])
    await msg.answer(f"🚫 Забанен @{user['username'] or user['tg_id']}")


@router.message(Command("unban"))
async def cmd_unban(msg: Message):
    if not _is_admin(msg):
        return
    args = msg.text.split(maxsplit=1)
    if len(args) < 2:
        return await msg.answer("Использование: /unban @username или ID")
    user = await _resolve(args[1].strip())
    if not user:
        return await msg.answer("❌ Пользователь не найден")
    await unban_user(user["tg_id"])
    await msg.answer(f"✅ Разбанен @{user['username'] or user['tg_id']}")


# ── /broadcast ────────────────────────────────────────────

@router.message(Command("broadcast"))
async def cmd_broadcast(msg: Message):
    if not _is_admin(msg):
        return
    args = msg.text.split(maxsplit=1)
    if len(args) < 2:
        return await msg.answer("Использование: /broadcast Текст")

    text  = args[1]
    users = await get_all_active_users()
    sent  = failed = 0
    status = await msg.answer(f"📢 Рассылка... 0/{len(users)}")

    for u in users:
        try:
            await msg.bot.send_message(u["tg_id"], text, parse_mode="HTML")
            sent += 1
        except Exception:
            failed += 1
        if (sent + failed) % 20 == 0:
            try:
                await status.edit_text(f"📢 Рассылка... {sent+failed}/{len(users)}")
            except Exception:
                pass

    await status.edit_text(
        f"📢 <b>Готово!</b>\n\n✅ Отправлено: {sent}\n❌ Ошибок: {failed}",
        parse_mode="HTML",
    )


# ── /ban_inactive ─────────────────────────────────────────

@router.message(Command("ban_inactive"))
async def cmd_ban_inactive(msg: Message):
    if not _is_admin(msg):
        return
    parts = msg.text.split()
    if len(parts) < 2:
        return await msg.answer("Использование: /ban_inactive 30")
    try:
        days = int(parts[1])
    except ValueError:
        return await msg.answer("❌ Укажите число дней")
    count = await ban_inactive_users(days)
    await msg.answer(f"🚫 Забанено {count} неактивных пользователей (>{days} дней)")