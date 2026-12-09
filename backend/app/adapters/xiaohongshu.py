from itertools import cycle

from app.engine import ContentType, NormalizedContent, Platform, SourceType
from app.engine.contracts import strict_id

from .base import PlatformAdapter

API = "/api/v1/xiaohongshu/app_v2/"


def _image_url(image):
    if isinstance(image, str):
        return image
    for key in ("url_size_large", "url_default", "url", "url_pre"):
        if image.get(key):
            return image[key]
    return next(
        (info["url"] for info in image.get("info_list", []) if info.get("url")), None
    )


def _notes(data):
    if isinstance(data, list):
        entries = data
    elif "note_id" in data or ("id" in data and "user" in data):
        entries = [data]
    else:
        entries = data.get("items", data.get("notes", data.get("note_list", [])))
    for entry in entries:
        if "note_list" in entry:
            yield from entry["note_list"]
        elif "note" in entry or "note_card" in entry:
            yield entry.get("note") or entry["note_card"]
        elif entry.get("model_type", "note") == "note" and (
            "id" in entry or "note_id" in entry
        ):
            yield entry


class XiaohongshuAdapter(PlatformAdapter):
    platform = Platform.XIAOHONGSHU

    def __init__(self, config, **kwargs):
        super().__init__(config, **kwargs)
        self._sorts = cycle(("popularity_descending", "collect_descending"))

    def _post(self, row, source):
        post_id = strict_id(row.get("id", row.get("note_id")))
        author = row.get("user", {})
        stats = row.get("interact_info", row)
        pictures = [
            _image_url(img)
            for img in row.get("image_list", row.get("images_list", []))[:4]
        ]
        pictures = [url for url in pictures if url]
        is_video = row.get("type") == "video"
        cover = _image_url(row.get("cover") or {})
        return NormalizedContent(
            platform=self.platform,
            content_id=post_id,
            creator_uid=author.get("userid", author.get("user_id")),
            creator_nickname=author.get("nickname", ""),
            creator_avatar_url=author.get("image") or author.get("avatar"),
            creator_follower_count=author.get("follower_count", 0),
            content_type=ContentType.VIDEO if is_video else ContentType.IMAGE_POST,
            source_type=source,
            title=row.get("title") or row.get("display_title", ""),
            body_text=row.get("desc", ""),
            published_at=row.get("time", row.get("publish_time")),
            media_urls=[] if is_video else pictures,
            cover_url=cover or next(iter(pictures), None),
            hashtags=[
                tag["name"] for tag in row.get("tag_list", []) if tag.get("name")
            ],
            origin_url=row.get("share_url")
            or f"https://www.xiaohongshu.com/explore/{post_id}",
            likes=stats.get("liked_count", stats.get("likes", 0)),
            comments=stats.get("comment_count", stats.get("comments_count", 0)),
            collects=stats.get("collected_count", stats.get("collect_count")),
            shares=stats.get("share_count", stats.get("shared_count", 0)),
        )

    async def fetch_creator_posts(self, creator_uid, limit=10):
        uid = strict_id(creator_uid)
        if limit <= 0:
            return []
        data = await self._data(
            "GET",
            API + "get_user_posted_notes",
            params={"user_id": uid},
        )
        return [
            self._post(row, SourceType.SEED)
            for row in list(_notes(data.get("data", data)))[: max(0, limit)]
        ]

    async def search_contents(self, keyword, max_pages=None):
        query = {
            "keyword": keyword,
            "note_type": "不限",
            "time_filter": "一天内",
            "sort_type": next(self._sorts),
        }
        posts = {}
        for page in range(1, self.search_pages(max_pages) + 1):
            data = await self._data(
                "GET", API + "search_notes", params={**query, "page": page}
            )
            data = data.get("data", data)
            for row in _notes(data):
                key = self.platform, strict_id(row.get("id", row.get("note_id")))
                if key in posts:
                    continue
                # Search cards sometimes carry only the title or a shortened caption.
                if row.get("desc") is None or row.get("desc_truncated"):
                    post = await self.fetch_content_detail(key[1])
                else:
                    post = self._post(row, SourceType.SEARCH)
                posts[post.key] = post
            if not (
                data.get("has_more", True)
                and data.get("search_id")
                and data.get("search_session_id")
            ):
                break
            query.update(
                search_id=data["search_id"], search_session_id=data["search_session_id"]
            )
        return list(posts.values())

    async def fetch_content_detail(self, content_id, *, source_type=SourceType.SEARCH):
        post_id = strict_id(content_id)
        data = await self._data(
            "GET", API + "get_image_note_detail", params={"note_id": post_id}
        )
        if isinstance(data, dict):
            data = data.get("data", data)
        for row in _notes(data):
            if strict_id(row.get("id", row.get("note_id"))) == post_id:
                return self._post(row, source_type)
        raise LookupError(f"Missing Xiaohongshu note {post_id}")
