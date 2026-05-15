# coding=utf-8
"""
独立测试脚本：从数据库读取今日数据，发送到钉钉

用法:
    uv run python test_dingtalk.py --webhook "https://oapi.dingtalk.com/robot/send?access_token=xxx" --secret "SECxxx"

    --db 参数可选，默认使用今天日期的数据库文件
    uv run python test_dingtalk.py --webhook "..." --secret "..." --db output/news/2026-05-12.db
"""

import argparse
import sqlite3
import sys
import time
import hmac
import hashlib
import base64
import os
from urllib.parse import quote_plus
from pathlib import Path
from datetime import datetime

import requests
from dotenv import load_dotenv


def compute_dingtalk_signature(webhook_url: str, secret: str) -> str:
    """计算钉钉加签 URL"""
    timestamp = str(int(round(time.time() * 1000)))
    string_to_sign = f"{timestamp}\n{secret}"
    hmac_code = hmac.new(
        secret.encode("utf-8"),
        string_to_sign.encode("utf-8"),
        digestmod=hashlib.sha256,
    ).digest()
    sign = quote_plus(base64.b64encode(hmac_code))
    separator = "&" if "?" in webhook_url else "?"
    return f"{webhook_url}{separator}timestamp={timestamp}&sign={sign}"


def load_news_from_db(db_path: str) -> list:
    """从数据库读取新闻"""
    if not Path(db_path).exists():
        print(f"数据库文件不存在: {db_path}")
        sys.exit(1)

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    cur.execute("""
        SELECT platform_id, title, rank, url, first_crawl_time
        FROM news_items
        WHERE platform_id IS NOT NULL
        ORDER BY platform_id, rank
    """)

    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    print(f"从数据库读取 {len(rows)} 条新闻: {db_path}")
    return rows


def build_markdown(news_rows: list, limit: int = 20) -> str:
    """构建钉钉 Markdown 消息"""
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [f"## TrendRadar 测试报告 - {now}\n"]
    lines.append(f"**数据来源**: 数据库\n")
    lines.append(f"**总计**: {len(news_rows)} 条，展示前 {min(limit, len(news_rows))} 条\n")

    # 按平台分组
    from collections import defaultdict
    by_platform = defaultdict(list)
    for row in news_rows[:limit]:
        by_platform[row["platform_id"]].append(row)

    for platform, items in by_platform.items():
        lines.append(f"\n### {platform} ({len(items)} 条)")
        for item in items:
            rank = item.get("rank") or "?"
            title = item.get("title", "")
            url = item.get("url", "")
            if url:
                lines.append(f"  {rank}. [{title}]({url})")
            else:
                lines.append(f"  {rank}. {title}")

    lines.append("\n---\n_这是测试推送，非调度触发_")
    return "\n".join(lines)


def send_to_dingtalk(webhook_url: str, secret: str, text: str, title: str) -> bool:
    """发送到钉钉"""
    url = compute_dingtalk_signature(webhook_url, secret) if secret else webhook_url
    payload = {
        "msgtype": "markdown",
        "markdown": {"title": title, "text": text},
    }
    resp = requests.post(url, json=payload, timeout=30)
    result = resp.json()
    if resp.status_code == 200 and result.get("errcode") == 0:
        print("钉钉发送成功!")
        return True
    print(f"钉钉发送失败: status={resp.status_code}, response={result}")
    return False


def main():
    # 加载 .env
    load_dotenv()

    parser = argparse.ArgumentParser(description="从数据库读取新闻并发送到钉钉")
    parser.add_argument("--webhook", default="", help="钉钉 Webhook URL（默认读 .env 中 DINGTALK_WEBHOOK_URL）")
    parser.add_argument("--secret", default="", help="钉钉加签密钥（默认读 .env 中 DINGTALK_SECRET）")
    parser.add_argument("--db", default="", help="数据库文件路径")
    parser.add_argument("--limit", type=int, default=20, help="展示条数")
    args = parser.parse_args()

    # .env 兜底
    webhook = args.webhook or os.environ.get("DINGTALK_WEBHOOK_URL", "")
    secret = args.secret or os.environ.get("DINGTALK_SECRET", "")
    if not webhook:
        print("错误: 请提供 --webhook 或在 .env 中配置 DINGTALK_WEBHOOK_URL")
        sys.exit(1)

    # 默认数据库
    if not args.db:
        today = datetime.now().strftime("%Y-%m-%d")
        args.db = f"output/news/{today}.db"

    # 读取数据
    news_rows = load_news_from_db(args.db)

    # 构建消息
    text = build_markdown(news_rows, limit=args.limit)

    # 发送
    ok = send_to_dingtalk(webhook, secret, text, "TrendRadar 测试报告")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
