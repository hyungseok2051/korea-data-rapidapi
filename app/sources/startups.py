"""Startup and SME grant announcements — K-Startup and 기업마당 (bizinfo).

Both are official data.go.kr datasets refreshed daily:

* 창업진흥원 K-Startup 지원사업 공고 — ``kisedKstartupService02`` (15125364)
* 중소벤처기업부 기업마당 지원사업 공고 — ``1421000/bizinfo/pblancBsnsService`` (15157820)

Only public announcement facts are mapped. Contact names, e-mail addresses,
phone numbers and application-method fields are dropped, and every free-text
field passes through :func:`http.strip_contacts`.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Any

from .. import config
from ..cache import data_cache
from ..http import ApiError, UpstreamTimeout, get_json, require_key, strip_contacts

ATTRIBUTION = (
    "K-Startup (창업진흥원, data.go.kr 15125364) and 기업마당 (중소벤처기업부, "
    "data.go.kr 15157820). 공공누리 제1유형 — 출처 표시."
)

PROVINCES = (
    "서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종",
    "경기", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주",
)
PROVINCE_ALIASES = {
    "서울특별시": "서울", "부산광역시": "부산", "대구광역시": "대구", "인천광역시": "인천",
    "광주광역시": "광주", "대전광역시": "대전", "울산광역시": "울산", "세종특별자치시": "세종",
    "경기도": "경기", "강원도": "강원", "강원특별자치도": "강원", "충청북도": "충북",
    "충청남도": "충남", "전라북도": "전북", "전북특별자치도": "전북", "전라남도": "전남",
    "경상북도": "경북", "경상남도": "경남", "제주특별자치도": "제주",
    "전남광주통합특별시": "광주",
}

_DATE_TRIPLE = re.compile(r"(\d{4})\s*[.\-/년]?\s*(\d{1,2})\s*[.\-/월]?\s*(\d{1,2})")
_BRACKET_REGION = re.compile(r"^\s*\[([^\]]{2,10})\]")


def today_kst() -> date:
    return datetime.now(timezone(timedelta(hours=9))).date()


def _iso(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    match = _DATE_TRIPLE.search(text)
    if not match:
        return None
    year, month, day = (int(part) for part in match.groups())
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def _date_range(value: Any) -> tuple[str | None, str | None]:
    text = str(value or "")
    dates: list[str] = []
    for year, month, day in _DATE_TRIPLE.findall(text):
        try:
            dates.append(date(int(year), int(month), int(day)).isoformat())
        except ValueError:
            continue
    if not dates:
        return None, None
    return dates[0], (dates[1] if len(dates) > 1 else None)


def normalize_region(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    if "전국" in text:
        return "전국"
    for alias, short in PROVINCE_ALIASES.items():
        if alias in text:
            return short
    for province in PROVINCES:
        if province in text:
            return province
    return None


def _region_from_title(title: str) -> str | None:
    match = _BRACKET_REGION.match(title)
    return normalize_region(match.group(1)) if match else None


def _region_from_hashtags(value: Any) -> str | None:
    text = str(value or "")
    if not text:
        return None
    found: list[str] = []
    for token in re.split(r"[,/|#]", text):
        region = normalize_region(token)
        if region and region not in found:
            found.append(region)
    if len(found) >= 5:  # a hashtag list covering most provinces = nationwide
        return "전국"
    return ", ".join(found) if found else None


def status_of(
    start: str | None, end: str | None, flag: Any = None, today: date | None = None
) -> str:
    today = today or today_kst()
    marker = str(flag or "").strip().upper()
    end_date = date.fromisoformat(end) if end else None
    start_date = date.fromisoformat(start) if start else None
    if marker == "N":
        return "closed"
    if end_date and end_date < today:
        return "closed"
    if start_date and start_date > today:
        return "upcoming"
    if marker == "Y" or start_date or end_date:
        return "open"
    return "unknown"


def days_left(end: str | None, today: date | None = None) -> int | None:
    if not end:
        return None
    today = today or today_kst()
    return (date.fromisoformat(end) - today).days


def _url(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.startswith("//"):
        return "https:" + text
    if text.startswith("http://"):
        return "https://" + text[len("http://") :]
    if text.startswith("https://"):
        return text
    if re.match(r"^[\w.\-]+\.[a-z]{2,}(/|$)", text):
        return "https://" + text
    return None


def normalize_kstartup(
    record: dict[str, Any], today: date | None = None
) -> dict[str, Any] | None:
    title = strip_contacts(record.get("biz_pbanc_nm") or record.get("pbanc_nm") or "")
    grant_id = str(record.get("pbanc_sn") or "").strip()
    if not title or not grant_id:
        return None
    start = _iso(record.get("pbanc_rcpt_bgng_dt"))
    end = _iso(record.get("pbanc_rcpt_end_dt"))
    return {
        "id": f"kstartup:{grant_id}",
        "source": "K-Startup",
        "title": title,
        "organization": strip_contacts(record.get("pbanc_ntrp_nm") or record.get("sprv_inst") or ""),
        "category": strip_contacts(record.get("supt_biz_clsfc") or ""),
        "target": strip_contacts(
            record.get("aply_trgt_ctnt") or record.get("aply_trgt") or record.get("biz_enyy") or ""
        ),
        "region": normalize_region(record.get("supt_regin")),
        "startDate": start,
        "endDate": end,
        "status": status_of(start, end, record.get("rcrt_prgs_yn"), today),
        "daysLeft": days_left(end, today),
        "url": _url(
            record.get("detl_pg_url") or record.get("biz_aply_url") or record.get("biz_gdnc_url")
        ),
    }


def normalize_bizinfo(
    record: dict[str, Any], today: date | None = None
) -> dict[str, Any] | None:
    title = strip_contacts(record.get("pblancNm") or "")
    grant_id = str(record.get("pblancId") or "").strip()
    if not title or not grant_id:
        return None
    start, end = _date_range(record.get("reqstBeginEndDe"))
    region = _region_from_hashtags(record.get("hashtags")) or _region_from_title(title)
    return {
        "id": f"bizinfo:{grant_id}",
        "source": "bizinfo",
        "title": title,
        "organization": strip_contacts(record.get("jrsdInsttNm") or record.get("excInsttNm") or ""),
        "category": strip_contacts(record.get("pldirSportRealmLclasCodeNm") or ""),
        "target": strip_contacts(record.get("trgetNm") or ""),
        "region": region,
        "startDate": start,
        "endDate": end,
        "status": status_of(start, end, None, today),
        "daysLeft": days_left(end, today),
        "url": _url(record.get("pblancUrl")),
    }


def _records(payload: Any, keys: tuple[str, ...]) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if not isinstance(payload, dict):
        return []
    for key in keys:
        value = payload.get(key)
        if isinstance(value, list):
            return [row for row in value if isinstance(row, dict)]
    response = payload.get("response")
    body = response.get("body") if isinstance(response, dict) else payload.get("body")
    if isinstance(body, dict):
        items = body.get("items")
        if isinstance(items, list):
            return [row for row in items if isinstance(row, dict)]
        if isinstance(items, dict):
            item = items.get("item")
            if isinstance(item, list):
                return [row for row in item if isinstance(row, dict)]
            if isinstance(item, dict):
                return [item]
    return []


async def _collect_kstartup(key: str, pages: int) -> list[dict[str, Any]]:
    last_error: ApiError | None = None
    for url in config.KSTARTUP_ENDPOINTS:
        rows: list[dict[str, Any]] = []
        try:
            for page in range(1, pages + 1):
                payload = await get_json(
                    url,
                    {
                        "serviceKey": key,
                        "page": page,
                        "perPage": 100,
                        "returnType": "json",
                    },
                )
                page_rows = _records(payload, ("data",))
                rows.extend(page_rows)
                total = payload.get("totalCount") if isinstance(payload, dict) else None
                if not page_rows:
                    break
                try:  # the feed may return more rows per page than requested
                    if total is not None and len(rows) >= int(total):
                        break
                except (TypeError, ValueError):
                    pass
            return rows
        except ApiError as exc:
            last_error = exc
    if last_error is not None:
        raise last_error
    return []


async def _collect_bizinfo(key: str, pages: int) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for page in range(1, pages + 1):
        payload = await get_json(
            config.BIZINFO_ENDPOINT,
            {"serviceKey": key, "dataType": "json", "pageNo": page, "pageUnit": 100},
        )
        page_rows = _records(payload, ("jsonArray", "items", "list"))
        rows.extend(page_rows)
        if not page_rows:
            break
    return rows


def _matches_keyword(item: dict[str, Any], keyword: str) -> bool:
    if not keyword:
        return True
    haystack = " ".join(
        str(item.get(field) or "")
        for field in ("title", "organization", "category", "target", "region")
    ).casefold()
    return keyword.casefold() in haystack


def _matches_region(item: dict[str, Any], region: str | None) -> bool:
    if not region:
        return True
    wanted = normalize_region(region) or region
    actual = item.get("region")
    if wanted == "전국":
        return True
    if not actual:
        return False
    return "전국" in actual or wanted in actual


async def all_items(pages: int | None = None) -> tuple[list[dict[str, Any]], bool, bool]:
    """Every normalized announcement, merged and cached (items, cached, stale)."""
    pages = config.GRANT_SCAN_PAGES if pages is None else pages
    cache_key = f"grants:all:{pages}"

    async def load() -> list[dict[str, Any]]:
        key = require_key()
        today = today_kst()
        rows: list[dict[str, Any]] = []
        errors: list[ApiError] = []
        for loader, normalizer in (
            (lambda: _collect_kstartup(key, pages), normalize_kstartup),
            (lambda: _collect_bizinfo(key, 1), normalize_bizinfo),
        ):
            try:
                for raw in await loader():
                    item = normalizer(raw, today)
                    if item:
                        rows.append(item)
            except ApiError as exc:
                errors.append(exc)
        if not rows and errors:
            # A portal that never answered is a gateway timeout, not a bad feed.
            for error in errors:
                if isinstance(error, UpstreamTimeout):
                    raise error
            raise ApiError("; ".join(str(error) for error in errors))
        rows.sort(
            key=lambda item: (item.get("startDate") or "", item.get("endDate") or ""),
            reverse=True,
        )
        return rows

    try:
        items, cached = await data_cache.get_or_set(
            cache_key, config.CACHE_TTL["grants"], load
        )
        return items, cached, False
    except ApiError:
        fallback = data_cache.get_stale(cache_key)
        if fallback is None:
            raise
        return fallback, True, True


async def search(
    keyword: str = "",
    region: str = "",
    limit: int = 10,
    include_closed: bool = False,
    source: str = "all",
    pages: int | None = None,
) -> tuple[dict[str, Any], bool]:
    """Newest announcements first, merged from both feeds."""
    items, cached, stale = await all_items(pages)
    wanted_source = str(source or "all").strip().lower().replace("-", "")
    filtered = [
        item
        for item in items
        if (
            wanted_source in {"all", ""}
            or item["source"].lower().replace("-", "") == wanted_source
        )
        and _matches_keyword(item, keyword.strip())
        and _matches_region(item, region.strip() or None)
        and (include_closed or item["status"] != "closed")
    ]
    limit = max(1, min(int(limit), 50))
    return {
        "items": filtered[:limit],
        "scanned": len(items),
        "matched": len(filtered),
        "keyword": keyword.strip(),
        "region": region.strip() or "전국",
        "includeClosed": include_closed,
        "attribution": ATTRIBUTION,
        "stale": stale,
    }, cached
