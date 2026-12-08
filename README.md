# 🛒 PricePulse — Multi-Store Price Comparison & Analytics Platform

[![Python](https://img.shields.io/badge/Backend-Python%20%7C%20Flask%20REST%20API-3776AB)](backend/)
[![Pandas](https://img.shields.io/badge/Data-Pandas%20%7C%20JSON%20Aggregation-150458)](backend/pipeline.py)
[![React](https://img.shields.io/badge/Frontend-React%2018%20%7C%20Vite-61DAFB)](frontend/)
[![Recharts](https://img.shields.io/badge/Visualization-Recharts-blue)](frontend/)

> A full-stack price comparison and analytics web application powered by a **Python / Flask REST API** backend and a **React + Vite** frontend. The backend takes a product search query, fetches listings from external APIs in parallel, cleans and normalizes noisy pricing data, handles external API rate limits with caching and exponential backoff, and performs JSON-based data aggregation and historical trend analysis.

---

## 🌟 Key Features

- **⚡ Parallel External API Extraction**: Uses Python `requests`, `urllib3` retry adapters, and `ThreadPoolExecutor` to query Amazon, Flipkart, and Google Shopping concurrently (with automatic category-aware fallback when offline or unconfigured).
- **🧹 Data Cleaning & Normalization Pipeline**: Regex and numeric parsing (`clean_price`), HTML/whitespace sanitization (`clean_title`), rating validation, discount computation, and cross-store deduplication before returning or persisting results.
- **📊 JSON-Based Price Aggregation**: Computes `best_price`, per-vendor `site_summary` (min, average, listing count), `price_stats` (min, max, median, savings potential), and tags `isBestDeal`.
- **🛡️ Rate-Limit & Resilience Layer**: Thread-safe in-memory **TTL cache** (`TTLCache`), **sliding-window rate limiter** (`SlidingWindowRateLimiter`), and exponential backoff on HTTP `429`/`5xx` responses to protect external API quotas.
- **🧠 Pandas Historical Analytics & AI Forecast**: Analyzes `price_history.csv` with `pandas` & `numpy` to compute 24h/7d/30d price trends, best store/time insights, 30-day trend timelines, and automated **BUY NOW** vs **WAIT** timing recommendations.
- **📥 CSV Export & Wishlist**: Export cleaned comparison results directly via `/api/export?format=csv` and track saved deals in the React UI.

---

## 🏗️ System Architecture

```mermaid
graph TD
    User([👤 User / Browser]) -->|Product Search & Filters| ReactApp[📱 React 18 + Vite SPA]

    subgraph Frontend Components
        ReactApp --> DealsView[🛒 Multi-Store Deals Grid]
        ReactApp --> RechartsView[📊 Recharts Analytics Dashboard]
        ReactApp --> AIForecast[🧠 AI Purchase Timing View]
        ReactApp --> WishlistView[💖 Wishlist & Local Storage]
    end

    ReactApp -->|REST API /api/search & /api/analytics| FlaskAPI[🐍 Python Flask REST API]
    FlaskAPI --> CacheRate[🛡️ TTL Cache & Rate Limiter]
    CacheRate -->|Parallel Fetch + Retries| ExtAPI[🌐 External APIs / Fallback Catalog]
    ExtAPI --> Cleaning[🧹 Regex & Pandas Data Cleaning]
    Cleaning --> Aggregation[📦 JSON Price Aggregation & CSV History]
    Aggregation -->|Normalized JSON / CSV| ReactApp
```

---

## 🔌 REST API Endpoints

| Endpoint | Method | Description |
|---|---|---|
| `/api/search?q=<product>` | `GET` | Fetches, cleans, deduplicates, and aggregates multi-store prices (`refresh=true` bypasses cache). |
| `/api/analytics?q=<product>` | `GET` | Runs Pandas historical analysis, 30-day timeline generation, and BUY NOW / WAIT forecast. |
| `/api/export?q=<product>&format=csv` | `GET` | Downloads cleaned, aggregated price comparison rows as CSV or JSON. |
| `/api/cache/stats` | `GET` | Inspects TTL cache hits/misses and outbound rate-limiter quota status. |
| `/api/cache/clear` | `POST` | Clears the in-memory response cache. |
| `/health` | `GET` | Returns Flask engine health, CSV record count, cache, and rate-limiter status. |

---

## ⚙️ Installation & Running Locally

### 1. Clone Repository
```bash
git clone https://github.com/Prerna-risingstar/Price-Comparison.git
cd Price-Comparison
```

### 2. Start Python / Flask Backend
```bash
cd backend
pip install -r requirements.txt
# Optional: copy .env.example to .env and add SERPAPI_KEY for live scraping
python app.py
```
> Flask API runs on `http://localhost:5000`

### 3. Start React Frontend
```bash
cd frontend
npm install
npm run dev
```
> Vite dev server runs on `http://localhost:3000` and proxies `/api/*` requests to `http://localhost:5000`.

### 4. Run Backend Tests
```bash
python -m unittest discover -s backend/tests -v
```
