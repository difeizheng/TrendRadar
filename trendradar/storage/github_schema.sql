-- TrendRadar GitHub Trending 数据库表结构
-- 用于存储 GitHub 热门仓库数据

-- ============================================
-- GitHub 热门仓库条目表
-- 以 URL + period 为唯一标识，支持去重存储
-- ============================================
CREATE TABLE IF NOT EXISTS github_repos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,                       -- 仓库名（如 "microsoft/vscode"）
    period TEXT NOT NULL,                     -- "daily" / "weekly" / "monthly"
    rank INTEGER,                             -- 排名
    description TEXT,                         -- 仓库描述
    url TEXT NOT NULL,                        -- GitHub URL
    stars INTEGER DEFAULT 0,                  -- 总 stars
    forks INTEGER DEFAULT 0,                  -- 总 forks
    language TEXT,                            -- 主要编程语言
    stars_today INTEGER DEFAULT 0,            -- 今日新增 stars
    first_crawl_time TEXT NOT NULL,           -- 首次抓取时间
    last_crawl_time TEXT NOT NULL,            -- 最后抓取时间
    crawl_count INTEGER DEFAULT 1,            -- 抓取次数
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ============================================
-- 抓取记录表
-- ============================================
CREATE TABLE IF NOT EXISTS github_crawl_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    crawl_time TEXT NOT NULL UNIQUE,          -- 抓取时间（HH:MM）
    total_items INTEGER DEFAULT 0,            -- 总条目数
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ============================================
-- 抓取来源状态表
-- ============================================
CREATE TABLE IF NOT EXISTS github_crawl_status (
    crawl_record_id INTEGER NOT NULL,
    period TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('success', 'failed')),
    error_message TEXT,
    PRIMARY KEY (crawl_record_id, period),
    FOREIGN KEY (crawl_record_id) REFERENCES github_crawl_records(id)
);

-- ============================================
-- 索引定义
-- ============================================
CREATE INDEX IF NOT EXISTS idx_github_period ON github_repos(period);
CREATE INDEX IF NOT EXISTS idx_github_stars ON github_repos(stars DESC);
CREATE INDEX IF NOT EXISTS idx_github_crawl_time ON github_repos(last_crawl_time);
CREATE INDEX IF NOT EXISTS idx_github_name ON github_repos(name);

-- URL + period 唯一索引（实现去重）
CREATE UNIQUE INDEX IF NOT EXISTS idx_github_url_period
    ON github_repos(url, period);

-- ============================================
-- 推送记录表（复用 rss_push_records 的模式）
-- ============================================
CREATE TABLE IF NOT EXISTS github_push_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL UNIQUE,                -- 日期（YYYY-MM-DD）
    pushed INTEGER DEFAULT 0,                 -- 是否已推送
    push_time TEXT,                           -- 推送时间
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
