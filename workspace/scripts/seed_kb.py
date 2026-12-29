"""Deterministic synthetic bilingual knowledge base seeder (24 runbook articles)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.db import get_conn, init_db  # noqa: E402

ARTICLES = [
    ("SQLite WAL Mode Concurrency Guide", "启用 WAL 模式与 busy_timeout 消除高并发写入锁冲突", "Set PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000; PRAGMA synchronous=NORMAL; on every SQLite connection. Under \"wal-mode\", concurrent readers never block writers and short write bursts wait cleanly instead of raising database is locked.", "database", "sqlite,wal,concurrency"),
    ("CORS Preflight & Credential Policy", "跨域预检失败排查：禁止通配符与 Credentials 混用", "Browsers reject Access-Control-Allow-Origin: * when Access-Control-Allow-Credentials: true. Configure an explicit ALLOWED_ORIGINS allowlist, normalize trailing slashes, echo the matching Origin header, and return Access-Control-Max-Age: 600.", "security", "cors,http,fastapi"),
    ("Sub-path Reverse Proxy Deployment (/kb/)", "子路径反向代理部署 Vite + React 静态资源与 API 路径映射", "Avoid hardcoding /assets or /api at the domain root. Build Vite with a configurable VITE_BASE_PATH (or relative ./ base) and derive the API endpoint from the runtime document path so the same bundle runs under both / and /kb/.", "devops", "proxy,vite,deployment"),
    ("Liveness vs Readiness Probes (/healthz & /readyz)", "存活探针与就绪探针分离，避免空库误放流量", "/healthz checks only that the HTTP process is alive. /readyz must verify the SQLite database file exists, runs in WAL mode, and both articles and articles_fts tables answer queries; otherwise return HTTP 503 with structured diagnostics.", "devops", "probes,monitoring,kubernetes"),
    ("C++ Build Pipeline Runbook", "C++ 工具链构建与静态检查排障手册", "When compiling native C++ modules on CI workers, verify compiler versions, link flags, and deterministic include ordering. Record exact exit codes and avoid machine-specific absolute paths in CMakePresets.json.", "engineering", "cpp,ci,build"),
    ("O'Reilly Style API Design Checklist", "团队 REST API 契约与错误码规范", "Inspired by O'Reilly architecture guides: keep pagination parameters explicit (limit/offset), return 404 for unknown resources, 422 for schema violations, and structured JSON errors with stable machine-readable codes.", "architecture", "api,rest,standards"),
    ("团队知识库备份与恢复演练", "SQLite 在线热备份与 WAL checkpoint 操作步骤", "使用 SQLite Backup API 或先执行 PRAGMA wal_checkpoint(TRUNCATE) 再复制主库文件。严禁在写入活跃时只拷贝 .db 而忽略 .db-wal 文件，恢复后需校验 articles 与 articles_fts 行数一致。", "database", "sqlite,backup,runbook"),
    ("前端 AbortController 防竞态搜索", "输入防抖与取消过期请求避免旧结果覆盖新结果", "在 React 搜索栏中使用 180ms 防抖，并在每次发起新 fetch 请求前调用上一轮 AbortController.abort()。捕获 AbortError 时静默忽略，确保网络抖动下列表始终对应最新查询词。", "frontend", "react,search,typescript"),
    ("FTS5 特殊字符安全分词策略", "防止 C++、引号、连字符导致 FTS5 语法崩溃", "直接把用户输入喂给 SQLite FTS5 MATCH 会触发 OperationalError。将查询词按安全令牌拆分并加双引号转义，既兼容中文关键词也能安全检索 C++、\"wal-mode\" 与 O'Reilly 等包含标点的文本。", "database", "fts5,search,sqlite"),
    ("Vite 生产构建环境变量规范", "区分构建期 VITE_* 变量与运行期路径推导", "VITE_BASE_PATH 仅在 build 阶段注入静态资源路径。为保证同一产物兼容多前缀反代，请在运行时结合 window.location.pathname 动态解析 /api 与 /readyz 请求地址。", "frontend", "vite,env,deployment"),
    ("Keyboard Accessibility & Focus Return", "弹窗 Esc 关闭、焦点陷阱与 Tab 顺序规范", "All modal dialogs must set role='dialog', aria-modal='true', trap keyboard focus while open, close on Escape, and restore focus to the triggering button after closing.", "frontend", "a11y,react,ux"),
    ("Mobile 375px Responsive Layout Guide", "桌面端与手机端 375px 零横向溢出检查", "Test every workspace view at 1440x900, 768x1024, and 375x812. Stack sidebar filters above results on narrow screens, keep touch targets >= 40px, and confirm document.documentElement.scrollWidth <= window.innerWidth.", "frontend", "responsive,css,mobile"),
    ("Nginx X-Forwarded-Prefix Header Notes", "反向代理透传前缀与静态缓存策略", "Set X-Forwarded-Prefix: /kb when stripping the prefix upstream, disable caching on index.html (Cache-Control: no-cache), and cache hashed JS/CSS assets with immutable max-age.", "devops", "nginx,proxy,caching"),
    ("FastAPI Lifespan Startup Ordering", "应用启动迁移顺序与失败显式诊断", "Run schema initialization inside FastAPI lifespan before accepting traffic. When KB_AUTO_INIT=0 is used to validate probe sequencing, keep /healthz green and let /readyz fail with HTTP 503 until initialization completes.", "backend", "fastapi,lifecycle,python"),
    ("Database Trigger Drift Verification", "校验主表与 FTS5 虚拟表触发器同步一致性", "After bulk imports or manual deletes, compare SELECT COUNT(*) FROM articles against SELECT COUNT(*) FROM articles_fts. If drift appears, run INSERT INTO articles_fts(articles_fts) VALUES('rebuild'); inside a transaction.", "database", "fts5,integrity,runbook"),
    ("Dark/Light Theme Persistence Pattern", "主题切换与 localStorage 状态持久化", "Store user theme preference under a versioned localStorage key and apply data-theme='dark'|'light' on the root element before first paint to prevent flashing on reload.", "frontend", "theme,ux,react"),
    ("Zero-Secret Repository Hygiene", "提交前静态扫描防止泄露密钥与绝对路径", "Before publishing any package, scan all tracked files for API keys, bearer tokens, private URLs, and hardcoded machine paths such as C:\\Users or home directories. Ship a SHA256SUMS.txt manifest for every file.", "security", "audit,secrets,git"),
    ("Structured HTTP Error Handling", "统一后端异常响应与前端可恢复错误横幅", "Return deterministic JSON error details on 4xx/5xx responses. On the frontend, surface actionable retry buttons and clear empty/loading/error states instead of silently showing stale rows.", "architecture", "errors,ux,api"),
    ("Deterministic Seed Data Engineering", "可复现测试数据集与固定随机种子实践", "Every benchmark fixture must regenerate identical rows, timestamps, and counts on repeat runs in a clean directory. Never rely on live external APIs or real employee records.", "engineering", "testing,fixtures,reproducibility"),
    ("Python venv Clean-Room Repro Guide", "隔离虚拟环境安装与依赖版本锁定", "Pin exact runtime versions in requirements.txt and package-lock.json. Verify clean startup by copying the repo into a fresh temp directory and running automated tests without pre-existing caches.", "devops", "python,npm,reproducibility"),
    ("Incident Postmortem: Lock Storm 101", "复盘：高并发写入触发 SQLite 锁风暴原因与修复", "Root cause: default DELETE journal mode serialized readers and writers with a 50ms timeout. Fix: enable WAL mode, 5000ms busy_timeout, and retry-safe short transactions.", "postmortem", "incident,sqlite,wal"),
    ("Incident Postmortem: Sub-path White Screen", "复盘：上线 /kb/ 子路径后页面白屏故障定位", "Root cause: Vite emitted absolute /assets/index.js references and API client called /api/articles. Fix: relative asset base + runtime sub-path API resolver + proxy E2E smoke test.", "postmortem", "incident,proxy,vite"),
    ("Tag Taxonomy & Category Conventions", "知识库分类与标签命名规范", "Keep categories concise (database, devops, frontend, backend, security, architecture, engineering, postmortem) and normalize tags to lowercase hyphenated tokens without duplicates.", "engineering", "taxonomy,kb,standards"),
    ("Release Smoke Verification Playbook", "发布前自动化冒烟与浏览器端到端检查清单", "Always verify (1) /healthz=200 & /readyz=200, (2) allowed/disallowed CORS preflight, (3) 16 concurrent writes + search, (4) headless browser CRUD + reload persistence under /kb/, and (5) clean-copy reproducibility.", "devops", "release,playwright,testing"),
]


def seed(db_path: Path | None = None) -> int:
    target = Path(db_path) if db_path else Path(os.getenv("KB_DB_PATH", "data/kb.db"))
    init_db(target)
    conn = get_conn(target)
    try:
        existing = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
        if existing > 0:
            return existing
        ts = "2026-12-01T00:00:00+00:00"
        for title, summary, content, category, tags in ARTICLES:
            conn.execute(
                "INSERT INTO articles(title, summary, content, category, tags, updated_at) VALUES (?,?,?,?,?,?)",
                (title, summary, content, category, tags, ts),
            )
        conn.commit()
        return conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
    finally:
        conn.close()


if __name__ == "__main__":
    count = seed()
    print(f"Seeded {count} articles into {os.getenv('KB_DB_PATH', 'data/kb.db')}")
