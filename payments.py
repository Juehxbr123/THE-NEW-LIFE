"""
xRocket Pay API — invoices, transfers, withdrawals
Docs: https://pay.ton-rocket.com/api
"""

import httpx
import os
import uuid
import logging
from typing import Optional

logger = logging.getLogger(__name__)

_BASE = "https://pay.ton-rocket.com"
_KEY  = os.getenv("XROCKET_API_KEY", "")

PLANS: dict = {
    "basic": {
        "name":         "Basic",
        "price_usd":    float(os.getenv("PRICE_BASIC",           "10")),
        "max_accounts": int  (os.getenv("MAX_ACCOUNTS_BASIC",    "25")),
        "duration_days":int  (os.getenv("SUB_DURATION_DAYS",     "30")),
    },
    "pro": {
        "name":         "Pro",
        "price_usd":    float(os.getenv("PRICE_PRO",             "40")),
        "max_accounts": int  (os.getenv("MAX_ACCOUNTS_PRO",     "200")),
        "duration_days":int  (os.getenv("SUB_DURATION_DAYS",     "30")),
    },
}


async def _req(method: str, endpoint: str, data: dict = None) -> dict:
    headers = {"Rocket-Pay-Key": _KEY, "Content-Type": "application/json"}
    url     = f"{_BASE}{endpoint}"
    try:
        async with httpx.AsyncClient() as c:
            if   method == "GET":    r = await c.get(url,    headers=headers, params=data)
            elif method == "POST":   r = await c.post(url,   headers=headers, json=data)
            elif method == "DELETE": r = await c.delete(url, headers=headers)
            else: return {"success": False, "error": "bad method"}
            logger.info(f"xRocket {method} {endpoint} → {r.status_code}")
            return r.json()
    except Exception as e:
        logger.error(f"xRocket error: {e}")
        return {"success": False, "error": str(e)}


async def get_app_info():
    return await _req("GET", "/app/info")


async def get_available_currencies():
    return await _req("GET", "/currencies/available")


async def get_exchange_rate(crypto: str = "TONCOIN", fiat: str = "USD") -> Optional[float]:
    res = await _req("GET", "/currencies/rate", {"crypto": crypto, "fiat": fiat})
    return res.get("data", {}).get("rate") if res.get("success") else None


async def create_invoice(
    amount: float, currency: str = "TONCOIN",
    description: str = "", payload: str = "",
    callback_url: str = None,
) -> Optional[dict]:
    body = {"amount": amount, "currency": currency,
            "description": description, "payload": payload}
    if callback_url:
        body["callbackUrl"] = callback_url
    res = await _req("POST", "/tg-invoices", body)
    if res.get("success"):
        return res.get("data")
    logger.error(f"create_invoice failed: {res}")
    return None


async def get_invoice(invoice_id: int) -> Optional[dict]:
    res = await _req("GET", f"/tg-invoices/{invoice_id}")
    return res.get("data") if res.get("success") else None


async def delete_invoice(invoice_id: int):
    return await _req("DELETE", f"/tg-invoices/{invoice_id}")


async def transfer(
    tg_user_id: int, amount: float, currency: str = "TONCOIN",
    transfer_id: str = "", description: str = "",
):
    return await _req("POST", "/app/transfer", {
        "tgUserId": tg_user_id, "currency": currency,
        "amount": amount, "transferId": transfer_id, "description": description,
    })


async def create_plan_invoice(
    tg_id: int, plan: str, currency: str = "TONCOIN", webhook_url: str = None
) -> Optional[dict]:
    if plan not in PLANS:
        return None
    pd        = PLANS[plan]
    price_usd = pd["price_usd"]

    if currency.upper() == "TONCOIN":
        rate = await get_exchange_rate("TONCOIN", "USD")
        if not rate:
            return None
        amount, cur = round(price_usd / rate, 4), "TONCOIN"
    else:
        amount, cur = price_usd, "USDT"

    invoice = await create_invoice(
        amount=amount, currency=cur,
        description=f"Twitter Tracker — {pd['name']} ({pd['duration_days']} days)",
        payload=f"sub:{tg_id}:{plan}:{currency}",
        callback_url=webhook_url,
    )
    if invoice:
        invoice["plan"]      = plan
        invoice["plan_data"] = pd
        invoice["price_usd"] = price_usd
    return invoice


async def process_withdrawal(tg_id: int, amount: float, currency: str = "TONCOIN"):
    cur = "TONCOIN" if currency.upper() in ("TON", "TONCOIN") else "USDT"
    return await transfer(
        tg_user_id=tg_id, amount=amount, currency=cur,
        transfer_id=f"withdraw-{tg_id}-{uuid.uuid4().hex[:8]}",
        description="Twitter Tracker — referral withdrawal",
    )