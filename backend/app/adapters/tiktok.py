import re
from urllib.parse import quote

from app.engine import NormalizedContent, Platform, SourceType
from app.engine.contracts import strict_id

from .aweme import AwemeAdapter


class TikTokAdapter(AwemeAdapter):
    platform = Platform.TIKTOK
    page_size = 10

    async def _actor_rows(self, actor_id, inputs, limit):
        actor = quote(actor_id.replace("/", "~"), safe="~")
        rows = await self._request(
            "POST",
            f"acts/{actor}/run-sync-get-dataset-items",
            apify=True,
            params={"limit": limit},
            json=inputs,
        )
        return rows[:limit]

    async def _actor(self, inputs, limit, source):
        rows = await self._actor_rows(
            self.config.apify_actor_id,
            {**inputs, "resultsPerPage": limit, "shouldDownloadVideos": False},
            limit,
        )
        posts = []
        for row in rows:
            if row.get("error"):
                raise ValueError("Apify actor returned a dataset error")
            author, video = row["authorMeta"], row.get("videoMeta", {})
            posts.append(
                NormalizedContent(
                    platform=self.platform,
                    content_id=row["id"],
                    creator_uid=author.get("id", author.get("secUid")),
                    creator_nickname=author.get("nickName") or author.get("name", ""),
                    creator_avatar_url=author.get("avatar"),
                    creator_follower_count=author.get("fans", 0),
                    title=row.get("text", ""),
                    body_text=row.get("text", ""),
                    published_at=row.get("createTimeISO") or row.get("createTime"),
                    hashtags=[
                        x["name"] for x in row.get("hashtags", []) if x.get("name")
                    ],
                    source_type=source,
                    origin_url=row.get("webVideoUrl"),
                    cover_url=video.get("coverUrl"),
                    media_urls=row.get("mediaUrls") or [],
                    likes=row.get("diggCount", 0),
                    comments=row.get("commentCount", 0),
                    collects=row.get("collectCount"),
                    shares=row.get("shareCount", 0),
                    plays=row.get("playCount"),
                )
            )
        return posts

    async def _search_actor(self, keyword, pages):
        limit = pages * self.page_size
        rows = await self._actor_rows(
            self.config.apify_search_actor_id,
            {
                "search": [keyword],
                "endPage": pages,
                "maxItems": limit,
                "dateRange": "YESTERDAY",
                "sortType": "MOST_LIKED",
            },
            limit,
        )
        posts = {}
        for row in rows:
            if row.get("noResults"):
                continue
            stats, video = row["stats"], row.get("video") or {}
            description = row.get("desc") or ""
            item = NormalizedContent(
                platform=self.platform,
                source_type=SourceType.SEARCH,
                content_id=row["id"],
                creator_uid=row["authorId"],
                creator_nickname=row.get("author") or row.get("nickname"),
                creator_avatar_url=row.get("avatarThumb"),
                creator_follower_count=(row.get("authorStats") or {}).get(
                    "followerCount"
                )
                or 0,
                title=description,
                body_text=description,
                hashtags=re.findall(r"#(\w+)", description),
                published_at=row.get("createTime"),
                origin_url=row.get("url"),
                cover_url=video.get("cover") or video.get("originCover"),
                media_urls=[video["playAddr"]] if video.get("playAddr") else [],
                likes=stats.get("diggCount", 0),
                comments=stats.get("commentCount", 0),
                shares=stats.get("shareCount", 0),
                collects=stats.get("collectCount"),
                plays=stats.get("playCount"),
            )
            posts[item.key] = item
        return list(posts.values())

    async def fetch_creator_posts(self, creator_uid, limit=10):
        if self.config.tiktok_provider == "tikhub":
            return await super().fetch_creator_posts(creator_uid, limit)
        uid = strict_id(creator_uid)
        return (
            await self._actor({"profiles": [uid]}, limit, SourceType.SEED)
            if limit > 0
            else []
        )

    async def fetch_content_detail(self, content_id, *, source_type=SourceType.SEARCH):
        if self.config.tiktok_provider == "tikhub":
            return await super().fetch_content_detail(
                content_id, source_type=source_type
            )
        post_id = strict_id(content_id)
        posts = await self._actor(
            {"postURLs": [f"https://www.tiktok.com/@_/video/{post_id}"]}, 1, source_type
        )
        if not posts or posts[0].content_id != post_id:
            raise LookupError(f"Missing TikTok video {post_id}")
        return posts[0]

    async def search_contents(self, keyword, max_pages=None):
        pages = self.search_pages(max_pages)
        if not pages:
            return []
        if self.config.tiktok_provider == "apify":
            return await self._search_actor(keyword, pages)
        posts = {}
        offset = 0
        for _ in range(pages):
            data = await self._data(
                "GET",
                self.app_path + "/fetch_video_search_result",
                params={
                    "keyword": keyword,
                    "offset": offset,
                    "count": self.page_size,
                    "sort_type": 1,
                    "publish_time": 1,
                },
            )
            rows = data.get("search_item_list", data.get("data", []))
            for entry in rows:
                row = entry.get("aweme_info", entry)
                if "aweme_id" in row:
                    post = self._post(row, SourceType.SEARCH)
                    posts[post.key] = post
            if not data.get("has_more") or not rows:
                break
            offset = data.get("cursor", offset + len(rows))
        return list(posts.values())
