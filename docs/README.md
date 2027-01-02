# hibrain-prof-notifier docs

> `docs/`는 GitHub Pages로 공개되는 **하이브레인 임용 알리미 · 56세 박사 적합도 대시보드**입니다. `build_dashboard.py`가 만든 `data.json` 하나를 `assets/app.js`가 읽어 KPI 카드·차트 5개·필터·추천 공고 카드를 그립니다. 이 문서는 폴더 안 파일들과 데이터 갱신 경로를 한 장으로 정리한 안내판입니다.

> [!NOTE]
> 이 README는 대시보드 본체가 아닙니다. `data.json`은 자동 생성 파일이므로 직접 수정하지 마세요(루트 [README](../README.md) "데이터 원칙").

---

## 한눈에 보기

| 항목 | 값 | 근거 |
|---|---|---|
| 페이지 | **1개** — `index.html` ("56세 박사 적합도 대시보드") | `docs/index.html` |
| 스크립트 | `assets/app.js` + `vendor/chart.umd.min.js` (Chart.js 4.4.7, 저장소 내 포함) | `index.html`의 `<script>`, 루트 README |
| 데이터 파일 | `data.json` — `build_dashboard.py`가 `data/postings.json`에서 계산 | `build_dashboard.py` 머리 주석 |
| 갱신 경로 | 새 공고 수집 시 `main.py`, 매주 토요일 `weekly-summary.yml` → `weekly_summary.py`가 커밋·푸시 | 루트 README "데이터 원칙", `weekly_summary.py` |
| 게시 방식 | `main` / `/docs`, `.nojekyll`로 정적 파일 그대로 서빙 | 루트 README "56세 박사 적합도 대시보드" |
| 접근 제한 | 없음 (`config/access.json` 없음) | `docs/` 목록 |

### 데이터 스냅샷 (산출, 2027-01-02 기준)

`docs/data.json`을 그대로 세어 낸 구조 정보입니다. 점수·적합 판정은 옮기지 않았고, 데이터는 주 1회 이상 바뀝니다.

| 항목 | 값 | 근거 |
|---|---|---|
| 생성 시각 | 2026-12-27T11:49 KST (`schema_version` 1) | `generated_at` |
| 공고 레코드 | **212건** (`kpis.total_postings`와 일치) | `postings[]` |
| 트랙 분류됨 / 판별 불가 | 91건 / 121건 | `kpis.classified_postings`, `kpis.unclassified_postings` |
| 대학 수 | 20곳 | `kpis.universities`, `postings[].university` 고유값 |
| 감지 기간 | 2025-12-10 ~ 2026-12-27 | `first_seen` 최소 ~ `last_seen` 최대 |
| 차트 데이터 | 5종 — `tracks`(6) · `deadline_buckets`(8) · `top_universities`(12) · `score_histogram`(8) · `synergy_hits`(14) | `charts` |
| 아카이브 | `data/postings.json` 212건 | `source.archive` |

```mermaid
pie showData
    title 트랙 라벨별 공고 수 (산출, 2027-01-02 기준)
    "판별 불가" : 121
    "일반 전임" : 31
    "비전임·초빙" : 27
    "연구·강의" : 17
    "연구원(비교수)" : 8
    "산학·실무" : 8
```

> [!IMPORTANT]
> 제목을 수집하지 못한 과거 공고(2026-06 이전)는 **판별 불가**로 전체 집계에만 포함하고 적합 비율 계산에서는 제외합니다(루트 README "데이터 원칙").

<details><summary><code>data.json</code> 최상위 키와 공고 필드</summary>

| 키 | 내용 |
|---|---|
| `schema_version` · `generated_at` · `generated_date` | 형식 버전, 생성 시각 |
| `source` | `repo`, `repo_url`, `dashboard_url`, `archive`, `archive_updated_at`, `periods_note` |
| `rules` | `target_profile`, `tracks`, `synergy_terms`, `scoring` — 화면의 "적합 기준" 패널 |
| `kpis` | 19개 지표 (`total_postings`, `fit_postings`, `closing_soon_7d`, `universities` 등) |
| `charts` | `tracks`, `deadline_buckets`, `top_universities`, `score_histogram`, `synergy_hits` |
| `postings[]` | `id`, `university`, `title`, `url`, `track`, `track_label`, `level`, `level_key`, `score`, `fit`, `priority`, `badge`, `reason`, `tags`, `synergy`, `senior_hits`, `period`, `start`, `deadline`, `deadline_note`, `d_day`, `status`, `first_seen`, `last_seen` |

</details>

---

## 페이지 맵

| 구역 (`index.html`) | 머리 | 보여 주는 것 |
|---|---|---|
| 안내 | "수집 신호에서 실제 지원 요건까지" | 바로가기와 읽는 순서 |
| 핵심 지표 | "📊 한눈에 보는 수집 현황" | KPI 카드 — 전체 수집 공고 · 56세 박사 적합 · 마감 임박(D-7) · 산학·비전임 · 수집 대학 수 (누르면 필터가 켜짐) |
| 시각화 | — | 트랙별 도넛 · 마감 일정 분포 막대 · 상위 대학 가로 막대 · 적합도 점수 분포 · 전공 키워드 히트 |
| 공고 목록 | "🎯 추천 공고 · 전체 공고" | 검색 · 트랙 선택 · 정렬 · 빠른 필터, 추천 공고 카드(원문 링크 · D-Day · 점수 · 이유 태그) |
| 기준 공개 | "📐 적합 기준 (투명 규칙)" | 트랙·키워드·점수 공식·데이터 한계 |

---

## 데이터 흐름

```mermaid
flowchart LR
    subgraph GA["⏰ GitHub Actions (self-hosted)"]
        N["hibrain-notifier.yml<br/>매일 KST 08:00"]
        WS["weekly-summary.yml<br/>토요일 KST 09:00"]
    end
    HB["m.hibrain.net"]
    MAIN["main.py<br/>수집·선별·발송"]
    ISS["GitHub Issue<br/>알림 이력"]
    WEEK["weekly_summary.py"]
    POST[("data/postings.json<br/>공고 아카이브")]
    UHS[("data/university_hiring_status.json")]
    BD["build_dashboard.py"]
    DJ[("docs/data.json")]
    subgraph WEB["🌐 docs/ (GitHub Pages)"]
        APP["assets/app.js"]
        CH["vendor/chart.umd.min.js"]
        IDX["index.html<br/>KPI · 차트 · 카드"]
    end

    N --> MAIN
    HB --> MAIN
    MAIN -- "Issue 생성" --> ISS
    MAIN -- "새 공고 병합" --> POST
    WS --> WEEK
    ISS -- "이력 전체 동기화" --> WEEK
    WEEK --> UHS
    WEEK --> POST
    POST --> BD --> DJ
    WEEK -- "세 파일 커밋·푸시" --> DJ
    DJ -- "fetch" --> APP
    CH --> APP
    APP --> IDX
```

> [!TIP]
> 일일 알림 워크플로우는 권한이 `contents: read`입니다. 대시보드 데이터를 저장소에 커밋하는 것은 주간 실행에서 `weekly_summary.py`가 `data/university_hiring_status.json` · `data/postings.json` · `docs/data.json` 세 파일을 함께 커밋하는 단계입니다. 수동 갱신: `python build_dashboard.py --sync-issues`.

---

## 기능 카드

| | 기능 | 설명 | 근거 |
|---|---|---|---|
| 📊 | KPI 카드 | 5개 지표, 카드를 누르면 해당 필터 적용 | 루트 README "구성" 1 |
| 🍩 | 차트 5종 | 트랙·마감 일정·상위 대학·적합도 분포·전공 키워드 | 루트 README "구성" 2, `charts` |
| 🔎 | 인터랙티브 필터 | 검색 · 트랙 · 정렬(추천/적합도/마감 임박/최신 수집) · 빠른 필터 4종 | 루트 README "구성" 3 |
| 🗂️ | 추천 공고 카드 | 원문 링크, 최초/최근 감지일, 판정 사유 | 루트 README "구성" 4 |
| ⏰ | 실시간 D-Day | 마감일을 기준으로 페이지를 여는 시점(KST)에 다시 계산 | 루트 README "데이터 원칙" |
| 📐 | 투명 규칙 패널 | `rules`의 트랙·키워드·점수 공식을 화면에 그대로 공개 | 루트 README "구성" 5 |

---

## 갱신·실행 단계

```mermaid
sequenceDiagram
    autonumber
    participant WS as weekly-summary.yml
    participant W as weekly_summary.py
    participant GI as GitHub Issue
    participant P as postings.py
    participant B as build_dashboard.py
    participant R as main 브랜치
    WS->>W: python weekly_summary.py
    W->>GI: 월~금 알림 Issue 파싱 · 이력 전체 조회
    W->>P: sync_issues → data/postings.json
    W->>B: build_and_write → docs/data.json
    W->>R: 세 파일 git add · commit · push
```

1. 로컬 준비 — `pip install -r requirements.txt` (루트 README "설치 및 실행 방법").
2. 대시보드 데이터만 다시 만들기 — `python build_dashboard.py` (`data/postings.json` → `docs/data.json`), Issue 이력까지 먼저 동기화하려면 `--sync-issues`.
3. 미리보기 — `python -m http.server 8000 -d docs` 후 <http://localhost:8000> (루트 README "테스트 팁" 6).
4. 테스트(실제 발송·크롤링 없음) — `python test_faculty_filter.py`, `python test_dashboard.py`, `python test_postings.py`(아카이브 파서), 또는 `python -m pytest -q`.

---

## 폴더 트리

```
docs/
├── index.html               56세 박사 적합도 대시보드
├── assets/
│   ├── app.js               data.json → KPI · 차트 · 필터 · 카드
│   └── style.css
├── vendor/chart.umd.min.js  Chart.js 4.4.7 (저장소 내 포함)
├── data.json                build_dashboard.py 자동 생성 (직접 수정 금지)
├── .nojekyll
└── README.md                이 안내판
```

## 어디서부터 읽을까

1. **대시보드를 본다** → [페이지 맵](#페이지-맵) 순서대로 KPI → 차트 → 추천 공고.
2. **점수가 어떻게 매겨지나** → 화면의 "📐 적합 기준" 패널, `classifier.py`, 루트 README "56세 희망퇴직 박사 적합도 분류·대시보드".
3. **데이터가 언제 바뀌나** → [데이터 흐름](#데이터-흐름)과 `.github/workflows/weekly-summary.yml`.
4. **대시보드 화면을 고치고 싶다** → `docs/assets/app.js`, 데이터 형식은 `build_dashboard.py`.
