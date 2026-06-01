"""
Main Telegram handlers — all user-facing menus and flows
"""

import os
import logging
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

from database import (
    get_user, create_user, update_user_activity,
    get_subscription, activate_trial, check_subscription_active,
    get_tracked_accounts, add_tracked_account, remove_tracked_account,
    count_tracked_accounts, get_account_filters, update_account_filter,
    get_global_filters, update_global_filter,
    create_payment, get_referral_stats, create_referral,
    withdraw_balance,
)
from payments import create_plan_invoice, PLANS, process_withdrawal
from keyboards import (
    welcome_kb, main_menu_kb, back_to_menu_kb, buy_plan_kb,
    pay_currency_kb, accounts_list_kb, account_view_kb,
    confirm_delete_kb, account_filters_kb, global_filters_kb,
    subscription_kb, referral_kb, payment_link_kb, cancel_kb,
)
from twitter_scraper import scraper

logger = logging.getLogger(__name__)
router = Router()

BOT_USERNAME      = os.getenv("BOT_USERNAME", "YourBot")
SUPPORT_USERNAME  = os.getenv("SUPPORT_USERNAME", "support")
WEBHOOK_URL       = os.getenv("WEBHOOK_URL", "")
TRIAL_HOURS       = int(os.getenv("TRIAL_DURATION_HOURS", "24"))
MAX_TRIAL_ACCS    = int(os.getenv("MAX_ACCOUNTS_TRIAL",   "1"))


# ── FSM States ────────────────────────────────────────────

class AddAccount(StatesGroup):
    waiting = State()

class SetKeywords(StatesGroup):
    waiting = State()


# ── Helpers ───────────────────────────────────────────────

async def _ensure_user(msg: Message | CallbackQuery, referrer_id: int = None):
    u = msg if isinstance(msg, Message) else msg.message
    tg_id = u.from_user.id if isinstance(msg, Message) else msg.from_user.id
    from_user = msg.from_user if isinstance(msg, Message) else msg.from_user

    user = await get_user(tg_id)
    if not user:
        await create_user(
            tg_id       = tg_id,
            username    = from_user.username,
            first_name  = from_user.first_name,
            referrer_id = referrer_id,
        )
        if referrer_id:
            await create_referral(referrer_id, tg_id)
    else:
        await update_user_activity(tg_id)

    return await get_user(tg_id)


async def _sub_info_text(tg_id: int) -> str:
    sub    = await get_subscription(tg_id)
    active = await check_subscription_active(tg_id)

    if not sub or not active:
        return (
            "❌ <b>Подписка неактивна</b>\n\n"
            "Используй /start для активации пробного периода или покупки плана."
        )

    accs = await count_tracked_accounts(tg_id)
    return (
        f"💎 <b>Подписка активна</b>\n\n"
        f"📊 Тариф: <b>{sub['plan'].capitalize()}</b>\n"
        f"👥 Аккаунтов: {accs} / {sub['max_accounts']}\n"
        f"📅 Истекает: {sub['expires_at'][:10]}"
    )


# ── /start ────────────────────────────────────────────────

@router.message(CommandStart())
async def cmd_start(msg: Message, state: FSMContext):
    await state.clear()
    args = msg.text.split()
    ref  = None
    if len(args) > 1 and args[1].startswith("ref"):
        try:
            ref = int(args[1][3:])
            if ref == msg.from_user.id:
                ref = None
        except ValueError:
            pass

    user = await _ensure_user(msg, referrer_id=ref)
    if user["is_banned"]:
        return await msg.answer("🚫 Ваш аккаунт заблокирован.")

    active = await check_subscription_active(msg.from_user.id)
    if active:
        return await msg.answer(
            f"👋 Добро пожаловать, <b>{msg.from_user.first_name}</b>!\n\n"
            f"Используй меню для управления отслеживанием.",
            reply_markup=main_menu_kb(),
        )

    await msg.answer(
        f"👋 Привет, <b>{msg.from_user.first_name}</b>!\n\n"
        f"🐦 <b>Twitter Tracker Bot</b> — получай уведомления о новых твитах "
        f"любых аккаунтов прямо в Telegram.\n\n"
        f"Активируй пробный период или купи подписку:",
        reply_markup=welcome_kb(),
    )


# ── Trial ─────────────────────────────────────────────────

@router.callback_query(F.data == "trial")
async def cb_trial(cq: CallbackQuery):
    await cq.answer()
    user = await _ensure_user(cq)
    if user["is_banned"]:
        return

    ok = await activate_trial(cq.from_user.id, hours=TRIAL_HOURS)
    if ok:
        await cq.message.edit_text(
            f"✅ <b>Пробный период активирован!</b>\n\n"
            f"⏰ Длительность: {TRIAL_HOURS} часов\n"
            f"👥 Лимит: {MAX_TRIAL_ACCS} аккаунт\n\n"
            f"Добавь Twitter-аккаунт для отслеживания:",
            reply_markup=main_menu_kb(),
        )
    else:
        await cq.message.edit_text(
            "ℹ️ Пробный период уже был использован.\n\nКупи подписку для продолжения:",
            reply_markup=buy_plan_kb(),
        )


# ── Main menu ─────────────────────────────────────────────

@router.callback_query(F.data == "main_menu")
async def cb_main_menu(cq: CallbackQuery, state: FSMContext):
    await state.clear()
    await cq.answer()
    await cq.message.edit_text(
        "📋 <b>Главное меню</b>", reply_markup=main_menu_kb()
    )


# ── Subscription info ─────────────────────────────────────

@router.callback_query(F.data == "subscription_info")
async def cb_sub_info(cq: CallbackQuery):
    await cq.answer()
    tg_id  = cq.from_user.id
    sub    = await get_subscription(tg_id)
    active = await check_subscription_active(tg_id)
    text   = await _sub_info_text(tg_id)
    await cq.message.edit_text(text, reply_markup=subscription_kb(has_sub=active), parse_mode="HTML")


# ── Buy menu ──────────────────────────────────────────────

@router.callback_query(F.data == "buy_menu")
async def cb_buy_menu(cq: CallbackQuery):
    await cq.answer()
    await cq.message.edit_text(
        "💎 <b>Выбери тариф:</b>\n\n"
        "📦 <b>Basic</b> — $10/мес · до 25 аккаунтов\n"
        "🚀 <b>Pro</b>   — $40/мес · до 200 аккаунтов",
        reply_markup=buy_plan_kb(),
    )


@router.callback_query(F.data.in_({"buy_basic", "buy_pro"}))
async def cb_buy_plan(cq: CallbackQuery):
    await cq.answer()
    plan = cq.data.split("_")[1]
    pd   = PLANS[plan]
    await cq.message.edit_text(
        f"💳 <b>Оплата — {pd['name']}</b>\n\n"
        f"💰 Цена: ${pd['price_usd']}/мес\n"
        f"👥 Аккаунтов: {pd['max_accounts']}\n"
        f"📅 Длительность: {pd['duration_days']} дней\n\n"
        f"Выбери валюту:",
        reply_markup=pay_currency_kb(plan),
    )


@router.callback_query(F.data.startswith("pay_"))
async def cb_pay(cq: CallbackQuery):
    await cq.answer("Создаём счёт…", show_alert=False)
    _, plan, currency = cq.data.split("_", 2)
    tg_id = cq.from_user.id

    invoice = await create_plan_invoice(
        tg_id=tg_id, plan=plan, currency=currency, webhook_url=WEBHOOK_URL
    )
    if not invoice:
        return await cq.message.edit_text(
            "❌ Не удалось создать счёт. Попробуй позже.",
            reply_markup=back_to_menu_kb(),
        )

    await create_payment(
        tg_id      = tg_id,
        invoice_id = str(invoice.get("id", "")),
        amount     = invoice.get("amount", 0),
        currency   = invoice.get("currency", currency),
        plan       = plan,
    )

    pd = PLANS[plan]
    await cq.message.edit_text(
        f"💳 <b>Счёт создан!</b>\n\n"
        f"📊 Тариф: {pd['name']}\n"
        f"💰 Сумма: {invoice['amount']} {invoice.get('currency','')}\n\n"
        f"Нажми кнопку ниже для оплаты через @tonRocketBot:",
        reply_markup=payment_link_kb(invoice.get("miniAppPayUrl") or invoice.get("pay_url", "")),
    )


@router.callback_query(F.data == "check_payment")
async def cb_check_payment(cq: CallbackQuery):
    await cq.answer()
    active = await check_subscription_active(cq.from_user.id)
    if active:
        await cq.message.edit_text(
            "✅ <b>Оплата подтверждена!</b>\n\nПодписка активирована.",
            reply_markup=main_menu_kb(),
        )
    else:
        await cq.answer("⏳ Оплата ещё не получена. Попробуй через минуту.", show_alert=True)


# ── Accounts list ─────────────────────────────────────────

@router.callback_query(F.data == "my_accounts")
async def cb_my_accounts(cq: CallbackQuery, state: FSMContext):
    await state.clear()
    await cq.answer()
    tg_id  = cq.from_user.id
    active = await check_subscription_active(tg_id)

    if not active:
        return await cq.message.edit_text(
            "❌ Подписка неактивна.\n\nКупи план для отслеживания аккаунтов:",
            reply_markup=buy_plan_kb(),
        )

    accounts = await get_tracked_accounts(tg_id)
    sub      = await get_subscription(tg_id)
    limit    = sub["max_accounts"] if sub else 0
    count    = len(accounts)

    text = (
        f"👥 <b>Отслеживаемые аккаунты</b> ({count}/{limit})\n\n"
        + ("\n".join(f"🐦 @{a['twitter_username']}" for a in accounts) if accounts
           else "Список пуст — добавь аккаунты ниже.")
    )
    await cq.message.edit_text(text, reply_markup=accounts_list_kb(accounts))


@router.callback_query(F.data == "acc_add")
async def cb_acc_add(cq: CallbackQuery, state: FSMContext):
    await cq.answer()
    tg_id  = cq.from_user.id
    sub    = await get_subscription(tg_id)
    count  = await count_tracked_accounts(tg_id)
    limit  = sub["max_accounts"] if sub else 0

    if count >= limit:
        return await cq.message.edit_text(
            f"⚠️ Достигнут лимит ({limit} аккаунтов).\n\nОбнови план для увеличения лимита:",
            reply_markup=buy_plan_kb(),
        )

    await state.set_state(AddAccount.waiting)
    await cq.message.edit_text(
        "📝 Введи Twitter-юзернейм (например: <code>elonmusk</code>):",
        reply_markup=cancel_kb(),
    )


@router.message(AddAccount.waiting)
async def on_add_account(msg: Message, state: FSMContext):
    await state.clear()
    raw      = msg.text.strip().lstrip("@").lower()
    tg_id    = msg.from_user.id

    wait_msg = await msg.answer(f"🔍 Проверяю @{raw}…")

    exists = await scraper.check_user_exists(raw)
    if not exists:
        await wait_msg.delete()
        return await msg.answer(
            f"❌ Аккаунт @{raw} не найден на Twitter/X.\n\nПроверь юзернейм и попробуй снова.",
            reply_markup=back_to_menu_kb(),
        )

    ok = await add_tracked_account(tg_id, raw)
    await wait_msg.delete()

    if ok:
        accounts = await get_tracked_accounts(tg_id)
        await msg.answer(
            f"✅ <b>@{raw}</b> добавлен!\n\nБуду присылать новые твиты.",
            reply_markup=accounts_list_kb(accounts),
        )
    else:
        await msg.answer(
            f"ℹ️ @{raw} уже отслеживается.",
            reply_markup=back_to_menu_kb(),
        )


@router.callback_query(F.data.startswith("acc_view_"))
async def cb_acc_view(cq: CallbackQuery):
    await cq.answer()
    username = cq.data[len("acc_view_"):]
    await cq.message.edit_text(
        f"🐦 <b>@{username}</b>\n\nВыбери действие:",
        reply_markup=account_view_kb(username),
    )


@router.callback_query(F.data.startswith("acc_delete_"))
async def cb_acc_delete(cq: CallbackQuery):
    await cq.answer()
    username = cq.data[len("acc_delete_"):]
    await cq.message.edit_text(
        f"🗑 Удалить <b>@{username}</b> из отслеживания?",
        reply_markup=confirm_delete_kb(username),
    )


@router.callback_query(F.data.startswith("acc_confirm_del_"))
async def cb_acc_confirm_del(cq: CallbackQuery):
    await cq.answer()
    username = cq.data[len("acc_confirm_del_"):]
    await remove_tracked_account(cq.from_user.id, username)
    accounts = await get_tracked_accounts(cq.from_user.id)
    await cq.message.edit_text(
        f"✅ @{username} удалён.",
        reply_markup=accounts_list_kb(accounts),
    )


# ── Account filters ───────────────────────────────────────

@router.callback_query(F.data.startswith("acc_filters_"))
async def cb_acc_filters(cq: CallbackQuery):
    await cq.answer()
    username = cq.data[len("acc_filters_"):]
    f        = await get_account_filters(cq.from_user.id, username)
    await cq.message.edit_text(
        f"⚙️ <b>Фильтры для @{username}</b>",
        reply_markup=account_filters_kb(username, dict(f) if f else {}),
    )


_AF_MAP = {
    "af_retweets":  "include_retweets",
    "af_replies":   "include_replies",
    "af_translate": "translate_enabled",
    "af_link":      "show_link",
}


@router.callback_query(F.data.startswith(tuple(_AF_MAP.keys())))
async def cb_toggle_af(cq: CallbackQuery):
    await cq.answer()
    for prefix, field in _AF_MAP.items():
        if cq.data.startswith(prefix + "_"):
            username = cq.data[len(prefix) + 1:]
            f        = await get_account_filters(cq.from_user.id, username)
            new_val  = 0 if (f and f[field]) else 1
            await update_account_filter(cq.from_user.id, username, field, new_val)
            f = await get_account_filters(cq.from_user.id, username)
            return await cq.message.edit_reply_markup(
                reply_markup=account_filters_kb(username, dict(f) if f else {})
            )


@router.callback_query(F.data.startswith("af_keywords_"))
async def cb_af_keywords(cq: CallbackQuery, state: FSMContext):
    await cq.answer()
    username = cq.data[len("af_keywords_"):]
    await state.set_state(SetKeywords.waiting)
    await state.update_data(username=username)
    f   = await get_account_filters(cq.from_user.id, username)
    cur = (f["keyword_filter"] if f and f["keyword_filter"] else "нет") if f else "нет"
    await cq.message.edit_text(
        f"🔍 <b>Ключевые слова для @{username}</b>\n\n"
        f"Текущие: <code>{cur}</code>\n\n"
        f"Введи слова через запятую (например: <code>bitcoin, crypto, ai</code>)\n"
        f"Для сброса отправь <code>-</code>",
        reply_markup=cancel_kb(),
    )


@router.message(SetKeywords.waiting)
async def on_set_keywords(msg: Message, state: FSMContext):
    data     = await state.get_data()
    username = data.get("username", "")
    await state.clear()

    value = "" if msg.text.strip() == "-" else msg.text.strip()
    await update_account_filter(msg.from_user.id, username, "keyword_filter", value)

    f = await get_account_filters(msg.from_user.id, username)
    await msg.answer(
        f"✅ Ключевые слова обновлены для @{username}",
        reply_markup=account_filters_kb(username, dict(f) if f else {}),
    )


# ── Global filters ────────────────────────────────────────

@router.callback_query(F.data == "global_filters")
async def cb_global_filters(cq: CallbackQuery):
    await cq.answer()
    f = await get_global_filters(cq.from_user.id)
    await cq.message.edit_text(
        "⚙️ <b>Общие фильтры</b>\n\n"
        "Применяются ко всем аккаунтам, если не переопределены индивидуально.",
        reply_markup=global_filters_kb(dict(f) if f else {}),
    )


_GF_MAP = {
    "gf_retweets":  "include_retweets",
    "gf_replies":   "include_replies",
    "gf_translate": "translate_enabled",
    "gf_link":      "show_link",
}


@router.callback_query(F.data.in_(set(_GF_MAP.keys())))
async def cb_toggle_gf(cq: CallbackQuery):
    await cq.answer()
    field   = _GF_MAP[cq.data]
    f       = await get_global_filters(cq.from_user.id)
    new_val = 0 if (f and f[field]) else 1
    await update_global_filter(cq.from_user.id, field, new_val)
    f = await get_global_filters(cq.from_user.id)
    await cq.message.edit_reply_markup(
        reply_markup=global_filters_kb(dict(f) if f else {})
    )


# ── Referral ──────────────────────────────────────────────

@router.callback_query(F.data == "referral")
async def cb_referral(cq: CallbackQuery):
    await cq.answer()
    tg_id = cq.from_user.id
    stats = await get_referral_stats(tg_id)
    link  = f"https://t.me/{BOT_USERNAME}?start=ref{tg_id}"

    await cq.message.edit_text(
        f"🤝 <b>Реферальная программа</b>\n\n"
        f"Приглашай друзей и получай {os.getenv('REFERRAL_PERCENT','30')}% с их платежей.\n\n"
        f"📊 <b>Статистика:</b>\n"
        f"👥 Приглашено: {stats['total_invited']}\n"
        f"💰 Из них оплатили: {stats['total_paid']}\n"
        f"💎 Заработано TON:  {stats['earned_ton']:.4f}\n"
        f"💵 Заработано USDT: {stats['earned_usdt']:.2f}\n\n"
        f"💼 <b>Баланс:</b>\n"
        f"💎 TON:  {stats['balance_ton']:.4f}\n"
        f"💵 USDT: {stats['balance_usdt']:.2f}\n\n"
        f"🔗 Твоя ссылка:\n<code>{link}</code>",
        reply_markup=referral_kb(),
    )


@router.callback_query(F.data.startswith("withdraw_"))
async def cb_withdraw(cq: CallbackQuery):
    await cq.answer()
    currency = cq.data.split("_")[1]
    tg_id    = cq.from_user.id
    stats    = await get_referral_stats(tg_id)

    is_ton   = currency.upper() in ("TON", "TONCOIN")
    balance  = stats["balance_ton"] if is_ton else stats["balance_usdt"]
    min_amt  = 0.5 if is_ton else 1.0

    if balance < min_amt:
        return await cq.answer(
            f"❌ Минимум для вывода: {min_amt} {currency}. У вас: {balance:.4f}",
            show_alert=True,
        )

    ok = await withdraw_balance(tg_id, currency, balance)
    if ok:
        result = await process_withdrawal(tg_id, balance, currency)
        if result.get("success"):
            await cq.message.edit_text(
                f"✅ Выведено {balance:.4f} {currency}!",
                reply_markup=back_to_menu_kb(),
            )
        else:
            await cq.answer("❌ Ошибка перевода. Обратитесь в поддержку.", show_alert=True)
    else:
        await cq.answer("❌ Недостаточно средств.", show_alert=True)


# ── Help ──────────────────────────────────────────────────

@router.callback_query(F.data == "help")
async def cb_help(cq: CallbackQuery):
    await cq.answer()
    await cq.message.edit_text(
        f"❓ <b>Помощь</b>\n\n"
        f"<b>Как начать:</b>\n"
        f"1. Активируй пробный период или купи подписку\n"
        f"2. Добавь Twitter-аккаунты для отслеживания\n"
        f"3. Получай уведомления о новых твитах\n\n"
        f"<b>Фильтры:</b>\n"
        f"• Общие — применяются ко всем аккаунтам\n"
        f"• Индивидуальные — переопределяют общие для конкретного аккаунта\n"
        f"• Ключевые слова — уведомления только при совпадении\n\n"
        f"<b>Поддержка:</b> @{SUPPORT_USERNAME}",
        reply_markup=back_to_menu_kb(),
    )


# ── Cancel (FSM) ──────────────────────────────────────────

@router.callback_query(F.data == "cancel")
async def cb_cancel(cq: CallbackQuery, state: FSMContext):
    await state.clear()
    await cq.answer()
    await cq.message.edit_text(
        "❌ Отменено.", reply_markup=main_menu_kb()
    )