"""
Webhook server — receives xRocket payment callbacks (aiohttp)
"""

import os
import json
import logging
from aiohttp import web

from database import complete_payment, create_subscription, process_referral_commission
from payments import PLANS

logger = logging.getLogger(__name__)

WEBHOOK_HOST = os.getenv("WEBHOOK_HOST", "0.0.0.0")
WEBHOOK_PORT = int(os.getenv("WEBHOOK_PORT", "8080"))

_bot = None


def set_bot(bot):
    global _bot
    _bot = bot


# ── Route handler ──────────────────────────────────────────

async def _handle(request: web.Request) -> web.Response:
    try:
        data  = await request.json()
        logger.info(f"Webhook ← {json.dumps(data)}")
        etype = data.get("type", "")
        if etype == "invoicePaid":
            await _on_paid(data.get("data", {}))
        return web.Response(text="OK")
    except Exception as e:
        logger.error(f"Webhook error: {e}")
        return web.Response(text="Error", status=500)


async def _on_paid(data: dict) -> None:
    invoice_id = str(data.get("id", ""))
    payload    = data.get("payload", "")
    amount     = float(data.get("amount", 0))
    currency   = data.get("currency", "")

    logger.info(f"Invoice paid: {invoice_id}  payload={payload}")

    payment = await complete_payment(invoice_id)
    if not payment:
        logger.error(f"Payment not found: {invoice_id}")
        return

    parts = payload.split(":")
    if parts[0] != "sub" or len(parts) < 3:
        return

    tg_id, plan = int(parts[1]), parts[2]
    if plan not in PLANS:
        return

    pd = PLANS[plan]
    await create_subscription(
        tg_id=tg_id, plan=plan,
        price_usd=pd["price_usd"],
        max_accounts=pd["max_accounts"],
        days=pd["duration_days"],
    )
    await process_referral_commission(tg_id, amount, currency)

    if _bot:
        try:
            await _bot.send_message(
                tg_id,
                f"✅ <b>Подписка активирована!</b>\n\n"
                f"📊 Тариф: <b>{pd['name']}</b>\n"
                f"👥 Лимит: {pd['max_accounts']} аккаунтов\n"
                f"📅 Длительность: {pd['duration_days']} дней\n\n"
                f"Используйте /start для начала работы.",
                parse_mode="HTML",
            )
        except Exception as e:
            logger.error(f"Notify user {tg_id}: {e}")


# ── Server startup ──────────────────────────────────────────

async def start_webhook_server() -> web.AppRunner:
    app = web.Application()
    app.router.add_post("/webhook", _handle)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, WEBHOOK_HOST, WEBHOOK_PORT).start()
    logger.info(f"Webhook listening on {WEBHOOK_HOST}:{WEBHOOK_PORT}")
    return runner