"""
Background tweet tracker — polls Twitter and sends alerts
"""

import asyncio
import logging
import os
import re
from datetime import datetime
from deep_translator import GoogleTranslator

from database import (
    get_all_tracked_accounts,
    get_account_filters,
    get_global_filters,
    update_last_tweet,
    is_tweet_sent,
    mark_tweet_sent,
    check_subscription_active,
)
from twitter_scraper import scraper

logger = logging.getLogger(__name__)

CHECK_INTERVAL = int(os.getenv("CHECK_INTERVAL", "120"))


def _translate(text: str, target: str = "ru") -> str:
    try:
        return GoogleTranslator(source="auto", target=target).translate(text) or text
    except Exception as e:
        logger.error(f"Translation error: {e}")
        return text


async def _format_alert(tweet: dict, acc_filters, global_filters) -> str | None:
    """Return formatted HTML or None if tweet should be skipped."""
    f          = dict(acc_filters) if acc_filters else {}
    g          = dict(global_filters) if global_filters else {}
    get        = lambda key, default: f.get(key, g.get(key, default))

    if tweet["is_retweet"] and not get("include_retweets", 1):
        return None
    if tweet["is_reply"]   and not get("include_replies",  0):
        return None

    # Keyword filter (account-level only)
    keywords = [k.strip().lower() for k in (f.get("keyword_filter") or "").split(",") if k.strip()]
    if keywords and not any(kw in tweet["text"].lower() for kw in keywords):
        return None

    do_translate = get("translate_enabled", 0)
    show_link    = get("show_link", 1)

    # Type label
    if   tweet["is_retweet"]: kind = " 🔄 RT"
    elif tweet["is_reply"]:   kind = " 💬 Reply"
    elif tweet["is_quote"]:   kind = " 💭 Quote"
    else:                     kind = ""

    lines = [f"🐦{kind} <b>@{tweet['screen_name']}</b>"]
    if tweet.get("name"):
        lines.append(f"   {tweet['name']}")
    lines.append("")

    body = re.sub(r"https://t\.co/\w+", "", tweet["text"]).strip()
    if do_translate and body:
        lines.append(_translate(body))
        lines.append(f"\n<i>{body}</i>")
    else:
        lines.append(body)

    lines.append("")
    lines.append(
        f"❤️ {tweet['likes']}  🔁 {tweet['retweets']}  💬 {tweet['replies']}"
    )

    if show_link:
        lines.append(f'\n🔗 <a href="{tweet["url"]}">Открыть в X</a>')

    try:
        dt = datetime.fromisoformat(tweet["created_at"])
        lines.append(f"\n🕐 {dt.strftime('%H:%M · %d.%m.%Y')}")
    except (ValueError, TypeError):
        pass

    return "\n".join(lines)


async def _check_once(bot) -> None:
    logger.info("🔍 Checking for new tweets...")
    tracked = await get_all_tracked_accounts()
    if not tracked:
        return

    # Deduplicate: one API call per unique Twitter username
    groups: dict[str, list] = {}
    for acc in tracked:
        groups.setdefault(acc["twitter_username"], []).append(acc)

    for twitter_username, accounts in groups.items():
        try:
            tweets = await scraper.get_latest_tweets(twitter_username, count=5)
            if not tweets:
                continue

            for acc in accounts:
                tg_id = acc["tg_id"]
                if not await check_subscription_active(tg_id):
                    continue

                acc_f = await get_account_filters(tg_id, twitter_username)
                glob_f = await get_global_filters(tg_id)

                for tweet in tweets:
                    if await is_tweet_sent(tg_id, tweet["id"]):
                        continue

                    alert = await _format_alert(tweet, acc_f, glob_f)
                    if alert:
                        try:
                            await bot.send_message(
                                tg_id, alert,
                                parse_mode="HTML",
                                disable_web_page_preview=False,
                            )
                            logger.info(f"✅ Sent {tweet['id']} → {tg_id}")
                        except Exception as e:
                            logger.error(f"Send failed {tg_id}: {e}")

                    await mark_tweet_sent(tg_id, tweet["id"], twitter_username)

                if tweets:
                    await update_last_tweet(tg_id, twitter_username, tweets[0]["id"])

            await asyncio.sleep(2)   # polite delay between users

        except Exception as e:
            logger.error(f"Error checking @{twitter_username}: {e}")


async def start_tracker(bot) -> None:
    logger.info(f"🚀 Tracker started (interval={CHECK_INTERVAL}s)")
    while True:
        try:
            await _check_once(bot)
        except Exception as e:
            logger.error(f"Tracker loop error: {e}")
        await asyncio.sleep(CHECK_INTERVAL)