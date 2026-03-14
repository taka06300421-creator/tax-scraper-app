# CLAUDE.md — AI Assistant Guide for tax-scraper-app

## Project Overview

This is a minimal Python web scraping application built with **Streamlit**. It scrapes Q&A examples (質疑応答事例) from the Japanese National Tax Agency (国税庁 / NTA) website and exports them as Markdown documents.

**Language:** Python 3.11+
**Target site:** https://www.nta.go.jp
**Primary purpose:** Single-use scraping tool, not a general-purpose web service.

---

## Repository Structure

```
tax-scraper-app/
├── CLAUDE.md                        # This file
├── requirements.txt/
│   └── streamlit.txt                # Python dependencies
└── tax_qa/
    ├── qa_app.py                    # Single-file Streamlit application (230 lines)
    └── 起動.bat                      # Windows launch script (⚠ references wrong filename)
```

**All application logic lives in one file:** `tax_qa/qa_app.py`.

---

## Dependencies

Defined in `requirements.txt/streamlit.txt`:

| Package | Purpose |
|---|---|
| `streamlit` | Web UI framework |
| `requests` | HTTP client with retry support |
| `beautifulsoup4` | HTML parsing / web scraping |
| `lxml` | HTML parser backend for BeautifulSoup |

Install with:
```bash
pip install -r requirements.txt/streamlit.txt
```

---

## Running the Application

```bash
# From repo root or tax_qa/ directory
streamlit run tax_qa/qa_app.py
```

> **Known bug:** `tax_qa/起動.bat` references `app.py` but the actual filename is `qa_app.py`. Do not rely on the batch file.

The app opens in the browser at `http://localhost:8501` by default.

---

## Architecture

### `QA_PRESETS` (lines 16–24)
A dict mapping Japanese tax category names to their NTA index page URLs.

| Key | Tax Category |
|---|---|
| 所得税 | Income Tax |
| 法人税 | Corporate Tax |
| 消費税 | Consumption Tax |
| 相続税 | Inheritance Tax |
| 印紙税 | Stamp Duty |
| 法定調書 | Statutory Reports |
| 源泉所得税 | Withholding Income Tax |

To add a new tax category, add an entry to `QA_PRESETS` following the existing pattern.

### `QACrawler` class (lines 29–189)

| Method | Description |
|---|---|
| `__init__(start_url)` | Sets up HTTP session with 3-retry backoff on 5xx errors |
| `fetch_soup(url)` | GET request with multi-encoding fallback (UTF-8 → CP932 → apparent) |
| `get_qa_links()` | Crawls the index page and collects links under `/law/shitsugi/` |
| `clean_qa_text(soup, url)` | Extracts title + body, converts headings to Markdown with emojis |
| `process_url(url)` | Fetches and cleans one Q&A page; skips index pages (目次/一覧) |
| `crawl_all(log_container)` | Orchestrates parallel scraping with ThreadPoolExecutor (max 5 workers) |

### Streamlit UI (lines 192–231)
- Sidebar: tax category selector + trigger button
- Main area: progress bar, status text, log container, download button
- Output: timestamped Markdown file — `質疑応答事例_{category}_{YYYYMMDD}.md`

---

## Key Conventions

- **Encoding fallbacks:** Always try UTF-8 first, then CP932 (Shift-JIS), then `apparent_encoding`. This is required for NTA pages.
- **Politeness:** Max 5 concurrent workers in `ThreadPoolExecutor` to avoid hammering the government server.
- **Link filtering:** Only follow URLs containing `/law/shitsugi/` and ending in `.htm`/`.html`. Exclude `.pdf`, `#`, `index.htm`, `sitemap`.
- **Index page detection:** Skip pages whose `<h1>` contains `目次` or `一覧`.
- **Markdown output format:**
  - `### ❓` for question headings (照会要旨 / 質問)
  - `### 💡` for answer headings (回答要旨 / 回答)
  - `#### ⚖️` for legal references (関係法令)
  - Footer link: `[元ページ](url)`

---

## No Tests / No CI

There are currently no test files, no pytest config, and no CI/CD pipelines. When adding tests, use `pytest` placed under a `tests/` directory at the repo root.

---

## Known Issues

1. `起動.bat` references `app.py` instead of `qa_app.py` — the batch file will fail as-is.
2. No `.env` / secrets management — all URLs are hardcoded.
3. No persistent storage — scraped data is only available as a one-time download.
4. `crawl_all()` directly calls `st.progress()` and `st.empty()` (Streamlit globals), making it untestable outside a Streamlit session.

---

## Making Changes

- **Add a new tax category:** Add a key/URL pair to `QA_PRESETS` in `qa_app.py`.
- **Change concurrency:** Adjust `max_workers=5` in `crawl_all()`.
- **Change retry behaviour:** Modify the `Retry(total=3, backoff_factor=1, ...)` call in `__init__`.
- **Change output format:** Edit `clean_qa_text()` in the `QACrawler` class.
- **Fix the batch file:** Change `app.py` → `qa_app.py` in `起動.bat`.
