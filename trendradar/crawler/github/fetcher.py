# coding=utf-8
"""
GitHub Trending 抓取器

从 GitHub Trending 页面抓取热门仓库数据，支持按语言和时期过滤
"""

import time
import random
import logging
from dataclasses import dataclass
from typing import List, Dict, Optional, Tuple

import requests

from trendradar.storage.base import RepoItem, RepoData
from trendradar.crawler.github.parser import parse_trending_page
from trendradar.utils.time import DEFAULT_TIMEZONE

logger = logging.getLogger(__name__)

# Trending 时期参数映射
_PERIOD_PARAMS = {
    "daily": "",
    "weekly": "weekly",
    "monthly": "monthly",
}

# 时期显示名称
_PERIOD_NAMES = {
    "daily": "GitHub Trending Today",
    "weekly": "GitHub Trending This Week",
    "monthly": "GitHub Trending This Month",
}

# GitHub Trending 基础 URL
_BASE_URL = "https://github.com/trending"

# GitHub API 基础 URL（用于获取仓库元数据）
_API_URL = "https://api.github.com/repos/{name}"

_USER_AGENT = "TrendRadar/1.0 GitHub Trending Monitor (https://github.com/trendradar)"


class GitHubFetcher:
    """GitHub Trending 抓取器"""

    def __init__(
        self,
        languages: Optional[List[str]] = None,
        max_repos: int = 25,
        request_interval: int = 3000,
        timeout: int = 15,
        use_proxy: bool = False,
        proxy_url: str = "",
        timezone: str = DEFAULT_TIMEZONE,
        use_api_fallback: bool = True,
    ):
        """
        初始化抓取器

        Args:
            languages: 要跟踪的编程语言列表（None/空=所有语言）
            max_repos: 每个时期最多保留的仓库数
            request_interval: 请求间隔（毫秒）
            timeout: 请求超时（秒）
            use_proxy: 是否使用代理
            proxy_url: 代理 URL
            timezone: 时区
            use_api_fallback: 页面抓取失败时是否尝试 API 兜底
        """
        self.languages = languages or []
        self.max_repos = max_repos
        self.request_interval = request_interval
        self.timeout = timeout
        self.use_proxy = use_proxy
        self.proxy_url = proxy_url
        self.timezone = timezone
        self.use_api_fallback = use_api_fallback
        self.session = self._create_session()

    def _create_session(self) -> requests.Session:
        """创建请求会话"""
        session = requests.Session()
        session.headers.update({
            "User-Agent": _USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Accept-Encoding": "gzip, deflate, br",
        })

        if self.use_proxy and self.proxy_url:
            session.proxies = {
                "http": self.proxy_url,
                "https": self.proxy_url,
            }

        return session

    def _wait(self) -> None:
        """请求间隔 + 随机抖动"""
        jitter = random.uniform(0.8, 1.2)
        seconds = (self.request_interval / 1000) * jitter
        time.sleep(seconds)

    def fetch_period(self, period: str = "daily", language: str = "") -> Tuple[List[Dict], Optional[str]]:
        """
        抓取指定时期的热门仓库

        Args:
            period: "daily" / "weekly" / "monthly"
            language: 编程语言过滤（空=不过滤）

        Returns:
            (仓库列表, 错误信息) 元组
        """
        since = _PERIOD_PARAMS.get(period, "")

        # 构建 URL
        if language:
            url = f"{_BASE_URL}/{language.lower()}"
            if since:
                url += f"?since={since}"
        else:
            url = f"{_BASE_URL}"
            if since:
                url += f"?since={since}"

        try:
            self._wait()
            resp = self.session.get(url, timeout=self.timeout)
            resp.raise_for_status()
            repos = parse_trending_page(resp.text)

            if self.max_repos > 0:
                repos = repos[: self.max_repos]

            logger.info(f"[GitHub] 抓取成功: period={period} language={language} repos={len(repos)}")
            return repos, None

        except requests.RequestException as e:
            error_msg = f"抓取失败: period={period} language={language}: {e}"
            logger.warning(f"[GitHub] {error_msg}")
            return [], error_msg

    def _fetch_repo_api(self, name: str) -> Optional[Dict]:
        """通过 GitHub REST API 获取仓库元数据（兜底）"""
        try:
            self._wait()
            resp = self.session.get(_API_URL.format(name=name), timeout=self.timeout)
            if resp.status_code == 200:
                data = resp.json()
                return {
                    "name": data.get("full_name", name),
                    "description": data.get("description", ""),
                    "url": data.get("html_url", f"https://github.com/{name}"),
                    "stars": data.get("stargazers_count", 0),
                    "forks": data.get("forks_count", 0),
                    "language": data.get("language", ""),
                }
        except Exception as e:
            logger.debug(f"[GitHub] API 兜底失败: {name}: {e}")
        return None

    def fetch_all(self) -> RepoData:
        """
        抓取所有时期的热门仓库

        Returns:
            RepoData 对象
        """
        from trendradar.utils.time import get_configured_time

        now = get_configured_time(self.timezone)
        date_str = now.strftime("%Y-%m-%d")
        crawl_time = now.strftime("%H:%M")

        items: Dict[str, List[RepoItem]] = {}
        failed_periods: List[str] = []
        id_to_name: Dict[str, str] = {}

        # 确定要抓取的时期列表
        periods_to_fetch = list(_PERIOD_PARAMS.keys())

        # 确定要抓取的语言列表
        languages_to_fetch = self.languages if self.languages else [""]

        for period in periods_to_fetch:
            id_to_name[period] = _PERIOD_NAMES[period]
            period_repos: List[RepoItem] = []

            for language in languages_to_fetch:
                repos, error = self.fetch_period(period, language)

                if error:
                    failed_periods.append(f"{period}:{language}" if language else period)
                    continue

                for repo in repos:
                    item = RepoItem(
                        name=repo["name"],
                        period=period,
                        rank=repo["rank"],
                        description=repo.get("description", ""),
                        url=repo.get("url", ""),
                        stars=repo.get("stars", 0),
                        forks=repo.get("forks", 0),
                        language=repo.get("language", ""),
                        stars_today=repo.get("stars_today", 0),
                        crawl_time=crawl_time,
                        first_time=crawl_time,
                        last_time=crawl_time,
                        count=1,
                    )
                    period_repos.append(item)

            # 按 stars 降序排列，限制数量
            period_repos.sort(key=lambda x: x.stars, reverse=True)
            if self.max_repos > 0:
                period_repos = period_repos[: self.max_repos]

            # 重新分配排名
            for idx, repo in enumerate(period_repos, start=1):
                repo.rank = idx

            if period_repos:
                items[period] = period_repos
            else:
                if f"{period}" not in [p.split(":")[0] for p in failed_periods]:
                    failed_periods.append(period)

        repo_data = RepoData(
            date=date_str,
            crawl_time=crawl_time,
            items=items,
            id_to_name=id_to_name,
            failed_periods=failed_periods,
        )

        total = repo_data.get_total_count()
        logger.info(f"[GitHub] 抓取完成: total_repos={total} date={date_str} failed={len(failed_periods)}")

        return repo_data

    @classmethod
    def from_config(cls, config: Dict, timezone: str = DEFAULT_TIMEZONE) -> "GitHubFetcher":
        """
        从配置字典创建抓取器

        Args:
            config: GitHub 配置字典
            timezone: 时区

        Returns:
            GitHubFetcher 实例
        """
        return cls(
            languages=config.get("LANGUAGES", []),
            max_repos=config.get("MAX_REPOS", 25),
            request_interval=config.get("REQUEST_INTERVAL", 3000),
            timeout=config.get("TIMEOUT", 15),
            use_proxy=config.get("USE_PROXY", False),
            proxy_url=config.get("PROXY_URL", ""),
            timezone=timezone,
        )
