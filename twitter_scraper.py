"""
Twitter/X Scraper — internal GraphQL API
Cookie-based auth (no official API key required)
"""

import httpx
import os
import json
import logging
import re
from datetime import datetime
from typing import Optional

logger = logging.getLogger(__name__)

_URL_USER   = "https://x.com/i/api/graphql/xmU6X_CKVnQ5lSrCbAmJsg/UserByScreenName"
_URL_TWEETS = "https://x.com/i/api/graphql/Y9WM4Id6UcGFE8Z-hbnixw/UserTweets"

_FEATURES = {
    "rweb_tipjar_consumption_enabled": True,
    "responsive_web_graphql_exclude_directive_enabled": True,
    "verified_phone_label_enabled": False,
    "creator_subscriptions_tweet_preview_api_enabled": True,
    "responsive_web_graphql_timeline_navigation_enabled": True,
    "responsive_web_graphql_skip_user_profile_image_extensions_enabled": False,
    "communities_web_enable_tweet_community_results_fetch": True,
    "c9s_tweet_anatomy_moderator_badge_enabled": True,
    "articles_preview_enabled": True,
    "responsive_web_edit_tweet_api_enabled": True,
    "graphql_is_translatable_rweb_tweet_is_translatable_enabled": True,
    "view_counts_everywhere_api_enabled": True,
    "longform_notetweets_consumption_enabled": True,
    "responsive_web_twitter_article_tweet_consumption_enabled": True,
    "tweet_awards_web_tipping_enabled": False,
    "creator_subscriptions_quote_tweet_preview_enabled": False,
    "freedom_of_speech_not_reach_fetch_enabled": True,
    "standardized_nudges_misinfo": True,
    "tweet_with_visibility_results_prefer_gql_limited_actions_policy_enabled": True,
    "rweb_video_timestamps_enabled": True,
    "longform_notetweets_rich_text_read_enabled": True,
    "longform_notetweets_inline_media_enabled": True,
    "responsive_web_enhance_cards_enabled": False,
}

_BEARER = (
    "Bearer AAAAAAAAAAAAAAAAAAAAANRILgAAAAAAnNwIzUejRCOuH5E6I8xnZz4puTs"
    "%3D1Zv7ttfk8LF81IUq16cHjhLTvJu4FA33AGWWjCpTnA"
)


class TwitterScraper:
    def __init__(self):
        self.auth_token      = os.getenv("TWITTER_AUTH_TOKEN", "")
        self.ct0             = os.getenv("TWITTER_CT0", "")
        self.client: Optional[httpx.AsyncClient] = None
        self._uid_cache: dict[str, str] = {}

    # ── HTTP client ────────────────────────────────

    async def _client(self) -> httpx.AsyncClient:
        if self.client is None or self.client.is_closed:
            headers = {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0.0.0 Safari/537.36"
                ),
                "Authorization":              _BEARER,
                "x-twitter-active-user":      "yes",
                "x-twitter-client-language":  "en",
            }
            cookies = {}
            if self.auth_token and self.ct0:
                cookies = {"auth_token": self.auth_token, "ct0": self.ct0}
                headers["x-csrf-token"] = self.ct0

            self.client = httpx.AsyncClient(
                headers=headers, cookies=cookies,
                timeout=30.0, follow_redirects=True,
            )
        return self.client

    # ── Public API ─────────────────────────────────

    async def get_user_id(self, screen_name: str) -> Optional[str]:
        if screen_name in self._uid_cache:
            return self._uid_cache[screen_name]

        client = await self._client()
        try:
            resp = await client.get(
                _URL_USER,
                params={
                    "variables": json.dumps({"screen_name": screen_name, "withSafetyModeUserFields": True}),
                    "features":  json.dumps(_FEATURES),
                },
            )
            if resp.status_code == 200:
                uid = (
                    resp.json()
                    .get("data", {})
                    .get("user", {})
                    .get("result", {})
                    .get("rest_id")
                )
                if uid:
                    self._uid_cache[screen_name] = uid
                    return uid
            logger.warning(f"get_user_id {screen_name}: HTTP {resp.status_code}")
        except Exception as e:
            logger.error(f"get_user_id {screen_name}: {e}")
        return None

    async def check_user_exists(self, screen_name: str) -> bool:
        return await self.get_user_id(screen_name) is not None

    async def get_latest_tweets(self, screen_name: str, count: int = 5) -> list:
        uid = await self.get_user_id(screen_name)
        if not uid:
            return []

        client = await self._client()
        try:
            resp = await client.get(
                _URL_TWEETS,
                params={
                    "variables": json.dumps({
                        "userId": uid, "count": count,
                        "includePromotedContent": False,
                        "withQuickPromoteEligibilityTweetFields": True,
                        "withVoice": True, "withV2Timeline": True,
                    }),
                    "features": json.dumps(_FEATURES),
                },
            )
            if resp.status_code != 200:
                logger.warning(f"get_latest_tweets {screen_name}: HTTP {resp.status_code}")
                if resp.status_code in (401, 403):
                    await self.close()
                return []
            return self._parse_tweets(resp.json(), screen_name)
        except Exception as e:
            logger.error(f"get_latest_tweets {screen_name}: {e}")
            return []

    async def close(self):
        if self.client and not self.client.is_closed:
            await self.client.aclose()
        self.client = None

    # ── Parsing ────────────────────────────────────

    def _parse_tweets(self, data: dict, screen_name: str) -> list:
        tweets = []
        try:
            instructions = (
                data["data"]["user"]["result"]["timeline_v2"]["timeline"]
                .get("instructions", [])
            )
            for instr in instructions:
                if instr.get("type") != "TimelineAddEntries":
                    continue
                for entry in instr.get("entries", []):
                    content = entry.get("content", {})
                    if content.get("entryType") != "TimelineTimelineItem":
                        continue
                    result = (
                        content.get("itemContent", {})
                        .get("tweet_results", {})
                        .get("result", {})
                    )
                    t = self._extract_tweet(result, screen_name)
                    if t:
                        tweets.append(t)
        except (KeyError, TypeError) as e:
            logger.error(f"_parse_tweets: {e}")
        return tweets

    def _extract_tweet(self, result: dict, screen_name: str) -> Optional[dict]:
        try:
            if result.get("__typename") == "TweetWithVisibilityResults":
                result = result.get("tweet", {})
            if result.get("__typename") != "Tweet":
                return None

            legacy     = result.get("legacy", {})
            user_leg   = (
                result.get("core", {})
                .get("user_results", {})
                .get("result", {})
                .get("legacy", {})
            )

            tweet_id   = legacy.get("id_str", "")
            full_text  = legacy.get("full_text", "")
            is_rt      = full_text.startswith("RT @")
            is_reply   = legacy.get("in_reply_to_status_id_str") is not None
            is_quote   = result.get("quoted_status_result") is not None

            rt_user = None
            if is_rt:
                rt_res  = legacy.get("retweeted_status_result", {}).get("result", {})
                if rt_res.get("__typename") == "TweetWithVisibilityResults":
                    rt_res = rt_res.get("tweet", {})
                rt_leg  = rt_res.get("legacy", {})
                rt_u    = rt_res.get("core", {}).get("user_results", {}).get("result", {}).get("legacy", {})
                full_text = rt_leg.get("full_text", full_text)
                rt_user   = rt_u.get("screen_name", "")

            # Media
            media_urls = []
            for m in legacy.get("extended_entities", {}).get("media", []):
                if m.get("type") == "photo":
                    media_urls.append(m.get("media_url_https", ""))
                elif m.get("type") == "video":
                    mp4s = [v for v in m.get("video_info", {}).get("variants", [])
                            if v.get("content_type") == "video/mp4"]
                    if mp4s:
                        media_urls.append(max(mp4s, key=lambda x: x.get("bitrate", 0))["url"])

            # Timestamp
            try:
                ts = datetime.strptime(
                    legacy.get("created_at", ""), "%a %b %d %H:%M:%S %z %Y"
                ).isoformat()
            except (ValueError, TypeError):
                ts = legacy.get("created_at", "")

            sn = user_leg.get("screen_name", screen_name)
            return {
                "id":             tweet_id,
                "text":           full_text,
                "created_at":     ts,
                "screen_name":    sn,
                "name":           user_leg.get("name", ""),
                "is_retweet":     is_rt,
                "is_reply":       is_reply,
                "is_quote":       is_quote,
                "retweeted_user": rt_user,
                "media_urls":     media_urls,
                "likes":          legacy.get("favorite_count", 0),
                "retweets":       legacy.get("retweet_count", 0),
                "replies":        legacy.get("reply_count", 0),
                "url":            f"https://x.com/{sn}/status/{tweet_id}",
            }
        except Exception as e:
            logger.error(f"_extract_tweet: {e}")
            return None


# Singleton
scraper = TwitterScraper()