from app.engine import Platform, SourceType
from app.engine.contracts import strict_id

from .aweme import AwemeAdapter


class DouyinAdapter(AwemeAdapter):
    platform = Platform.DOUYIN

    async def search_contents(self, keyword, max_pages=None):
        query = {
            "keyword": keyword,
            "cursor": 0,
            "sort_type": "1",
            "publish_time": "1",
            "content_type": "1",
            "search_id": "",
            "backtrace": "",
        }
        posts = {}
        for _ in range(self.search_pages(max_pages)):
            data = await self._data(
                "POST", "/api/v1/douyin/search/fetch_video_search_v2", json=query
            )
            for entry in data.get("business_data", data.get("data", [])):
                row = entry.get("data", entry).get("aweme_info")
                if row:
                    post = self._post(row, SourceType.SEARCH)
                    posts[post.key] = post
            cursor = data.get("cursor")
            if not data.get("has_more") or cursor in (None, query["cursor"]):
                break
            query.update(
                cursor=cursor,
                search_id=data.get("search_id")
                or data.get("log_pb", {}).get("impr_id", ""),
                backtrace=data.get("backtrace", ""),
            )
        return list(posts.values())

    async def fetch_billboard(self, keyword="", limit=10):
        if limit <= 0:
            return []
        data = await self._data(
            "POST",
            "/api/v1/douyin/billboard/fetch_hot_total_video_list",
            json={"page": 1, "page_size": limit, "date_window": 24, "keyword": keyword},
        )
        if isinstance(data, dict):
            data = data.get("data", data)
        rows = (
            data if isinstance(data, list) else data.get("list", data.get("items", []))
        )
        posts = {}
        for entry in rows[:limit]:
            row = entry.get("aweme_info", entry)
            if "author" in row and "aweme_id" in row:
                post = self._post(row, SourceType.BILLBOARD)
            else:
                content_id = strict_id(
                    row.get("item_id", row.get("itemId", row.get("aweme_id")))
                )
                if content_id in posts:
                    continue
                post = await self.fetch_content_detail(
                    content_id, source_type=SourceType.BILLBOARD
                )
            posts[post.content_id] = post
        return list(posts.values())
