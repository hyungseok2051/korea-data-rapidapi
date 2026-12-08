# Korea Public Data API

A production-ready **FastAPI** service that wraps four official Korean public-data
feeds into one typed REST API, built to run on a $0 host and list on the
**RapidAPI Hub**.

| Endpoint | Returns | Upstream (official) | Key |
| --- | --- | --- | --- |
| `GET /v1/kpop/charts` | Apple Music Korea most-played songs/albums, K-Pop filter | Apple Marketing Tools RSS | none |
| `GET /v1/startup/grants` | K-Startup + 기업마당 grant announcements, deadlines, eligibility text | data.go.kr 15125364, 15157820 | `DATA_GO_KR_API_KEY` |
| `GET /v1/realestate/trades` | Apartment sale transactions + price summary, or commercial shop mix | data.go.kr 15126468, 15012005 | `DATA_GO_KR_API_KEY` |
| `GET /v1/tourism/search` | English attractions, festivals, food, lodging with coordinates | data.go.kr 15101753 | `DATA_GO_KR_API_KEY` |
| `GET /health` | `{"status": "ok"}` for host and RapidAPI health checks | — | none |

OpenAPI 3.0.2: `GET /openapi.json` (the same document as the committed
`openapi.json`, ready to import into RapidAPI Studio). Swagger UI: `/docs`.

## Quickstart

```bash
cd work/korea-data-rapidapi
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt

# the data.go.kr key is read from .env, ../.env or ../../.env
export DATA_GO_KR_API_KEY=...        # or put it in .env
uvicorn app.main:app --reload --port 8000

curl -s localhost:8000/health
curl -s "localhost:8000/v1/kpop/charts?limit=5&kpop_only=true" | jq
curl -s "localhost:8000/v1/startup/grants?region=서울&limit=3" | jq
curl -s "localhost:8000/v1/realestate/trades?district=강남구&limit=3" | jq
curl -s "localhost:8000/v1/tourism/search?region=서울&type=festival" | jq
```

## Design notes

- **Bounded upstream time.** Each attempt is capped at 6 s and a whole API request
  at 10 s (`UPSTREAM_BUDGET_SECONDS`), so a stalling portal returns a clean `504`
  instead of hanging. This is the failure mode that made the earlier MCP server
  time out at 150 s.
- **In-memory TTL cache with single-flight refresh** (5 min charts, 10 min grants,
  15 min real estate and tourism). `X-Cache: HIT|MISS|STALE` reports it. If a
  refresh fails, the last good answer is served for up to 6 hours marked
  `"stale": true` rather than returning an error.
- **Secrets never leak.** `serviceKey` goes only into the outbound URL; `httpx`
  loggers are pinned to WARNING, every error message passes through `scrub()`,
  and tests assert the key never appears in a response body or a log record.
- **RapidAPI gateway verification.** Set `RAPIDAPI_PROXY_SECRET` in production
  and requests without a matching `X-RapidAPI-Proxy-Secret` header get `403`, so
  the raw host URL cannot be used to bypass RapidAPI billing. `/health` and
  `/openapi.json` stay open so the host and Studio can reach them.
- **Attribution is part of the payload.** Every response carries `attribution`
  (source dataset and its 공공누리 제1유형 licence) and `fetchedAt` in KST.
- **No personal data.** Announcement contacts and tourism phone numbers are
  stripped; real-estate records are floor-level public filings.

## Tests

```bash
pytest -m "not live"   # 44 unit tests, no network
pytest -m live         # 6 live smoke tests against the real feeds
python scripts/export_openapi.py --check   # openapi.json is current
```

## Deploy

See **[DEPLOY_RAPIDAPI_KO.md](DEPLOY_RAPIDAPI_KO.md)** — Render (no card),
Fly.io ($5 monthly credit covers one always-on machine), Koyeb, then the
RapidAPI Studio upload and pricing ladder.

## Project layout

```
app/
  main.py       FastAPI app, routes, error envelope, cache headers
  config.py     env-at-call-time settings (key, budgets, TTLs, endpoints)
  http.py       bounded httpx calls, data.go.kr error envelopes, scrubbing
  cache.py      TTL cache with single-flight refresh and stale fallback
  security.py   X-RapidAPI-Proxy-Secret verification
  openapi.py    OpenAPI 3.0.2 conversion + listing description
  schemas.py    response models
  sources/      one adapter per feed (kpop, startups, realestate, tourism)
scripts/export_openapi.py
tests/          unit + live suites
```

## Data sources and licence

Apple Music Marketing Tools RSS (published by Apple for programmatic use) and the
data.go.kr OpenAPI portal: K-Startup 15125364, 기업마당 15157820, 국토교통부
실거래가 15126468, 소상공인 상권정보 15012005, 한국관광공사 영문 관광정보 15101753.
Public data is used under 공공누리 제1유형 (출처 표시); each response states its source.
