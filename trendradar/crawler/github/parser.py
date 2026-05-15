# coding=utf-8
"""
GitHub Trending HTML 解析器

解析 https://github.com/trending 页面，提取仓库信息
"""

import re
from typing import Any, Dict, List

from bs4 import BeautifulSoup

# GitHub Trending 页面的 HTML 结构解析

# 仓库名提取正则：从 "/owner/repo" 提取
_REPO_PATH_RE = re.compile(r"^/([^/]+/[^/]+)/?$")

# 数字提取：从 "1,234" 提取整数
_NUM_RE = re.compile(r"[,\d]+")


def _extract_number(text: str) -> int:
    """从文本中提取数字（处理逗号分隔）"""
    text = text.strip().replace(",", "")
    match = _NUM_RE.match(text)
    if match:
        try:
            return int(match.group())
        except ValueError:
            return 0
    return 0


def parse_trending_page(html_content: str) -> List[Dict[str, Any]]:
    """
    解析 GitHub Trending HTML 页面

    Args:
        html_content: 原始 HTML 内容

    Returns:
        仓库列表，每项包含：
        - rank: 排名
        - name: 仓库名（owner/repo）
        - url: GitHub URL
        - description: 仓库描述
        - stars: 总 stars
        - forks: 总 forks
        - language: 主要语言
        - stars_today: 今日新增 stars（仅 daily 页面有）
    """
    soup = BeautifulSoup(html_content, "html.parser")
    articles = soup.select("article.Box-row")

    repos: List[Dict[str, Any]] = []

    for idx, article in enumerate(articles, start=1):
        # 仓库名：h2 > a[href="/owner/repo"]
        h2 = article.select_one("h2.h3.lh-condensed a")
        if not h2:
            continue

        repo_path = h2.get("href", "").strip()
        match = _REPO_PATH_RE.match(repo_path)
        if not match:
            continue

        name = match.group(1)
        url = f"https://github.com{repo_path}"

        # 描述：p.col-9
        desc_el = article.select_one("p.col-9")
        description = desc_el.get_text(strip=True) if desc_el else ""

        # Stars: <a href="/owner/repo/stargazers"> 内的文本
        stars_el = article.select_one('a[href$="/stargazers"]')
        stars_text = stars_el.get_text(strip=True) if stars_el else ""
        stars = _extract_number(stars_text)

        # Forks: <a href="/owner/repo/network/members"> 内的文本
        forks_el = article.select_one('a[href$="/network/members"]')
        forks_text = forks_el.get_text(strip=True) if forks_el else ""
        forks = _extract_number(forks_text)

        # 语言：span[itemprop="programmingLanguage"]
        lang_el = article.select_one('span[itemprop="programmingLanguage"]')
        language = lang_el.get_text(strip=True) if lang_el else ""

        # 今日新增 stars：float-right span（仅 daily 页面）
        stars_today = 0
        float_right = article.select_one("div.float-right")
        if float_right:
            span = float_right.select_one("span")
            if span:
                stars_today = _extract_number(span.get_text(strip=True))

        repos.append({
            "rank": idx,
            "name": name,
            "url": url,
            "description": description,
            "stars": stars,
            "forks": forks,
            "language": language,
            "stars_today": stars_today,
        })

    return repos
