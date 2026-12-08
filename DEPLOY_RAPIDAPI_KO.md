# RapidAPI 한국 데이터 REST API — 배포·등록 가이드

`work/korea-data-rapidapi/`를 **0원으로 호스팅**하고 **RapidAPI Hub(rapidapi.com/studio)** 에
올리는 순서입니다. 코드·테스트·OpenAPI 스펙은 이미 완성되어 있고, 이 문서는 그대로 따라 하면
되는 실행 절차만 담았습니다.

- 서비스: `Korea Public Data API` v1.0.0 (FastAPI)
- 스펙: `openapi.json` (**OpenAPI 3.0.2**, 5개 경로, 17개 스키마) — Studio 가져오기용
- 엔드포인트: `/v1/kpop/charts`, `/v1/startup/grants`, `/v1/realestate/trades`, `/v1/tourism/search`, `/health`

---

## 0. 지금 상태 (2026-12-08 기준)

| 항목 | 상태 |
| --- | --- |
| 코드·테스트 | 완료 (단위 44개 + 실데이터 6개 통과) |
| `openapi.json` | 완성, OpenAPI 3.0 스키마 검증 통과 |
| Dockerfile·render.yaml·fly.toml | 완성 (Docker 빌드는 이 워크스페이스에 docker가 없어 미검증) |
| 외부 배포 | **하지 않음** (지시대로) — 계정 가입·배포는 아래 순서로 진행 |
| 비용 | 지금까지 0원. 아래 호스팅은 전부 무료 한도 안에서 동작 |

---

## 1. 로컬에서 먼저 확인

```bash
cd work/korea-data-rapidapi
pip install -r requirements-dev.txt
export DATA_GO_KR_API_KEY=<64자 인증키>     # 또는 .env / ../../.env 에 저장

uvicorn app.main:app --port 8000
curl -s localhost:8000/health                        # {"status":"ok"}
curl -s "localhost:8000/v1/kpop/charts?limit=3"      # 키 없이 동작
curl -s "localhost:8000/v1/startup/grants?limit=3"   # data.go.kr 키 필요
pytest -m "not live" && pytest -m live
```

Docker가 있는 PC라면 이미지도 바로 확인할 수 있습니다.

```bash
docker build -t korea-public-data-api .
docker run --rm -p 8000:8000 -e DATA_GO_KR_API_KEY=... korea-public-data-api
```

---

## 2. 무료 호스팅 3가지 (권장 순서)

### 2-A. Render — **카드 없이 0원** (첫 배포 추천)

| 항목 | 내용 (2026-12 확인) |
| --- | --- |
| 무료 한도 | 워크스페이스당 월 750 인스턴스 시간, 카드 등록 불필요 |
| 유휴 시 | 15분 무트래픽이면 슬립, 다음 요청에 약 1분 콜드 스타트 |
| 리전 | Singapore (한국에 가장 가까움) |
| 디스크 | 휘발성 — 이 API는 디스크를 쓰지 않으므로 문제 없음 |

1. `render.com` 가입(GitHub 계정) → **New > Web Service** → 이 저장소 연결
   (`hyungseok2051/korea-data-rapidapi` 로 푸시해 두면 자동 배포).
2. Runtime **Docker**, Plan **Free**, Region **Singapore**, Health Check Path `/health`.
   저장소에 `render.yaml`이 있으므로 **Blueprint**로 만들면 이 값이 자동 입력됩니다.
3. Environment에 두 개를 넣습니다.
   - `DATA_GO_KR_API_KEY` = data.go.kr 일반 인증키
   - `RAPIDAPI_PROXY_SECRET` = **3단계에서** Studio가 보여 주는 값 (지금은 비워 두고 나중에 추가)
4. 배포 후 `https://<서비스명>.onrender.com/health` 가 `{"status":"ok"}` 인지 확인합니다.

> **콜드 스타트 주의**: 무료 인스턴스는 15분 쉬면 첫 요청이 약 1분 걸립니다. RapidAPI는
> 등록한 Health Check URL을 **하루 한 번** 호출해 상태를 표시하고, 결제 고객의 첫 호출이
> 60초를 기다리면 이탈합니다. 무료 업타임 핑거(cron-job.org, UptimeRobot 무료 플랜)로
> `/health`를 **10분마다** 호출하면 계속 깨어 있습니다. 10분 간격이면 월 744시간으로
> 무료 한도 750시간 안에 들어옵니다(슬립 상태는 시간을 쓰지 않음).
> 트래픽이 늘면 Fly.io나 유료 $7 인스턴스로 옮기는 편이 낫습니다.
>
> 추가 주의: Render는 무료 서비스를 예고 없이 재시작할 수 있고, 서비스가 외부로 보내는
> 트래픽이 비정상적으로 많으면 일시 정지할 수 있습니다. 이 API의 외부 호출은 캐시 덕에
> 시간당 수십 건 수준이라 해당되지 않지만, 트래픽이 커지면 유료로 옮기는 편이 안전합니다.

### 2-B. Fly.io — **월 $5 크레딧으로 항상 켜 둠**

| 항목 | 내용 (2026-12 확인) |
| --- | --- |
| 무료 플랜 | 카드 없이 $1 크레딧(7일), **카드 등록 시 매월 $5 사용 크레딧** |
| 비용 | `shared-cpu-1x` 256MB 상시 가동 ≈ **$2.19 / 30일** → $5 안에 들어옴 |
| 장점 | 슬립·콜드 스타트 없음, 리전 `nrt`(도쿄)로 한국 지연 최소 |

```bash
fly auth signup                 # 카드 등록하면 월 $5 크레딧
fly launch --copy-config --no-deploy
fly secrets set DATA_GO_KR_API_KEY=... RAPIDAPI_PROXY_SECRET=...
fly deploy
```

`fly.toml`은 256MB 머신 1대, `auto_stop_machines = false`, `/health` 체크로 미리 맞춰 두었습니다.
$5를 넘기면 자동으로 종량제로 전환되니 사용량 알림을 켜 두세요.

### 2-C. Koyeb — 예비 선택지

조직당 무료 웹 서비스 1개(512MB / 0.1 vCPU, Frankfurt 또는 Washington D.C.)가 문서에
있지만, 2026년 2월 신규 사용자 무료 플랜 축소 발표가 있었으므로 **가입 화면에서 무료
인스턴스가 보이는지 확인**한 뒤 쓰세요. 1시간 무트래픽이면 0으로 스케일됩니다.
보이지 않으면 2-A 또는 2-B를 쓰면 됩니다.

> Hugging Face Spaces(Docker)는 2026년부터 유료 플랜이 필요하고, Vercel Hobby는 상업적
> 사용이 금지라 이번 용도에서는 제외했습니다.

### 환경변수 (호스트 공통)

| 이름 | 필수 | 설명 |
| --- | --- | --- |
| `DATA_GO_KR_API_KEY` | 예 | data.go.kr 일반 인증키(64자). 없으면 K-Pop 외 3개가 503 |
| `RAPIDAPI_PROXY_SECRET` | 배포 시 예 | Studio의 Gateway 프록시 시크릿. 설정하면 이 헤더 없는 요청은 403 |
| `UPSTREAM_BUDGET_SECONDS` | 아니오 | 요청당 업스트림 예산(기본 10초) |
| `UPSTREAM_HTTP_TIMEOUT_SECONDS` | 아니오 | 시도당 타임아웃(기본 6초) |
| `PORT` | 호스트가 주입 | Render/Fly가 자동 지정, 기본 8000 |

---

## 3. RapidAPI Studio 등록 (약 20분)

RapidAPI는 **등록 무료**이고, 개인 소유 API는 편집 심사 대기 없이 바로 공개로 전환됩니다.

### 3-1. API 프로젝트 만들기

1. `rapidapi.com/studio` 로그인 → 우측 상단 **Personal** → **Add API Project**.
2. 값 입력
   - Name: `Korea Public Data API`
   - Description: `Korea's official K-Pop charts, startup grants, real-estate trades and English tourism data in one REST API.`
   - Category: **Data**
   - Import data from: **OpenAPI** → `work/korea-data-rapidapi/openapi.json` 업로드
3. 생성되면 **Hub Listing > Definitions > Endpoints** 에 5개 경로가 자동으로 들어옵니다.

### 3-2. Base URL·Health Check

**Hub Listing > General**

| 필드 | 넣을 값 |
| --- | --- |
| Base URL | `https://<서비스명>.onrender.com` (또는 Fly 앱 URL) |
| Health check URL | `https://<서비스명>.onrender.com/health` |
| Website | (선택) GitHub 저장소 주소 |
| Logo | 500×500 PNG/JPG (없으면 임의 이미지가 붙음) |

> Base URL에는 `https://`만 넣고 경로는 넣지 않습니다. RapidAPI가 `/v1/...`를 그대로 붙입니다.

### 3-3. 게이트웨이 시크릿 (중요 — 우회 결제 차단)

**Hub Listing > Gateway > Firewall Settings** 에 표시되는 `X-RapidAPI-Proxy-Secret` 값을
복사해 호스트 환경변수 `RAPIDAPI_PROXY_SECRET` 에 넣고 재배포합니다.

- 설정 후에는 RapidAPI를 거치지 않은 직접 호출이 전부 **403**이 됩니다.
- `/health`와 `/openapi.json`은 예외로 열어 두었습니다(호스트 헬스체크·Studio 가져오기용).
- 검증: RapidAPI 콘솔의 코드 스니펫으로 호출 → 200, 브라우저로 원본 URL 직접 호출 → 403.

### 3-4. 요금제 4단계 (권장값)

**Hub Listing > Monetize** 에서 아래처럼 만듭니다. RapidAPI는 API당 공개 플랜을 최대 4개
(BASIC/PRO/ULTRA/MEGA) 둘 수 있습니다.

| 플랜 | 가격 | 월 요청 한도 | 분당 레이트 리밋 | 노리는 고객 |
| --- | --- | --- | --- | --- |
| **BASIC** | $0 | **100** | 5 req/min | 체험·개인 스크립트 |
| **PRO** | **$19/월** | 5,000 | 30 req/min | 1인 개발자·블로거·리서처 |
| **ULTRA** | **$49/월** | 25,000 | 60 req/min | 스타트업 백엔드·봇 |
| **MEGA** | **$99/월** | 100,000 | 120 req/min | 데이터 리셀러·에이전시 |

- **초과분(overage) 과금은 끄고 한도에서 막는(hard quota)** 쪽을 권합니다. 예상치 못한
  청구로 이탈하는 고객이 생기지 않습니다.
- 무료 100건은 “차트만 구경” 용도로 충분하고, 실제 자동화를 붙이는 순간 PRO로 넘어갑니다.

### 3-5. 수익 구조 (2026-12 확인)

| 항목 | 값 |
| --- | --- |
| 등록비 | 0원 |
| RapidAPI 수수료 | 결제액의 **25%** (2025-11-15부터, 이전 20%) |
| 정산 수단 | **PayPal만** (기존에 만든 PayPal 개인 계정 사용) |
| PayPal 수수료 | 약 2% (25%에 미포함) |
| 입금 시점 | 매출 발생 **다음 달 말** (1월 매출 → 3월 첫째 주) |

PRO 1명 기준: $19 − 25% = $14.25 → PayPal 약 2% 차감 ≈ **$13.9 (약 2만 원)**.
호스팅이 0원이므로 첫 결제부터 그대로 이익입니다. ULTRA 1명 ≈ $35.8, MEGA 1명 ≈ $72.4.

### 3-6. 공개 전 체크리스트

- [ ] BASIC/PRO/ULTRA/MEGA 플랜과 한도 저장
- [ ] Health Check URL이 초록인지 확인 (등록 후 하루 뒤 표시됨)
- [ ] `RAPIDAPI_PROXY_SECRET` 설정 후 콘솔 호출 200 / 원본 URL 직접 호출 403
- [ ] `openapi.json`의 예시 응답이 실제 응답과 같은지 1건 확인
- [ ] 이용약관·개인정보 링크(선택이지만 유료 플랜에서 신뢰도에 도움)
- [ ] **Visibility: Public** 으로 전환

---

## 4. 붙여 넣을 소개 문구 (영문)

**Short description (검색 타일에 노출)**

```
Official Korean public data as a REST API: Apple Music Korea K-Pop charts, K-Startup and bizinfo grants, apartment sale prices, and English tourism data. Cached, typed JSON.
```

**Long description (Markdown)**

```markdown
## Korea's official data, one key

Four feeds from official Korean sources, normalised into typed JSON with
attribution and fetch timestamps.

| Endpoint | What you get |
| --- | --- |
| `GET /v1/kpop/charts` | Apple Music Korea most-played songs and albums, with a `kpop_only` filter |
| `GET /v1/startup/grants` | K-Startup + 기업마당 grant announcements with open/closed status, `daysLeft` and eligibility text |
| `GET /v1/realestate/trades` | Apartment sale transactions by district and month, with median/average price summary; `dataset=commercial` returns the shop mix |
| `GET /v1/tourism/search` | English attractions, festivals, restaurants and lodging with coordinates |

**Why it is reliable**
- 5–15 minute in-memory cache, `X-Cache: HIT|MISS|STALE`
- 10-second upstream budget — a slow portal returns a clean `504`, never a hang
- `attribution` and `fetchedAt` (KST) in every response
- Data from data.go.kr (공공누리 제1유형) and Apple's Marketing Tools RSS
```

---

## 5. 운영·장애 대응

| 증상 | 원인 | 조치 |
| --- | --- | --- |
| `403 forbidden` | `RAPIDAPI_PROXY_SECRET` 불일치 | Studio Gateway 값 다시 복사, 호스트 재배포 |
| `503 upstream_not_configured` | `DATA_GO_KR_API_KEY` 없음 | 호스트 환경변수 추가 |
| `502 upstream_error` | 인증키가 해당 데이터셋에 미신청, 또는 포털 오류 | data.go.kr 마이페이지에서 활용신청 확인 |
| `504 upstream_timeout` | 포털/Apple 응답 지연 | 잠시 후 재시도. 캐시가 살아 있으면 `X-Cache: STALE`로 정상 데이터 제공 |
| 첫 호출만 60초 | Render 무료 슬립 | 10분 핑거 설정 또는 Fly.io로 이동 |
| `matched`가 매우 큼 | 종료일 없는 공고는 `status=unknown`으로 남김 | `keyword`·`region`·`include_closed`로 좁히면 됨 |

**data.go.kr 일일 한도**는 개발 계정 기준 10,000회입니다. 이 API는 5~15분 캐시를 쓰므로
RapidAPI에서 하루 수천 건이 들어와도 업스트림 호출은 수십~수백 회 수준입니다.

---

## 6. 다음 확장 (매출이 보이면)

1. **PRO 플랜 전용 엔드포인트**: 지역 비교(`/v1/realestate/compare`), 대량 내보내기
   (`/v1/bulk/...`). 지금은 4개만 열어 두고, 유료 전환 근거가 생기면 추가합니다.
2. **RapidAPI MCP**: 2026년부터 RapidAPI가 등록 API를 MCP로도 노출합니다. 같은 서버가
   MCP 클라이언트에도 붙는 구조라 추가 비용 없이 채널이 늘어납니다.
3. 결제가 발생하면 호스팅을 Fly 유료 머신($2~5/월)으로 올려 콜드 스타트를 없앱니다.
