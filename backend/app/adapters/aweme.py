"""Common TikHub App V3 homepage and detail responses used by Douyin and TikTok."""

from app.engine import NormalizedContent, Platform, SourceType
from app.engine.contracts import strict_id

from .base import PlatformAdapter


def first_url(field):
    if isinstance(field, str):
        return field or None
    urls = (field or {}).get("url_list") or []
    return urls[0] if urls else None


class AwemeAdapter(PlatformAdapter):
    @property
    def app_path(self):
        return f"/api/v1/{self.platform.value}/app/v3"

    def _post(self, row, source):
        author, video, stats = (
            row["author"],
            row.get("video", {}),
            row.get("statistics", {}),
        )
        post_id = strict_id(row["aweme_id"])
        uid = author.get("sec_uid")
        if self.platform == Platform.TIKTOK:
            uid = author.get("uid", uid)
        title = row.get("desc", "")
        if self.platform == Platform.DOUYIN:
            origin = f"https://www.douyin.com/video/{post_id}"
        else:
            handle = author.get("unique_id")
            origin = (
                f"https://www.tiktok.com/@{handle}/video/{post_id}" if handle else None
            )
        play_url = first_url(video.get("play_addr"))
        return NormalizedContent(
            platform=self.platform,
            content_id=post_id,
            creator_uid=uid,
            source_type=source,
            title=title,
            body_text=title,
            creator_nickname=author.get("nickname", ""),
            creator_avatar_url=first_url(author.get("avatar_thumb")),
            creator_follower_count=author.get("follower_count", 0),
            published_at=row.get("create_time"),
            origin_url=row.get("share_url") or origin,
            cover_url=first_url(video.get("cover")),
            media_urls=[play_url] if play_url else [],
            hashtags=[
                tag["cha_name"]
                for tag in row.get("cha_list") or []
                if tag.get("cha_name")
            ]
            or [
                tag["hashtag_name"]
                for tag in row.get("text_extra") or []
                if tag.get("hashtag_name")
            ],
            likes=stats.get("digg_count", 0),
            comments=stats.get("comment_count", 0),
            shares=stats.get("share_count", 0),
            collects=stats.get("collect_count"),
            plays=stats.get("play_count") if self.platform == Platform.TIKTOK else None,
        )

    async def fetch_creator_posts(self, creator_uid, limit=10):
        uid = strict_id(creator_uid)
        if limit <= 0:
            return []
        param = "sec_user_id"
        if self.platform == Platform.TIKTOK and not uid.startswith("MS4"):
            if uid.isdecimal():
                profile = await self._data(
                    "GET",
                    self.app_path + "/handler_user_profile",
                    params={"user_id": uid},
                )
                uid = strict_id(profile["user"]["sec_uid"])
            else:
                param = "unique_id"
        data = await self._data(
            "GET",
            self.app_path + "/fetch_user_post_videos",
            params={param: uid, "count": min(limit, 20)},
        )
        return [self._post(row, SourceType.SEED) for row in data["aweme_list"][:limit]]

    async def fetch_content_detail(self, content_id, *, source_type=SourceType.SEARCH):
        data = await self._data(
            "GET",
            self.app_path + "/fetch_one_video",
            params={"aweme_id": strict_id(content_id)},
        )
        rows = data.get("aweme_list") or []
        row = data.get("aweme_detail") or (rows[0] if rows else data)
        return self._post(row, source_type)
