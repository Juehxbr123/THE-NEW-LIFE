"""All inline keyboards"""

from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton as Btn


def _kb(*rows) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=list(rows))


# ── Navigation helpers ─────────────────────────────────────

def _back(dest: str) -> list:
    return [Btn(text="◀️ Назад", callback_data=dest)]

def _back_menu() -> list:
    return [Btn(text="◀️ Главное меню", callback_data="main_menu")]


# ── Keyboards ─────────────────────────────────────────────

def welcome_kb() -> InlineKeyboardMarkup:
    return _kb(
        [Btn(text="🆓 Пробный период (1 день)", callback_data="trial")],
        [Btn(text="💎 Купить подписку",          callback_data="buy_menu")],
    )


def main_menu_kb() -> InlineKeyboardMarkup:
    return _kb(
        [Btn(text="👥 Мои аккаунты",   callback_data="my_accounts")],
        [Btn(text="⚙️ Общие фильтры",  callback_data="global_filters")],
        [Btn(text="💎 Подписка",        callback_data="subscription_info")],
        [Btn(text="🤝 Рефералка",       callback_data="referral")],
        [Btn(text="❓ Помощь",          callback_data="help")],
    )


def back_to_menu_kb() -> InlineKeyboardMarkup:
    return _kb(_back_menu())


def buy_plan_kb() -> InlineKeyboardMarkup:
    return _kb(
        [Btn(text="📦 Basic — $10/мес (25 аккаунтов)",  callback_data="buy_basic")],
        [Btn(text="🚀 Pro   — $40/мес (200 аккаунтов)", callback_data="buy_pro")],
        _back_menu(),
    )


def pay_currency_kb(plan: str) -> InlineKeyboardMarkup:
    return _kb(
        [Btn(text="💎 Оплатить в TON",  callback_data=f"pay_{plan}_TONCOIN")],
        [Btn(text="💵 Оплатить в USDT", callback_data=f"pay_{plan}_USDT")],
        _back("buy_menu"),
    )


def accounts_list_kb(accounts: list) -> InlineKeyboardMarkup:
    rows = [
        [Btn(text=f"🐦 @{a['twitter_username']}", callback_data=f"acc_view_{a['twitter_username']}")]
        for a in accounts
    ]
    rows.append([Btn(text="➕ Добавить аккаунт", callback_data="acc_add")])
    rows.append(_back_menu())
    return InlineKeyboardMarkup(inline_keyboard=rows)


def account_view_kb(username: str) -> InlineKeyboardMarkup:
    return _kb(
        [Btn(text="⚙️ Фильтры", callback_data=f"acc_filters_{username}")],
        [Btn(text="🗑 Удалить",  callback_data=f"acc_delete_{username}")],
        _back("my_accounts"),
    )


def confirm_delete_kb(username: str) -> InlineKeyboardMarkup:
    return _kb([
        Btn(text="✅ Да, удалить", callback_data=f"acc_confirm_del_{username}"),
        Btn(text="❌ Нет",         callback_data=f"acc_view_{username}"),
    ])


def account_filters_kb(username: str, f: dict) -> InlineKeyboardMarkup:
    def flag(v): return "✅" if v else "❌"
    return _kb(
        [Btn(text=f"🔄 Ретвиты: {flag(f.get('include_retweets',1))}",  callback_data=f"af_retweets_{username}")],
        [Btn(text=f"💬 Ответы:  {flag(f.get('include_replies',0))}",   callback_data=f"af_replies_{username}")],
        [Btn(text=f"🌐 Перевод: {flag(f.get('translate_enabled',0))}", callback_data=f"af_translate_{username}")],
        [Btn(text=f"🔗 Ссылка:  {flag(f.get('show_link',1))}",         callback_data=f"af_link_{username}")],
        [Btn(text="🔍 Ключевые слова",                                  callback_data=f"af_keywords_{username}")],
        _back(f"acc_view_{username}"),
    )


def global_filters_kb(f: dict) -> InlineKeyboardMarkup:
    def flag(v): return "✅" if v else "❌"
    return _kb(
        [Btn(text=f"🔄 Ретвиты: {flag(f.get('include_retweets',1))}",  callback_data="gf_retweets")],
        [Btn(text=f"💬 Ответы:  {flag(f.get('include_replies',0))}",   callback_data="gf_replies")],
        [Btn(text=f"🌐 Перевод: {flag(f.get('translate_enabled',0))}", callback_data="gf_translate")],
        [Btn(text=f"🔗 Ссылка:  {flag(f.get('show_link',1))}",         callback_data="gf_link")],
        _back_menu(),
    )


def subscription_kb(has_sub: bool = False) -> InlineKeyboardMarkup:
    label = "🔄 Продлить" if has_sub else "💎 Купить подписку"
    return _kb(
        [Btn(text=label, callback_data="buy_menu")],
        _back_menu(),
    )


def referral_kb() -> InlineKeyboardMarkup:
    return _kb(
        [Btn(text="💎 Вывести TON",  callback_data="withdraw_TON")],
        [Btn(text="💵 Вывести USDT", callback_data="withdraw_USDT")],
        _back_menu(),
    )


def payment_link_kb(link: str) -> InlineKeyboardMarkup:
    return _kb(
        [Btn(text="💳 Оплатить",        url=link)],
        [Btn(text="🔄 Проверить оплату", callback_data="check_payment")],
        _back("buy_menu"),
    )


def cancel_kb() -> InlineKeyboardMarkup:
    return _kb([Btn(text="❌ Отмена", callback_data="cancel")])