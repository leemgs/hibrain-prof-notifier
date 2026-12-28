<p align="center">
  <img src="assets/repo-logo.svg" alt="hibrain-prof-notifier logo" width="100%">
</p>

# 📢 Hibrain 임용 공지 알리미

지정한 대학교 키워드가 **Hibrain(하이브레인)** 사이트에 신규로 등록되었는지 자동으로 감지하여
이메일로 알려주는 Python 기반 자동화 도구입니다.

GitHub Actions 또는 로컬 PC에서 실행할 수 있습니다.

---

## 👀 한눈에 보기

키워드(대학) 목록을 기준으로 **Hibrain 모바일 페이지를 크롤링 → 교수 임용 공고만 선별 → 이메일·GitHub Issue 발송 → 주간 현황 집계**까지 자동으로 처리하는 파이프라인입니다.

```mermaid
flowchart LR
    subgraph SRC["🌐 데이터 소스"]
        HB["Hibrain 모바일<br/>(m.hibrain.net)"]
    end

    subgraph CFG["⚙️ 입력 설정"]
        KW["keywords.txt<br/>(대학 키워드)"]
        CF["config.json<br/>(UA·URL·필터)"]
        EM["data/email.json<br/>(SMTP·수신인)"]
    end

    subgraph PIPE["hibrain-prof-notifier"]
        direction LR
        M["📡 main.py<br/><b>수집·선별·발송</b>"]
        CL["🎯 classifier.py<br/><b>적합도 분류·점수</b>"]
        W["📊 weekly_summary.py<br/><b>주간 집계</b>"]
        D["📈 build_dashboard.py<br/><b>대시보드 데이터 생성</b>"]
    end

    subgraph OUT["📤 출력"]
        MAIL["📧 HTML 이메일"]
        ISS["🐙 GitHub Issue"]
        JSON["🗂️ university_hiring_status.json"]
        ARV["🗃️ data/postings.json"]
        WEB["📊 docs/data.json → GitHub Pages 대시보드"]
    end

    SRC --> M
    CFG --> M
    M -->|적합도·우선 정렬| CL
    CL -->|배지·배너| MAIL
    M -->|결과 기록| ISS
    M -->|공고 아카이브| ARV
    ARV --> D
    ISS -->|주간 파싱| W
    ISS -->|이력 동기화| D
    W -->|현황 커밋| JSON
    D -->|커밋| WEB
```

| 컴포넌트 | 역할 | 한 줄 설명 |
| --- | --- | --- |
| `main.py` | 📡 **수집·선별·발송** | Hibrain 모바일 페이지를 크롤링해 교수 임용 공고만 선별하고 이메일·Issue로 발송 |
| `classifier.py` | 🎯 **적합도 분류·점수** | 56세 희망퇴직 박사(공학·AI/SW) 관점의 트랙 분류·적합도 점수·마감일 파싱 (투명한 키워드 규칙) |
| `postings.py` | 🗃️ **공고 아카이브** | 수집 공고를 `data/postings.json`에 중복 제거·병합하고 알림 Issue 이력에서 복원 |
| `build_dashboard.py` | 📈 **대시보드 데이터** | 아카이브 → `docs/data.json` (KPI·차트·추천 공고) 생성 |
| `docs/` | 📊 **정적 대시보드** | GitHub Pages에서 바로 보는 적합도 대시보드 (`index.html`, `data.json`) |
| `weekly_summary.py` | 📊 **주간 집계** | GitHub Issue에 쌓인 알림을 파싱해 대학별 주간 채용 현황 JSON을 갱신 |
| `config.json` / `keywords.txt` | ⚙️ **입력 설정** | 크롤링 대상·필터·대학 키워드 정의 |
| `.github/workflows/` | ⚡ **자동 실행** | 일일 알림·주간 요약 워크플로우 스케줄링 |

---

## 🔄 동작 흐름 (Operation Flow)

신규 공고를 감지해 알림을 보내고, 그 결과를 주간 현황으로 집계하기까지의 전체 흐름입니다.

```mermaid
sequenceDiagram
    autonumber
    participant HB as 🌐 Hibrain 모바일
    participant M as 📡 main.py
    participant MAIL as 📧 이메일(수신인)
    participant GI as 🐙 GitHub Issue
    participant W as 📊 weekly_summary.py
    participant JSON as 🗂️ 현황 JSON

    Note over M: 매일 KST 08:00 (cron)
    M->>HB: 목록 페이지 크롤링 (키워드별)
    HB-->>M: 공고 제목·링크·모집기간
    M->>M: 교수 임용 공고 선별<br/>(include AND NOT exclude)
    M->>M: 채용 고유번호 기준 중복 제거
    alt 신규 공고 있음
        M->>MAIL: HTML 카드 + 평문 폴백 발송
        M->>GI: 감지 결과 Issue 생성
    else 신규 공고 없음
        M-->>M: 발송 생략
    end

    Note over W: 매주 토요일 KST 09:00 (cron)
    GI->>W: 월~금 알림 Issue 수집·파싱
    W->>W: 대학별 최신 정보로 중복 필터링
    W->>JSON: 주간 현황 갱신 후 자동 커밋·푸시
```

> 핵심 원칙: _수집·선별·발송은 자동, 최종 알림 대상은 키워드·필터 설정으로 사람이 제어._

---

## ✨ 기능 요약

* 🔍 **키워드 기반 신규 임용 공지 자동 검색**
* 🎓 **교수 임용(채용) 공고만 선별 수집** — 기업·연구원·Post-Doc·시간강사 등 비전임 공고는 자동 제외
  (**산학협력중점교수·산학중점교수·겸임교수(산학) 등 산학 교수 채용도 포함**되며, 산학장학생·산학협력단 직원 등 교수가 아닌 공고는 제외됩니다. → `test_faculty_filter.py` 회귀 테스트로 보장)
* 🏷 **공고 제목·모집기간을 이메일에 함께 표시**
* 🎯 **56세 희망퇴직 박사 관점 적합도 분류·점수화** — 모든 공고 제목을 투명한 키워드 규칙으로 트랙 분류(산학·실무 / 비전임·초빙 / 연구·강의 / 일반 전임 / 연구원 / 판별 불가)하고 0~100점 적합도 점수와 매칭 사유 태그를 계산 (`classifier.py`)
* 🏆 **이메일 우선 정렬·하이라이트** — `산학협력`·`비전임`·`초빙교수`·`겸임`·`특임`·`객원`·`연구교수`·`강의전담`·`교육중점`·`실무`·`현장`·`센터장`·`단장` 등 56세 박사가 응시하기 좋은 공고를 **대학 카드·공고 행 모두에서 맨 위로 우선 정렬**하고, 상단 요약 배너에 **"이 중 56세 박사 적합 N건(산학·비전임)"** 한 줄을 표시. 해당 공고에는 강조 테두리 + 배지(`🎯 산학·비전임 추천` / `⭐ 56세 박사 적합` / `🔹 연구·강의 트랙`)와 매칭 사유 태그·적합도 점수를 붙임. 일반 전임(정년트랙)은 `일반 전임 · 경쟁 높음`으로 구분해 비교군으로 남김
* 📊 **56세 박사 적합도 대시보드 (GitHub Pages)** — KPI 카드 · 트랙별 분포 · 마감 일정 분포 · 상위 대학 · 적합도 분포 · 전공 키워드 히트 차트 + 인터랙티브 필터/검색/추천 공고 카드. 새 공고 수집 시 `main.py`가, 매주 토요일에는 주간 워크플로우가 `docs/data.json`을 자동 갱신 → <https://leemgs.github.io/hibrain-prof-notifier/>
* 📡 **m.hibrain.net 모바일 페이지 기반 안정적 크롤링**
* 🛡 **403 방지를 위한 브라우저 UA·헤더·세션 자동 설정**
* 📅 **모집 기간 자동 추출**
  예: `25.12.01~내일마감`
* 📧 **이메일 자동 발송(Gmail SMTP)** — 가독성 높은 **HTML 카드 디자인** + 평문(plain text) 폴백을 함께 전송
* 🐙 **GitHub Issue 자동 생성** — 감지 결과를 Issue로도 기록 (주간 요약의 데이터 소스)
* 🚨 **이메일 전송 실패 시 자동 Issue 등록** — `GMAIL_APP_PASSWORD`(Gmail SMTP 앱 비밀번호)로 이메일 발송이 실패하면 오류 유형·메시지·SMTP 설정·앱 비밀번호 설정 여부·실행 로그를 담은 진단 Issue를 자동으로 생성 (비밀번호 값 자체는 노출하지 않음)
* ⚡ **GitHub Actions 스케줄링 지원**
* 📊 **주간 채용 현황 자동 집계 및 커밋** (저장소 Activity 유지)

---

## 📂 프로젝트 구조

```bash
.
├── main.py             # 메인 실행 파일 (크롤링 → HTML 이메일 발송 → Issue 생성 → 대시보드 갱신)
├── classifier.py       # 56세 박사 관점 트랙 분류·적합도 점수·마감일 파싱 (공통 규칙)
├── postings.py         # 공고 아카이브(data/postings.json) 관리·Issue 이력 동기화
├── build_dashboard.py  # data/postings.json → docs/data.json 대시보드 데이터 생성
├── weekly_summary.py   # 주간 채용 공지 현황 요약 스크립트
├── test_faculty_filter.py # 교수 임용 필터 회귀 테스트
├── test_dashboard.py   # 분류기·대시보드·이메일 렌더·자동 갱신 회귀 테스트
├── config.json         # 설정 파일 (User-Agent, 대상 URL, max_links)
├── keywords.txt        # 검색할 대학교 키워드 목록
├── requirements.txt    # 필요한 Python 패키지 (requests, beautifulsoup4)
├── data/
│   ├── email.json      # 이메일 전송 상세 설정 (SMTP 서버, 발신/수신인 등)
│   ├── postings.json   # [자동 생성] 수집 공고 아카이브 (중복 제거·누적)
│   └── university_hiring_status.json # [자동 생성] 주간 교수 채용 현황 요약 데이터
├── docs/               # GitHub Pages 대시보드 (정적)
│   ├── index.html      # 대시보드 화면 (한국어 UI, 반응형)
│   ├── assets/         # style.css · app.js
│   ├── vendor/         # chart.umd.min.js (Chart.js 4.4.7, 저장소에 포함)
│   └── data.json       # [자동 생성] 대시보드 데이터 (KPI·차트·추천 공고)
├── assets/
│   └── repo-logo.svg   # README 상단 로고
├── .github/
│   └── workflows/
│       ├── hibrain-notifier.yml   # 일일 임용 공지 알림 + 대시보드 데이터 커밋
│       └── weekly-summary.yml     # 주간 현황 집계 + 대시보드 동기화 커밋
└── README.md           # 프로젝트 설명
```

---

## 🔧 설치 및 실행 방법

### 1) 저장소 클론

```bash
git clone https://github.com/leemgs/hibrain-prof-notifier.git
cd hibrain-prof-notifier
```

### 2) Python 패키지 설치

```bash
pip install -r requirements.txt
```

### 3) 이메일 설정 및 환경 변수 설정

이메일 발송 계정 및 수신인 등의 설정은 `./data/email.json` 파일에서 관리합니다. 보안을 필요로 하는 SMTP 비밀번호(`GMAIL_APP_PASSWORD`)만 환경변수 또는 GitHub Secrets로 주입합니다.

#### 1. `./data/email.json` 파일 설정
기본 템플릿 파일이 제공되며, 상황에 맞게 편집하여 사용합니다. 수신인(`receivers`)은 배열 형식으로 여러 명을 지정할 수 있습니다.

```json
{
  "_comment": "receiver의 이메일 주소는 회사 이메일의 경우에 회사 방화벽에서 이메일의 수신자체를 막거나, 스팸함으로 분류되는 경우가 많습니다.",
  "smtp_host": "smtp.gmail.com",
  "smtp_port": 465,
  "smtp_user": "leemgs@gmail.com",
  "sender": "leemgs@gmail.com",
  "receivers": [
    "leemgs@gmail.com"
  ]
}
```

#### 2. 환경 변수 설정
이메일 비밀번호(앱 비밀번호)만 환경 변수로 지정합니다. (하위 호환성을 위해 기존 `SMTP_PASS`도 계속 지원합니다.)

```bash
export GMAIL_APP_PASSWORD="your_google_app_password"
```

> ❗ Gmail을 사용하는 경우, 2단계 인증 활성화 후 생성한 **앱 비밀번호**를 입력해야 합니다.

코드가 읽는 환경 변수 전체 목록 (값은 저장소에 넣지 말고 환경변수/GitHub Secrets로만 주입):

| 환경 변수 | 사용 위치 | 설명 |
| --- | --- | --- |
| `GMAIL_APP_PASSWORD` | `main.py` | Gmail SMTP 앱 비밀번호 (필수) |
| `SMTP_PASS` | `main.py` | `GMAIL_APP_PASSWORD`의 하위 호환 이름 |
| `GMAIL_USER` | `main.py` | 설정 시 `email.json`의 `smtp_user`/`sender`를 덮어씀 |
| `TARGET_EMAIL` | `main.py` | 설정 시 `email.json`의 `receivers`를 이 주소 하나로 덮어씀 |
| `GITHUB_TOKEN` / `GITHUB_REPOSITORY` | `main.py`, `weekly_summary.py`, `postings.py` | Issue 생성·조회 (Actions에서 자동 제공) |
| `GITHUB_ACTIONS` | `weekly_summary.py` | `true`일 때만 주간 현황·대시보드 데이터를 자동 커밋·푸시 |

### 4) 실행

```bash
python main.py
```

---

## 📝 설정 파일(config.json)

```json
{
  "browser_user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.6647.44 Safari/537.36",
  "web_addresses": [
    "https://m.hibrain.net/recruitment/categories/ARAGP/categories/ARA01/recruits",
    "https://m.hibrain.net/recruitment/recruits?listType=RECOMM"
  ],
  "max_links": 2,
  "faculty_include_terms": ["교수", "교원", "초빙", "임용"],
  "faculty_exclude_terms": ["Post-Doc", "Postdoc", "Post Doc", "포닥", "박사후", "시간강사"],
  "industry_academic_terms": ["산학"]
}
```

| 옵션 | 설명 |
| --- | --- |
| `browser_user_agent` | 403 완화를 위한 브라우저 User-Agent |
| `web_addresses` | 크롤링 대상 Hibrain 모바일 목록 페이지 |
| `max_links` | 키워드(대학)당 수집할 최대 공고 링크 수 |
| `faculty_include_terms` | 공고 제목에 **하나 이상** 포함되어야 하는 교수 임용 신호어 |
| `faculty_exclude_terms` | 제목에 포함되면 **제외**할 단어 (비전임/연구직 등) |
| `industry_academic_terms` | 이메일에서 **배경색으로 강조**할 산학협력 교수 신호어 (기본값 `["산학"]`, 생략 가능) |

> 🎓 **교수 임용 필터**: `recruits?listType=RECOMM` 페이지에는 대학 교수 공고뿐 아니라 기업·연구원 채용, Post-Doc, 시간강사 공고가 함께 노출됩니다. 위 두 옵션으로 **교수 임용(채용) 공고만** 걸러냅니다. (`faculty_include_terms` 중 하나 이상 포함 **AND** `faculty_exclude_terms`는 미포함)

---

## 🔍 키워드 파일(keywords.txt)

각 줄마다 한 개의 대학교 이름을 적습니다.

```
경희대학교
아주대학교
명지대학교
경기대학교
수원대학교
용인대학교
강남대학교
한신대학교
협성대학교
성결대학교
```

---

## 🛠 주요 기술 요소

### ● 1. 403 방지 로직 강화

* 모바일 도메인 자동 전환(`www → m.hibrain.net`)
* 실 브라우저와 동일한 수준의 HTTP 헤더 적용
* `Sec-Fetch-*`, `Origin`, `Referer` 자동 설정
* `requests.Session()` 재사용으로 서버 안정성 강화
* GitHub Actions의 실행 IP는 매 실행마다 달라질 수 있어 서버측에서 특정 대역 차단 시 어떤 코드도 403을 100% 방지할 수 없습니다. 만약 진짜 안정적인 실행 원하시면:
```bash
추천 해결책 순위
  * self-hosted runner 사용 (집 PC, NAS 등): → IP 고정 → 403 발생률 최저 수준
    (상시 운영 방법은 아래 「Self-hosted Runner를 systemd 서비스로 등록하기」 참조)
  * 실행 시간 변경: 예: 매일 일찍 새벽 → 트래픽 낮은 시간
  * 요청 횟수 줄임 (현재는 적절함)
```
### ● 2. 모집기간 추출 로직 개선

Hibrain 모바일 페이지 구조에 맞춘 자동 파싱:

```html
<div class="date-text">25.12.01~내일마감</div>
```

이 문자열을 그대로 추출하여 이메일 본문에 표시합니다.

### ● 3. 중복 공고 제거 및 링크 개수 제한

* 키워드당 최대 N개의 링크만 추출 (`max_links` 옵션)
* 두 목록 페이지(`ING`/`RECOMM`)에 동일 공고가 서로 다른 쿼리스트링으로 중복 노출되는 경우, 채용 고유번호(`/recruits/{id}`) 기준으로 **동일 공고를 하나로 합쳐** 이메일에 한 번만 표시합니다.

### ● 4. 교수 임용(채용) 공고 선별 필터

키워드(대학명)가 제목에 포함되더라도, 공고 제목이 **교수 임용 공고**일 때만 수집합니다.

* `faculty_include_terms`(예: `교수`, `교원`, `초빙`, `임용`) 중 하나 이상 포함
* **AND** `faculty_exclude_terms`(예: `Post-Doc`, `박사후`, `시간강사`)는 미포함

이를 통해 추천 피드(`listType=RECOMM`)에 섞여 들어오는 기업 채용·연구원 채용·Post-Doc·시간강사 공고를 자동으로 걸러냅니다. 또한 수집한 **공고 제목**을 이메일 본문(HTML/평문)에 함께 표시하여 가독성을 높였습니다.

### ● 5. 산학협력(산학) 교수 공고 배경색 강조

수집된 교수 공고 중 제목에 `산학`이 포함된 **산학협력중점교수·산학중점교수·산학협력교수·겸임교수(산학)** 등 산학 교수 자리는 이메일에서 한눈에 구분되도록 강조합니다.

* **HTML 이메일**: 앰버 톤 배경(`#fffbeb`) 카드 + 왼쪽 강조선 + `🎯 산학·비전임 추천` 배지 + 제목 형광펜(`#fef3c7`) 효과로 표시 (기존 `🤝 산학` 강조 스타일을 56세 박사 적합도 배지 체계로 확장)
* **평문 폴백**: 해당 링크 앞에 `🎯[산학·비전임 추천]` 태그를 붙여 표시
* 산학 판별의 기존 함수 `is_industry_academic_posting()`과 `config.json`의 `industry_academic_terms` 설정은 그대로 유지됩니다. (→ `test_faculty_filter.py` 회귀 테스트로 보장)
* 이메일 표시용 분류는 `classifier.py`가 담당하며, `산학협력단`(조직명)·`다산학부`(아주대 다산학부대학)처럼 `산학`이 우연히 들어간 표현은 오탐으로 보지 않습니다.

> 산학 교수 공고의 **수집 자체**는 교수 임용 필터(위 4번)가 담당하며, 이 강조는 이미 수집된 공고의 **표시 방식**만 바꿉니다.

### ● 6. 56세 희망퇴직 박사 적합도 분류·대시보드

타겟: **56세 희망퇴직 박사(공학·AI/SW/시스템 연구 경력)**가 실제 학교 현장에서 응시·합격·조인하기 좋은 공고.

**트랙 분류** (`classifier.classify_track`, 위에서부터 먼저 일치하는 트랙)

| 트랙 | 판정 키워드(제목) | 의미 |
| --- | --- | --- |
| 🎯 산학·실무 | `산학협력중점교수` `산학중점교수` `산학협력교수` `산학협력` `산학중점` `산학` | 최우선 적합 (단, `산학협력단`·`다산학부`는 제외) |
| ⭐ 비전임·초빙 | `비전임` `겸임` `초빙교수` `초빙교원` `특임` `객원` `계약교수` `계약교원` `특별계약교원` `특별임용교원` `강의전담` `전담교수` `교육중점` `실무` `현장` `센터장` `단장` | 적합 |
| 🔹 연구·강의 | `연구교수` `학술연구교수` `BK연구교수` `연구교원` `강의교수`, `강사` | 연구교수·강의교수는 50점 이상이면 적합, `강사` 단독은 -12점 |
| ⚪ 일반 전임 | `전임교원` `신임교원` `정년트랙` `교수+초빙/채용/모집` | 숨기지 않는 비교군 "일반 전임(경쟁 높음)" |
| 🔬 연구원(비교수) | `전문연구원` `선임연구원` `연구원` | 수집 필터의 `교수` 부분일치(예: 교수학습개발센터 연구원)로 유입된 비교수 직군 |
| ❔ 판별 불가 | (제목 미수집 과거 공고) | 전체 집계에는 포함, 적합 비율 계산에서는 제외 |

* `초빙`은 일반 전임 공고 제목에도 흔히 쓰이므로(`전임교원 초빙`) `초빙교수/초빙교원` 형태일 때만 비전임 신호로 인정합니다.
* **전공/경력 시너지 키워드**: `AI` `인공지능` `SW` `소프트웨어` `컴퓨터` `데이터` `반도체` `전자` `정보통신` `로봇` `보안` `빅데이터` `임베디드` `클라우드`
* **적합도 점수(0~100)** = 트랙별 기본점수(산학 70 · 비전임 62 · 연구/강의 50 · 일반 전임 32 · 연구원 25) + 우선 신호 1개당 +4(최대 +12) + 전공 시너지 1개당 +8(최대 +24) − 강사 단독 -12
* **적합** = 산학·실무 트랙 또는 비전임·초빙 트랙, 또는 연구·강의 트랙 중 50점 이상 / **산학·비전임(최우선)** = 산학·실무 + 비전임·초빙
* **마감일 파싱**: `26.12.21~26.12.29` 같은 모집기간을 마감일로 변환하고, `~오늘마감`/`~내일마감`은 마지막 감지일(KST) 기준으로 환산합니다. `채용시까지`·`상시`는 상시 모집으로, `공고문참조`·`관련URL참조`는 마감일 미상으로 둡니다.
* 모든 규칙과 판정 사유(`reason`)는 대시보드의 **"적합 기준"** 패널과 `docs/data.json`의 `rules`에 그대로 공개됩니다. 공고 **본문 자격요건은 수집하지 않으므로** 제목 기반 점수는 1차 필터로만 쓰고 지원 전 하이브레인 원문을 확인해야 합니다.

---

## 📧 이메일 예시

이메일은 **HTML 카드 디자인**으로 발송되며, HTML을 지원하지 않는 클라이언트를 위해 아래와 같은 **평문(plain text) 폴백**이 함께 전송됩니다(`multipart/alternative`).

* 상단 헤더: 감지된 대학 수 / 교수 임용 공고 건수 요약 + **요약 배너** `🎯 이 중 56세 박사 적합 N건(산학·비전임)` + 대시보드 링크
* 대학별 카드: **적합 공고를 보유한 대학·공고가 맨 위로 우선 정렬** · 학교명 · `🎯 56세 박사 적합 N건` 배지 · 공고 건수 배지 · 공고 제목(클릭 링크) · 공고별 모집기간
* 적합 공고 행: 강조 테두리·배경 + 배지(`🎯 산학·비전임 추천` / `⭐ 56세 박사 적합` / `🔹 연구·강의 트랙`) + 매칭 사유 태그(`산학협력중점교수`, `컴퓨터` 등) + `적합도 NN점`
* 일반 전임 행: `일반 전임 · 경쟁 높음` 회색 배지로 비교군 표시
* 푸터: **📊 56세 박사 적합도 대시보드 바로가기 버튼** · GitHub Actions 실행 IP · 저장소 주소

평문 폴백 예시(공고 제목이 `[ ]` 안에 함께 표기되며, 적합 공고에 배지 태그가 붙습니다):

```
[Hibrain 임용 알리미] 지정 키워드 신규 감지 결과

- 깃허브 액션 IP주소: 59.12.126.245
- 🎯 이 중 56세 박사 적합 2건(산학·비전임) — 적합 공고를 맨 위로 우선 정렬

■ 키워드: 명지대학교 (모집기간: 26.12.21~26.12.29)
  - 관련 링크 1: ⭐[56세 박사 적합] [명지대학교 2027학년도 1학기 비전임교원 초빙] https://m.hibrain.net/recruitment/recruits/3609902?...

■ 키워드: 수원대학교 (모집기간: 26.12.23~26.12.31)
  - 관련 링크 1: [수원대학교 2027-1차 전임교원 초빙] https://m.hibrain.net/recruitment/recruits/3609299?...

-----
📊 56세 박사 적합도 대시보드: https://leemgs.github.io/hibrain-prof-notifier/
GitHub Repo Address:
https://github.com/leemgs/hibrain-prof-notifier/
```

> 참고: GitHub Issue 본문에도 위 평문 형식이 그대로 기록되며, 이 형식을 주간 요약 스크립트(`weekly_summary.py`)가 파싱합니다.

---

## 🕒 GitHub Actions 자동 실행 설정

저장소에는 두 개의 워크플로우가 구성되어 있습니다.

### 1) 일일 알림 — `.github/workflows/hibrain-notifier.yml`

매일 KST 08:00(UTC 23:00)에 실행되어 신규 공지를 감지하고 이메일·Issue를 발송합니다. `main.py`는 발송 직전에 `data/postings.json`(공고 아카이브)과 `docs/data.json`(대시보드 데이터)도 갱신해 두지만, 이 워크플로우는 현재 `permissions: contents: read` 이므로 저장소에는 커밋하지 않습니다(커밋은 아래 주간 워크플로우가 담당).

> 💡 일일 실행에서도 바로 커밋하고 싶다면(선택): `permissions`를 `contents: write`로 바꾸고 `python main.py` 뒤에 `data/postings.json`·`docs/data.json`을 `git add` → `git commit` → `git pull --rebase` → `git push` 하는 단계를 추가하면 됩니다. (`workflows` 권한이 있는 계정으로 적용)

```yaml
name: Hibrain 교수 임용 소식 알리미

on:
  schedule:
    # KST 08:00 실행 (UTC 23:00)
    - cron: "0 23 * * *"
  workflow_dispatch:  # 수동 실행용

permissions:
  contents: read
  issues: write       # Issue 생성 권한

jobs:
  check-hibrain:
    runs-on: self-hosted
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"
      - run: pip install -r requirements.txt
      - run: python main.py          # 수집·발송 + data/postings.json·docs/data.json 갱신
        env:
          GMAIL_USER: ${{ secrets.GMAIL_USER }}
          GMAIL_APP_PASSWORD: ${{ secrets.GMAIL_APP_PASSWORD }}
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}
```

> ⚠️ 필요한 시크릿: `GMAIL_APP_PASSWORD`(Gmail 앱 비밀번호). `GMAIL_USER`는 선택(미설정 시 `email.json`의 `smtp_user` 사용). `GITHUB_TOKEN`은 Actions가 자동 제공합니다.

### 2) 주간 요약 — `.github/workflows/weekly-summary.yml`

매주 토요일 KST 09:00(UTC 00:00)에 실행되어 직전 월~금 알림을 집계하고 `data/university_hiring_status.json`을 자동 커밋·푸시합니다. 이때 `weekly_summary.py`가 **알림 Issue 이력 전체를 `data/postings.json`으로 동기화하고 `docs/data.json`을 다시 만든 뒤 세 파일을 함께 커밋·푸시**합니다(GitHub Actions 환경에서만 자동 커밋, 로컬 수동 실행은 파일만 갱신). (자세한 내용은 아래 **「주간 채용 공지 현황 요약 및 자동 커밋」** 섹션 참조)

---

## 🖥 Self-hosted Runner를 systemd 서비스로 등록하기

두 워크플로우 모두 `runs-on: self-hosted` 로 동작하므로, 집 PC·NAS·서버 등에 **GitHub Actions self-hosted runner**가 상시 떠 있어야 스케줄(cron)이 정상적으로 실행됩니다. 터미널을 닫아도 runner가 계속 살아있고, 재부팅·비정상 종료 시 자동으로 다시 뜨도록 **systemd 서비스**로 등록하는 방법을 정리합니다.

> 💡 self-hosted runner는 **IP가 고정**되어 Hibrain 서버의 403 발생률을 가장 낮게 유지할 수 있습니다. (위 **「주요 기술 요소 → 403 방지 로직」** 참조)

### 1) Runner 설치

저장소의 **Settings → Actions → Runners → New self-hosted runner** 안내에 따라 runner를 내려받아 설정합니다. 아래 예시는 `invain` 사용자의 `/var/www/invain/github-actions/hibrain-prof-notifier` 경로에 설치했다고 가정합니다.

```bash
# 예시 경로 — 실제 설치 경로에 맞게 조정하세요
cd /var/www/invain/github-actions/hibrain-prof-notifier
./config.sh --url https://github.com/leemgs/hibrain-prof-notifier --token <RUNNER_TOKEN>
```

> runner 디렉터리에는 `config.sh`(최초 설정)와 `run.sh`(포그라운드 실행) 스크립트가 함께 생성됩니다. systemd는 이 `run.sh`를 포그라운드로 실행하며 프로세스를 관리합니다.

### 2) systemd 유닛 파일 작성

`/etc/systemd/system/github-actions-runner-hibrain-prof-notifier.service` 파일을 아래 내용으로 생성합니다. **`User`/`Group`/`WorkingDirectory`/`ExecStart` 경로는 runner를 설치한 사용자·경로에 맞게 반드시 수정하세요.**

```ini
[Unit]
Description=GitHub Actions Self-hosted Runner (hibrain-prof-notifier)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple

# ✅ runner가 설치된 사용자/경로에 맞게 수정
User=invain
Group=invain
WorkingDirectory=/var/www/invain/github-actions/hibrain-prof-notifier

# run.sh는 포그라운드로 실행되며 systemd가 프로세스를 관리합니다
ExecStart=/var/www/invain/github-actions/hibrain-prof-notifier/run.sh

# 비정상 종료 시 자동 재시작
Restart=always
RestartSec=10

# 로그는 journald로 쌓임 (journalctl로 확인)
KillSignal=SIGINT
TimeoutStopSec=30

# (옵션) 파일 디스크립터/프로세스 제한 완화
LimitNOFILE=1048576

[Install]
WantedBy=multi-user.target
```

| 설정 | 설명 |
| --- | --- |
| `After` / `Wants=network-online.target` | 네트워크가 올라온 뒤 runner를 기동 |
| `User` / `Group` | runner를 설치·실행할 계정 (root 실행 비권장) |
| `WorkingDirectory` | runner가 설치된 디렉터리 |
| `ExecStart` | runner 포그라운드 실행 스크립트(`run.sh`)의 절대 경로 |
| `Restart=always` / `RestartSec=10` | 비정상 종료 시 10초 후 자동 재시작 |
| `KillSignal=SIGINT` / `TimeoutStopSec=30` | 중지 시 runner에 `SIGINT`를 보내 진행 중 작업을 정상 종료 |
| `LimitNOFILE` | 파일 디스크립터 제한 완화(옵션) |
| `WantedBy=multi-user.target` | 부팅 시 자동 시작 등록 대상 |

> ⚠️ runner 공식 설치 스크립트가 제공하는 `svc.sh install` 명령을 사용하면 위와 유사한 서비스가 자동 생성됩니다. 경로·계정을 직접 제어하고 싶을 때 위 유닛 파일을 수동으로 작성하세요. (두 방식을 동시에 등록하면 runner가 중복 실행되니 하나만 사용하세요.)

### 3) 서비스 등록 및 시작

```bash
# 유닛 파일 변경 사항 반영
sudo systemctl daemon-reload

# 부팅 시 자동 시작 + 즉시 시작
sudo systemctl enable --now github-actions-runner-hibrain-prof-notifier.service

# 상태 확인
systemctl status github-actions-runner-hibrain-prof-notifier.service
```

### 4) 로그 확인 및 운영

```bash
# 실시간 로그 보기 (journald)
journalctl -u github-actions-runner-hibrain-prof-notifier.service -f

# 서비스 재시작 / 중지
sudo systemctl restart github-actions-runner-hibrain-prof-notifier.service
sudo systemctl stop github-actions-runner-hibrain-prof-notifier.service
```

등록이 완료되면 저장소 **Settings → Actions → Runners** 에서 해당 runner가 **`Idle`(초록색)** 상태로 표시되며, 이후 일일 알림·주간 요약 워크플로우가 이 runner에서 자동으로 실행됩니다.

> 🔐 `GMAIL_APP_PASSWORD` 등 비밀 값은 self-hosted runner라 하더라도 유닛 파일이나 저장소 코드에 직접 넣지 말고 **GitHub Secrets**로 주입하세요. (워크플로우의 `env:` 참조)

---

## 🧪 테스트 팁

1. 키워드를 실제 존재하는 대학교로 설정
2. `web_addresses`에 m.hibrain.net URL 사용
3. `print()` 로그로 파싱되는 기간·링크 확인
4. Gmail SMTP 오류가 있으면 앱 비밀번호 확인
5. 로컬 회귀 테스트(실제 발송·크롤링 없이 검증):
   ```bash
   python test_faculty_filter.py   # 교수 임용 필터(산학 포함/제외) 회귀 테스트
   python test_dashboard.py        # 분류기·점수·마감일·Issue 파서·대시보드 데이터·이메일 렌더·자동 갱신
   python -m pytest -q             # 두 테스트 파일을 pytest로 한 번에 실행 (pytest 설치 시)
   ```
6. 대시보드 로컬 미리보기:
   ```bash
   python build_dashboard.py      # data/postings.json → docs/data.json
   python -m http.server 8000 -d docs   # http://localhost:8000 접속
   ```
   (GitHub Issue 이력에서 아카이브를 다시 만들려면 `python build_dashboard.py --sync-issues`)

---

## 📊 주간 채용 공지 현황 요약 및 자동 커밋 (Activity 유지)

GitHub Actions는 60일 동안 저장소에 커밋 등 코드 변화가 전혀 없으면 크론(Schedule) 실행이 자동으로 중단되는 정책이 있습니다. 이를 방지하고 매주 채용 현황을 요약하기 위해 다음이 구성되어 있습니다:

1. **주간 집계 스크립트 (`weekly_summary.py`)**: 
   * 매주 월~금요일 동안 깃허브 Issue에 등록된 알림 데이터들을 수집 및 파싱합니다.
   * 중복을 최신 정보 기준으로 필터링하여 대학교별 모집 기간 및 공지 링크 목록을 정리한 `data/university_hiring_status.json` 파일을 업데이트합니다.
2. **주간 자동 커밋 워크플로우 (`.github/workflows/weekly-summary.yml`)**:
   * 매주 토요일 오전 9시(KST)에 동작하여 위 요약 스크립트를 수행합니다.
   * `data/university_hiring_status.json` 파일에 변경이 생기면 자동으로 커밋 및 푸시하여 저장소를 활성화된 상태로 유지합니다.
   * 같은 실행에서 `weekly_summary.py`가 알림 Issue 이력을 `data/postings.json`으로 동기화하고 `docs/data.json`(56세 박사 적합도 대시보드 데이터)을 다시 만든 뒤 세 파일을 함께 커밋·푸시합니다.

---

## 📊 56세 박사 적합도 대시보드 (GitHub Pages)

👉 **<https://leemgs.github.io/hibrain-prof-notifier/>** (저장소 `docs/` 폴더, GitHub Pages 소스: `main` / `/docs`. `docs/.nojekyll`로 정적 파일 그대로 서빙)

**구성** (모바일/데스크톱 반응형 · 한국어 UI · Chart.js 4.4.7 저장소 내 포함)

1. **KPI 카드**: 전체 수집 공고 · 🎯 56세 박사 적합 공고 수·비율 · ⏰ 마감 임박(D-7) · 🤝 산학·비전임 수 · 🏫 수집 대학 수 (카드를 누르면 해당 필터가 켜짐)
2. **차트**
   * ① 트랙별 분포 (산학·실무 / 비전임·초빙 / 연구·강의 vs 일반 전임 / 연구원 / 판별 불가) — 도넛
   * ② 마감 일정 분포 (마감 지남 · D-3 · D-4~7 · D-8~14 · D-15~30 · D-31+ · 상시 · 미상, 적합/그 외 누적) — 막대
   * ③ 상위 대학 · 공고 유형 (상위 12곳, 적합/그 외 누적) — 가로 막대
   * ④ 적합도 분포 (0~100점 구간 히스토그램) + ⑤ 전공 키워드 히트 (AI·컴퓨터·전자 등)
3. **인터랙티브 필터**: 검색(대학·제목·키워드) · 트랙 선택 · 정렬(추천순/적합도순/마감 임박순/최신 수집순) · `🎯 56세 박사 적합만` `🤝 산학·비전임만` `⏰ 마감 임박 D-7` `🟢 지금 모집 중`
4. **추천 공고 카드**: 원문 하이브레인 링크 · D-Day(열람 시점 KST 기준 실시간 계산) · 적합도 점수 · 이유 태그 · 판정 사유 · 최초/최근 감지일
5. **적합 기준 패널**: 트랙·키워드·점수 공식·데이터 한계를 화면에서 그대로 공개

**데이터 원칙 — 실제 수집 데이터만 사용(가짜/샘플 없음)**

* `data/postings.json`: `main.py`가 실시간 수집한 공고 + 알림 Issue 이력 전체(2025-12 ~)에서 복원한 고유 공고 아카이브. 하이브레인 채용 고유번호(`/recruits/{id}`) 기준 중복 제거. 신규 Issue 공고에도 출처 번호를 보존하고 제목 안 대괄호를 유지합니다. 네트워크 없이 `python test_postings.py`로 아카이브 파서를 검증할 수 있습니다.
* `docs/data.json`: `build_dashboard.py`가 아카이브에서 계산한 KPI·차트·추천 공고 목록. 자동 생성 파일이며 직접 수정하지 않습니다.
* 제목을 수집하지 못한 과거 공고(2026-06 이전)는 **판별 불가**로 전체 집계에만 포함하고 적합 비율 계산에서는 제외합니다(대시보드에 건수 표기).
* D-Day·모집 상태는 `data.json`의 마감일을 기준으로 **페이지를 여는 시점(KST)** 에 다시 계산하므로 데이터 생성일이 지나도 최신 상태로 표시됩니다.
* 새 공고를 수집하면 `main.py`가 각 실행에서 `data/postings.json`·`docs/data.json`을 갱신하고(일일 알림 워크플로우는 현재 `contents: read`), 주간 워크플로우(`weekly-summary.yml` → `weekly_summary.py`)가 매주 토요일 Issue 이력 전체를 동기화해 `docs/data.json`을 커밋·푸시합니다. 수동으로도 갱신할 수 있습니다: `python build_dashboard.py --sync-issues`.
* D-Day는 열람 시점에 다시 계산되므로 데이터가 며칠 지나도 "마감 임박" 표시는 정확합니다.

---

## 📜 License

MIT License
자유롭게 수정·배포 가능합니다.

---
