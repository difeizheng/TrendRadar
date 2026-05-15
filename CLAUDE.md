# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**TrendRadar** is a hot-topic aggregation and analysis tool. It scrapes trending topics from 11+ Chinese platforms + RSS feeds, filters by keywords or AI classification, optionally runs AI analysis, generates HTML reports, and pushes notifications to Feishu/DingTalk/WeCom/Telegram/Email/etc.

- **Version**: v6.6.2 (main) / MCP v4.0.4
- **Python**: 3.10+
- **License**: GPL-3.0

## Quick Commands

```bash
# Install dependencies
pip install -r requirements.txt

# Run main program (crawls → filters → analyzes → generates HTML → notifies → exits)
python -m trendradar

# Diagnostic commands
python -m trendradar --doctor            # Environment/config health check
python -m trendradar --show-schedule     # Show current scheduler state
python -m trendradar --test-notification # Send test notification

# Run MCP server locally (HTTP mode for AI clients)
python -m mcp_server --transport http --port 3333

# Docker (recommended for production)
cd TrendRadar_docker && docker compose up -d
```

## Architecture

### Module Structure

```
trendradar/
├── __main__.py          # Entry point: NewsAnalyzer class, orchestrates full pipeline
├── context.py           # AppContext: unified config wrapper, eliminates global state
├── core/                # Core logic
│   ├── analyzer.py      # Keyword matching, weight calculation, frequency counting
│   ├── frequency.py     # frequency_words.txt parser (regex, must-have, exclude, groups)
│   ├── scheduler.py     # Timeline-based scheduler (periods → day_plans → week_map)
│   ├── config.py        # YAML config loader + environment variable merge
│   ├── data.py          # Data reading, deduplication
│   └── loader.py        # Data loading helpers
├── crawler/             # Data fetching
│   ├── fetcher.py       # Main crawler (NewsNow API, 11 platforms)
│   └── rss/             # RSS feed fetching (feedparser)
├── ai/                  # AI features (via LiteLLM)
│   ├── client.py        # Unified AI client (100+ providers)
│   ├── analyzer.py      # Deep AI analysis (trends, sentiment, public opinion)
│   ├── filter.py        # AI smart filtering: extract tags → classify news in batches
│   ├── translator.py    # AI translation of push content
│   └── formatter.py     # Output formatting
├── storage/             # Storage layer
│   ├── base.py          # Abstract base + data models (NewsItem, RSSItem)
│   ├── local.py         # SQLite local storage
│   ├── remote.py        # S3-compatible remote storage (R2/OSS/COS)
│   └── manager.py       # Storage manager with batch mode
├── notification/        # Push notifications
│   ├── dispatcher.py    # Multi-channel dispatcher
│   ├── senders.py       # Individual channel senders (Feishu, DingTalk, WeCom, Telegram, Email, etc.)
│   ├── batch.py         # Message batching (platform limits)
│   ├── splitter.py      # Content splitting for large messages
│   └── formatters.py    # Platform-specific formatting
└── report/              # Report generation
    ├── generator.py     # HTML report generator
    ├── html.py          # HTML rendering
    └── rss_html.py      # RSS-specific HTML

mcp_server/              # MCP AI analysis server (FastMCP 2.0)
├── server.py            # 26 tools + 4 resources registered
├── services/            # Business logic services
│   ├── data_service.py  # News/RSS data queries
│   ├── parser_service.py# Content parsing
│   └── cache_service.py # Caching layer
└── tools/               # MCP tool implementations
    ├── data_query.py    # get_latest_news, get_news_by_date, get_trending_topics
    ├── search_tools.py  # search_news, find_related_news
    ├── analytics.py     # analyze_topic_trend, analyze_sentiment, etc.
    ├── config_mgmt.py   # get_current_config
    ├── system.py        # get_system_status, trigger_crawl, check_version
    ├── storage_sync.py  # sync_from_remote, list_available_dates
    ├── article_reader.py# read_article, read_articles_batch (Jina Reader)
    └── notification.py  # send_notification, get_notification_channels
```

### Data Flow (Main Pipeline)

```
NewsAnalyzer.run()
  │
  ├─ 1. _initialize_and_check_config()
  │
  ├─ 2. _crawl_data()              → DataFetcher.crawl_websites() → save_news_data()
  │   └─ _crawl_rss_data()         → RSSFetcher.fetch_all()       → save_rss_data()
  │
  ├─ 3. _execute_mode_strategy()
  │     │
  │     ├─ scheduler.resolve()     → decide: collect/analyze/push/report_mode
  │     │
  │     ├─ _run_analysis_pipeline()
  │     │   ├─ filter.method="ai"  → run_ai_filter() → convert to stats format
  │     │   ├─ filter.method="keyword" → count_word_frequency()
  │     │   ├─ AI analysis (optional)    → AIAnalyzer.analyze()
  │     │   ├─ AI translation (optional) → translate RSS/hotlist content
  │     │   └─ HTML report generation    → generate_html()
  │     │
  │     └─ _send_notification_if_needed()
  │         └─ NotificationDispatcher.dispatch_all()
  │
  └─ 4. cleanup()                  → Close DB, clean old data
```

### Key Design Patterns

- **AppContext**: Central config wrapper. All module access goes through `ctx`, not global `CONFIG`.
- **Three-stage execution**: Collect → Analyze → Push. Each independently toggleable by scheduler.
- **Two filter strategies**: keyword matching (frequency_words.txt) or AI classification (ai_interests.txt → LLM tags → batch classify).
- **Storage abstraction**: Local SQLite + optional S3 remote with batch upload mode.
- **MCP Server**: Separate container/service sharing `output/` volume. Reads same SQLite, provides 26 tools to AI clients.

### Configuration Files

| File | Purpose |
|------|---------|
| `config/config.yaml` | Main config (platforms, notifications, AI, storage, schedule preset) |
| `config/timeline.yaml` | Scheduler timeline (periods, day plans, week map, presets) |
| `config/frequency_words.txt` | Keyword groups for filter.method="keyword" |
| `config/ai_interests.txt` | Interest descriptions for filter.method="ai" |
| `config/ai_analysis_prompt.txt` | AI analysis system prompt |
| `config/ai_translation_prompt.txt` | AI translation system prompt |
| `.env` (or Docker env vars) | Secrets: webhook URLs, API keys, chat IDs |

### Scheduler Model

The scheduler reads `timeline.yaml` which has:
- **periods**: Time ranges with behavior toggles (collect/analyze/push/report_mode)
- **day_plans**: Named plans mapping period keys to time ranges
- **week_map**: Day-of-week → day_plan mapping
- **presets**: Pre-built templates (always_on, morning_evening, office_hours, night_owl)

`config.yaml`'s `schedule.preset` selects which template to use. The `timeline.yaml` file rarely needs editing — just change the preset name.

### Filter Strategy

`config.yaml` `filter.method` controls the matching strategy:
- **`keyword`**: Substring/regex matching against `frequency_words.txt` groups. Supports must-have (`+`), exclude (`!`), display limit (`@`), regex (`/pattern/`).
- **`ai`**: LLM extracts tags from `ai_interests.txt`, then batch-classifies all unprocessed news. Results scored 0-1, filtered by `min_score`. Tags persist across runs, only delta-updates on interest changes.

### Notification Channels

Supports multi-account (semicolon-separated) for most channels. Pair-required channels (Telegram bot_token/chat_id, ntfy topic/token) must have matching counts. Max accounts per channel: `max_accounts_per_channel` (default 3).

## Dependencies

See `requirements.txt`:
- `requests` — HTTP client
- `pytz` — Timezone handling
- `PyYAML` — Config parsing
- `fastmcp` — MCP server (for mcp_server/)
- `feedparser` — RSS parsing
- `boto3` — S3 remote storage
- `litellm` — Unified AI provider interface
- `json-repair` — LLM JSON response repair
- `tenacity` — Retry logic

## MCP Server Tools (26 total)

**Date**: `resolve_date_range`
**Data**: `get_latest_news`, `get_news_by_date`, `get_trending_topics`, `get_latest_rss`, `search_rss`, `get_rss_feeds_status`
**Search**: `search_news`, `find_related_news`
**Analytics**: `analyze_topic_trend`, `analyze_data_insights`, `analyze_sentiment`, `aggregate_news`, `compare_periods`, `generate_summary_report`
**Article**: `read_article`, `read_articles_batch`
**Config**: `get_current_config`, `get_system_status`, `check_version`, `trigger_crawl`
**Storage**: `sync_from_remote`, `get_storage_status`, `list_available_dates`
**Notification**: `get_channel_format_guide`, `get_notification_channels`, `send_notification`

## Common Development Tasks

### Adding a new platform crawler
1. Add platform config in `config/config.yaml` → `platforms.sources`
2. Implement crawler in `trendradar/crawler/fetcher.py` or create a new module
3. Register platform ID mapping

### Adding a notification channel
1. Add channel config in `config/config.yaml` → `notification.channels`
2. Implement sender in `trendradar/notification/senders.py`
3. Register in `trendradar/notification/dispatcher.py`

### Adding an MCP tool
1. Implement logic in `mcp_server/tools/` (or new file)
2. Register with `@mcp.tool` decorator in `mcp_server/server.py`
3. Tool must return JSON string

### Modifying AI filter prompts
Edit files in `config/ai_filter/` (extract_prompt.txt, prompt.txt, update_tags_prompt.txt).

### Changing scheduler behavior
Edit `config/timeline.yaml` → add new period to a day plan, or create new preset. Most users just change `schedule.preset` in `config.yaml`.
