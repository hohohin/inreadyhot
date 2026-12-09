from datetime import UTC, datetime
from hashlib import sha256
from statistics import median

from app.engine import (
    ContentType,
    EngineConfig,
    NormalizedContent,
    Platform,
    SourceType,
)
from app.engine.contracts import strict_id
from app.services.scoring import select_lazy_baseline_candidates

from .base import PlatformAdapter, run_isolated_tasks
from .douyin import DouyinAdapter
from .tiktok import TikTokAdapter
from .wechat_channels import WechatChannelsAdapter
from .xiaohongshu import XiaohongshuAdapter

_ADAPTERS = {
    Platform.DOUYIN: DouyinAdapter,
    Platform.XIAOHONGSHU: XiaohongshuAdapter,
    Platform.WECHAT_CHANNELS: WechatChannelsAdapter,
    Platform.TIKTOK: TikTokAdapter,
}


class MockPlatformAdapter(PlatformAdapter):
    """Reproducible offline catalog with observable search/detail calls."""

    first_id = 1928374655647382910

    def __init__(self, platform, config=None):
        self.platform = Platform(platform)
        self.config = config or EngineConfig()
        self.calls = []
        self._catalog = {}

    async def aclose(self):
        pass

    @property
    def _creator(self):
        return (
            "v2_a1b2@finder"
            if self.platform == Platform.WECHAT_CHANNELS
            else "1928374655647382999"
        )

    def _item(self, uid, post_id, index, source):
        photo = self.platform == Platform.XIAOHONGSHU and index % 2 == 0
        item = NormalizedContent(
            platform=self.platform,
            content_id=post_id,
            creator_uid=uid,
            creator_nickname="示例博主",
            published_at=datetime(2026, 12, 9, 0, tzinfo=UTC),
            source_type=source,
            title="首饰 香薰 宠物用品",
            body_text="完整示例正文",
            hashtags=["选品"],
            content_type=ContentType.IMAGE_POST if photo else ContentType.VIDEO,
            cover_url="https://media.invalid/cover.jpg",
            media_urls=[f"https://media.invalid/{i}.jpg" for i in range(4)]
            if photo
            else [],
            likes=2000 + index,
            comments=8,
            collects=None if self.platform == Platform.WECHAT_CHANNELS else 5,
            shares=4,
            plays=25000 if self.platform == Platform.TIKTOK else None,
        )
        self._catalog[item.content_id] = item
        return item

    async def fetch_creator_posts(self, creator_uid, limit=10):
        uid = strict_id(creator_uid)
        start = self.first_id
        if uid != self._creator:
            start += int.from_bytes(sha256(uid.encode()).digest()[:6], "big")
        self.calls.append(("creator", uid))
        return [
            self._item(uid, str(start + i), i, SourceType.SEED) for i in range(limit)
        ]

    async def fetch_content_detail(self, content_id, *, source_type=SourceType.SEARCH):
        post_id = strict_id(content_id)
        self.calls.append(("detail", post_id))
        if post_id in self._catalog:
            return self._catalog[post_id].model_copy(
                update={"source_type": source_type}
            )
        return self._item(
            self._creator, post_id, int(post_id == str(self.first_id + 1)), source_type
        )

    async def search_contents(self, keyword, max_pages=None):
        pages = self.search_pages(max_pages)
        result = []
        for page in range(pages):
            self.calls.append(("search", page + 1))
            post_id = str(self.first_id + page)
            if self.platform == Platform.WECHAT_CHANNELS:
                export_id = f"export/{post_id}"
                hits = [
                    (keyword, export_id),
                    (keyword, export_id),
                    ("", "export/irrelevant"),
                ]
                for candidate in dict.fromkeys(
                    value for title, value in hits if keyword and keyword in title
                ):
                    self.calls.append(("export_detail", candidate))
                    result.append(
                        self._item(self._creator, post_id, page, SourceType.SEARCH)
                    )
            else:
                result.append(
                    self._item(self._creator, post_id, page, SourceType.SEARCH)
                )
        return result


def create_adapter(
    platform, config: EngineConfig, *, mock=False, **kwargs
) -> PlatformAdapter:
    platform = Platform(platform)
    if mock:
        return MockPlatformAdapter(platform, config)
    return _ADAPTERS[platform](config, **kwargs)


class AdapterRegistry:
    """Keep adapters and their provider/search session state for successive batches."""

    def __init__(self, config: EngineConfig, **options):
        self.adapters = {p: create_adapter(p, config, **options) for p in Platform}

    def get(self, platform: Platform | str) -> PlatformAdapter:
        return self.adapters[Platform(platform)]

    async def fetch_baseline_medians(self, items, known_seed_keys, cached_medians=None):
        """Fetch ten posts once per uncached shortlisted creator. Caller owns the 7-day cache."""
        medians = dict(cached_medians or {})
        shortlist = select_lazy_baseline_candidates(items, known_seed_keys)
        keys = dict.fromkeys(
            item.creator_key for item in shortlist if item.creator_key not in medians
        )
        tasks = {
            key: self.get(key[0]).fetch_creator_recent_for_baseline(key[1], 10)
            for key in keys
        }
        histories, errors = await run_isolated_tasks(tasks)
        for key, posts in histories.items():
            if posts:
                medians[key] = median(post.weighted_engagement for post in posts)
        return medians, errors

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        for adapter in self.adapters.values():
            await adapter.aclose()
