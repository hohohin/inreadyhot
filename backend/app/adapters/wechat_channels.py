import logging
import re
from html import unescape

import httpx

from app.engine import NormalizedContent, Platform, SourceType
from app.engine.contracts import strict_id

from .base import PlatformAdapter

API = "/api/v1/wechat_channels/v2/"
logger = logging.getLogger(__name__)


class WechatChannelsAdapter(PlatformAdapter):
    platform = Platform.WECHAT_CHANNELS
    min_timeout = 30.0

    def _post(self, row, source, username=None):
        media = row.get("media") or {}
        if isinstance(media, list):
            media = next(iter(media), {})
        text = row.get("title") or row.get("description", "")
        # Copy only thumbnail metadata from the simplified response.
        return NormalizedContent(
            platform=self.platform,
            content_id=row.get("object_id", row.get("id")),
            creator_uid=row.get("username", username),
            creator_nickname=row.get("nickname", ""),
            title=text,
            body_text=text,
            source_type=source,
            published_at=row.get("create_time"),
            cover_url=row.get("cover_url")
            or row.get("thumb_url")
            or media.get("cover_url")
            or media.get("thumb_url")
            or media.get("thumbUrl"),
            origin_url=row.get("share_url"),
            likes=row.get("like_count", 0),
            comments=row.get("comment_count", 0),
            collects=row.get("fav_count", row.get("collect_count")),
            shares=row.get("forward_count", 0),
        )

    async def fetch_creator_posts(self, creator_uid, limit=10):
        uid = strict_id(creator_uid)
        if limit <= 0:
            return []
        data = await self._data(
            "POST", API + "fetch_user_videos", json={"username": uid, "raw": False}
        )
        return [
            self._post(row, SourceType.SEED, uid)
            for row in data["videos"][: max(0, limit)]
        ]

    async def _detail(self, id_type, value, source):
        data = await self._data(
            "POST",
            API + "fetch_video_detail",
            json={id_type: strict_id(value), "raw": False},
        )
        return self._post(data, source)

    async def fetch_content_detail(self, content_id, *, source_type=SourceType.SEARCH):
        return await self._detail("object_id", content_id, source_type)

    async def search_contents(self, keyword, max_pages=None):
        query = {
            "keyword": keyword,
            "business_type": "video",
            "publish_time": "day",
            "sort": "hot",
            "raw": False,
        }
        terms = keyword.casefold().split()
        if not terms:
            return []
        candidates = {}
        for _ in range(self.search_pages(max_pages)):
            data = await self._data(
                "POST", "/api/v1/wechat_search/v2/fetch_search", json=query
            )
            for hit in data["items"]:
                title = unescape(
                    re.sub(r"<[^>]*>", "", hit.get("title") or hit.get("desc") or "")
                )
                if all(term in title.casefold() for term in terms):
                    export_id = hit.get("export_id", hit.get("exportId"))
                    if export_id is not None:
                        candidates[strict_id(export_id)] = title
            cursor = data.get("cursor")
            if (
                not data.get("continue_flag", True)
                or not cursor
                or cursor == query.get("cursor")
            ):
                break
            query["cursor"] = cursor
        posts = {}
        for export_id, title in candidates.items():
            try:
                post = await self._detail("export_id", export_id, SourceType.SEARCH)
            except httpx.HTTPError as exc:
                logger.warning(
                    "WeChat candidate detail failed (%s)", type(exc).__name__
                )
                continue
            if not post.title:
                post.title = post.body_text = title
            posts[post.key] = post
        return list(posts.values())
