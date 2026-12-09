import asyncio
import logging
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable, Mapping
from datetime import date
from threading import Lock
from typing import TypeVar

import httpx
from app.engine import (
    CreatorPostSummary,
    EngineConfig,
    NormalizedContent,
    Platform,
    SourceType,
)
from app.services.scoring import compute_weighted_engagement

MAX_SEARCH_PAGES_PER_KEYWORD = 2
logger = logging.getLogger(__name__)
T = TypeVar("T")
K = TypeVar("K")


class BudgetExhaustedError(RuntimeError):
    pass


class ApiCallBudget:
    """Process-local quota. Inject the same instance for all work charged to one account."""

    def __init__(
        self, daily_cap: int = 1000, *, today: Callable[[], date] = date.today
    ):
        self.daily_cap = daily_cap
        self._today = today
        self._day = today()
        self._calls = 0
        self._lock = Lock()

    def _rollover(self):
        day = self._today()
        if day != self._day:
            self._day = day
            self._calls = 0

    @property
    def calls(self) -> int:
        with self._lock:
            self._rollover()
            return self._calls

    def consume(self, configured_cap: int | None = None):
        with self._lock:
            self._rollover()
            cap = (
                self.daily_cap
                if configured_cap is None
                else min(self.daily_cap, configured_cap)
            )
            if self._calls >= cap:
                raise BudgetExhaustedError(f"Daily TikHub call cap reached ({cap})")
            self._calls += 1

    @staticmethod
    def search_pages(configured: int, requested: int | None = None) -> int:
        return max(
            0,
            min(
                MAX_SEARCH_PAGES_PER_KEYWORD,
                configured,
                configured if requested is None else requested,
            ),
        )


_account_budgets: dict[str, ApiCallBudget] = {}
_accounts_lock = Lock()


def _account_budget(api_key: str, daily_cap: int) -> ApiCallBudget:
    # Changing a limit during the day must preserve the account's already billed attempts.
    with _accounts_lock:
        if api_key not in _account_budgets:
            _account_budgets[api_key] = ApiCallBudget(daily_cap)
        budget = _account_budgets[api_key]
        budget.daily_cap = daily_cap
        return budget


async def run_isolated_tasks(
    tasks: Mapping[K, Awaitable[T]],
) -> tuple[dict[K, T], dict[K, Exception]]:
    values = await asyncio.gather(*tasks.values(), return_exceptions=True)
    results, errors = {}, {}
    for name, value in zip(tasks, values, strict=True):
        if isinstance(value, Exception):
            logger.warning("Task %s failed (%s)", name, type(value).__name__)
            errors[name] = value
        elif isinstance(value, BaseException):
            raise value
        else:
            results[name] = value
    return results, errors


class PlatformAdapter(ABC):
    platform: Platform
    min_timeout: float = 0

    def __init__(
        self,
        config: EngineConfig,
        *,
        client: httpx.AsyncClient | None = None,
        budget: ApiCallBudget | None = None,
        backoff_base: float = 0.5,
    ):
        self.config = config
        self.client = client if client is not None else httpx.AsyncClient()
        self._owns_client = client is None
        self.budget = budget or _account_budget(
            config.tikhub_api_key, config.daily_tikhub_call_cap
        )
        self.backoff_base = backoff_base

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.aclose()

    async def aclose(self):
        if self._owns_client:
            await self.client.aclose()

    def search_pages(self, requested: int | None) -> int:
        return ApiCallBudget.search_pages(
            self.config.max_search_pages_per_keyword, requested
        )

    async def _request(self, method, path, *, apify=False, **kwargs):
        if apify:
            url, token = f"https://api.apify.com/v2/{path}", self.config.apify_token
        else:
            url = self.config.tikhub_base_url.rstrip("/") + path
            token = self.config.tikhub_api_key
        timeout = max(
            self.min_timeout, self.config.platform_timeouts.get(self.platform, 30.0)
        )
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        for attempt in range(3):
            if not apify:
                self.budget.consume(self.config.daily_tikhub_call_cap)
            try:
                response = await self.client.request(
                    method, url, headers=headers, timeout=timeout, **kwargs
                )
                response.raise_for_status()
                return response.json()
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code
                if attempt == 2 or (status != 429 and not 500 <= status < 600):
                    raise
            except httpx.TransportError:
                if attempt == 2:
                    raise
            await asyncio.sleep(self.backoff_base * 2**attempt)

    async def _data(self, method, path, **kwargs):
        envelope = await self._request(method, path, **kwargs)
        if envelope.get("code", 200) not in (0, 200):
            raise ValueError(f"TikHub returned code {envelope['code']}")
        return envelope["data"]

    @abstractmethod
    async def fetch_creator_posts(
        self, creator_uid: str, limit: int = 10
    ) -> list[NormalizedContent]: ...

    @abstractmethod
    async def search_contents(
        self, keyword: str, max_pages: int | None = None
    ) -> list[NormalizedContent]: ...

    @abstractmethod
    async def fetch_content_detail(
        self, content_id: str, *, source_type: SourceType = SourceType.SEARCH
    ) -> NormalizedContent: ...

    async def fetch_creator_recent_for_baseline(
        self, creator_uid: str, limit: int = 10
    ) -> list[CreatorPostSummary]:
        posts = await self.fetch_creator_posts(creator_uid, limit)
        return [
            CreatorPostSummary(
                **post.model_dump(),
                weighted_engagement=compute_weighted_engagement(
                    post.likes, post.comments, post.collects, post.shares
                ),
            )
            for post in posts
        ]
