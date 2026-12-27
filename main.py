#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import re
import json
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup, Tag
import random
import time

import classifier
import postings
import build_dashboard

# ---------------------------------------------------------
# 설정 로딩
# ---------------------------------------------------------

def load_config(path: str = "config.json"):
    with open(path, encoding="utf-8") as f:
        return json.load(f)

CONFIG = load_config()
USER_AGENT = CONFIG.get("browser_user_agent")
CONFIG_URLS = CONFIG.get("web_addresses", [])
MAX_LINKS = CONFIG.get("max_links", 2)

# 교수 임용(채용) 공고만 수집하기 위한 제목 필터
#  - include: 제목에 아래 단어 중 하나 이상이 있어야 함 (교수/교원 채용 신호)
#  - exclude: 아래 단어가 제목에 있으면 교수 임용이 아니라고 보고 제외
#    (Post-Doc/박사후연구원, 시간강사 등 비전임 직군)
#
#  ※ 산학 교수 채용 포함 여부:
#    "산학협력중점교수", "산학중점교수", "산학협력교수", "겸임교수(산학)" 등은
#    모두 "교수"(또는 "교원")를 제목에 포함하므로 include 조건을 만족해 수집된다.
#    (비전임 형태의 산학협력중점교수도 포함) 반면 "산학장학생", "산학협력단 직원"
#    처럼 교수/교원이 아닌 공고는 include 신호가 없어 자연히 제외된다.
#    → 이 동작은 test_faculty_filter.py 회귀 테스트로 고정되어 있다.
FACULTY_INCLUDE_TERMS = CONFIG.get("faculty_include_terms") or ["교수", "교원", "초빙", "임용"]
FACULTY_EXCLUDE_TERMS = CONFIG.get("faculty_exclude_terms") or [
    "Post-Doc", "Postdoc", "Post Doc", "포닥", "박사후", "시간강사",
]

# 산학협력(산학) 교수 채용을 눈에 띄게 강조하기 위한 신호어.
#  - "산학협력중점교수", "산학중점교수", "산학협력교수", "겸임교수(산학)",
#    "전임교원(산학협력)" 등 제목에 '산학'이 포함된 교수 공고를 강조 대상으로 본다.
#  - 수집 단계(is_faculty_posting)를 이미 통과한 제목에만 적용되므로
#    "산학장학생" 같은 비교수 공고는 애초에 이 함수까지 도달하지 않는다.
INDUSTRY_ACADEMIC_TERMS = CONFIG.get("industry_academic_terms") or ["산학"]


def recruit_key(url: str) -> str:
    """공고 URL에서 채용 고유번호(/recruits/{id})를 추출해 중복 판별 키로 사용한다.

    동일 공고가 목록 종류(listType=ING/RECOMM)에 따라 서로 다른 쿼리스트링을
    갖는 경우에도 같은 공고로 인식하여 중복을 제거한다.
    """
    m = re.search(r"/recruits/(\d+)", url)
    return m.group(1) if m else url


def is_faculty_posting(title: str) -> bool:
    """공고 제목이 '교수 임용(채용)' 공고인지 판별한다.

    include 단어 중 하나 이상을 포함하면서 exclude 단어는 포함하지 않아야 한다.
    """
    if not title:
        return False
    low = title.lower()
    if any(ex.lower() in low for ex in FACULTY_EXCLUDE_TERMS):
        return False
    return any(inc.lower() in low for inc in FACULTY_INCLUDE_TERMS)


def is_industry_academic_posting(title: str) -> bool:
    """공고 제목이 '산학협력(산학) 교수' 채용인지 판별한다.

    제목에 INDUSTRY_ACADEMIC_TERMS(기본값: '산학')의 단어가 하나라도 있으면
    산학 교수 공고로 보고 이메일에서 배경색으로 강조한다.
    """
    if not title:
        return False
    low = title.lower()
    return any(term.lower() in low for term in INDUSTRY_ACADEMIC_TERMS)

# 전역 세션 및 기본 헤더 설정 (403 완화용)
SESSION = requests.Session()
BASE_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
    "Connection": "keep-alive",
}
SESSION.headers.update(BASE_HEADERS)

# ---------------------------------------------------------
# 로그 버퍼 & 헬퍼
# ---------------------------------------------------------

LOG_MESSAGES: list[str] = []
LAST_FORBIDDEN_INFO: dict | None = None  # 마지막 403 정보 저장용

def log(msg: str):
    """콘솔에 출력 + LOG_MESSAGES에 저장"""
    print(msg)
    LOG_MESSAGES.append(msg)

# ---------------------------------------------------------
# 공인 IP 조회
# ---------------------------------------------------------

def get_public_ip() -> str:
    """GitHub Actions 러너의 공인 IP 조회 (실패 시 '(조회 실패)' 반환)"""
    try:
        resp = requests.get("https://api.ipify.org", timeout=5)
        if resp.status_code == 200:
            return resp.text.strip()
        return f"(조회 실패: status={resp.status_code})"
    except Exception as e:
        log(f"[WARN] 공인 IP 조회 실패: {e}")
        return "(조회 실패)"

# ---------------------------------------------------------
# 워밍업 요청 (추가된 부분)
# ---------------------------------------------------------

def warmup_session(url: str) -> None:
    """
    같은 도메인의 루트 페이지를 한 번 찍어서
    쿠키/세션 확보를 시도한다.
    한 실행(run) 안에서는 한 번만 수행한다.
    """
    if getattr(SESSION, "_warmed_up", False):
        return

    try:
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        log(f"[INFO] 워밍업 요청: {origin}")
        resp = SESSION.get(origin, timeout=10)
        log(f"[INFO] 워밍업 응답 코드: {resp.status_code}")
    except Exception as e:
        log(f"[WARN] 워밍업 요청 실패: {e}")
    finally:
        # 성공/실패와 관계없이 추가 워밍업은 하지 않도록 플래그 설정
        SESSION._warmed_up = True

# ---------------------------------------------------------
# 키워드 로딩
# ---------------------------------------------------------

def load_keywords(path: str = "keywords.txt"):
    """keywords.txt에서 키워드 목록을 읽는다."""
    keywords = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            kw = line.strip()
            if kw:
                keywords.append(kw)
    return keywords

# ---------------------------------------------------------
# HTML 가져오기 (403 완화 핵심)
# ---------------------------------------------------------

def fetch_page(url: str, max_retries: int = 3) -> str | None:
    """주어진 URL에서 HTML을 가져온다. (403/429/503 재시도 + 워밍업 + 지수형 딜레이)"""
    global LAST_FORBIDDEN_INFO

    if not url:
        return None

    # 모바일 도메인으로 자동 전환
    parsed_for_domain = urlparse(url)
    if parsed_for_domain.netloc == "www.hibrain.net":
        mobile_url = url.replace("://www.", "://m.")
        log(f"[INFO] www.hibrain.net 대신 모바일 도메인으로 시도: {mobile_url}")
        url = mobile_url

    # User-Agent 설정
    ua = USER_AGENT or (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/100.0.4896.127 Safari/537.36"
    )

    parsed = urlparse(url)
    origin = f"{parsed.scheme}://{parsed.netloc}"

    # 브라우저와 최대한 비슷한 헤더 세팅
    SESSION.headers.update({
        "User-Agent": ua,
        "Referer": origin + "/recruitment",
        "Origin": origin,
        "Upgrade-Insecure-Requests": "1",
        "Sec-Fetch-Site": "same-origin",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-User": "?1",
        "Accept-Encoding": "gzip, deflate, br",
    })

    # ★ 추가: 도메인 루트 워밍업 (실행당 1회)
    warmup_session(url)

    last_status: int | None = None

    # 재시도
    for attempt in range(1, max_retries + 1):
        # 시도할 때마다 딜레이를 조금씩 늘리는 지수형 + 랜덤 딜레이
        delay = random.uniform(1.0, 3.0) * attempt
        log(f"[INFO] {url} 요청 전 {delay:.2f}초 대기... (시도 {attempt}/{max_retries})")
        time.sleep(delay)

        try:
            resp = SESSION.get(url, timeout=15)
            last_status = resp.status_code
        except Exception as e:
            log(
                f"[ERROR] 요청 중 예외 발생: {url} ({e}) "
                f"(재시도 {attempt}/{max_retries})"
            )
            if attempt < max_retries:
                # 네트워크 예외 시에도 재시도
                continue
            return None

        # 정상 응답
        if resp.status_code == 200:
            resp.encoding = resp.apparent_encoding
            return resp.text

        # 403/429/503 → 접근 제한/과도한 요청/서비스 불가 → 재시도 후보
        if resp.status_code in (403, 429, 503):
            log(
                f"[WARN] 요청 실패: {url} (status={resp.status_code}), "
                f"재시도 {attempt}/{max_retries}"
            )
            # 마지막 시도 + 403이면 IP 차단 상황으로 기록
            if resp.status_code == 403 and attempt == max_retries:
                LAST_FORBIDDEN_INFO = {
                    "url": url,
                    "status": resp.status_code,
                }
            if attempt < max_retries:
                continue
            return None

        # 그 외 상태코드: 재시도해도 의미 없다고 보고 바로 종료
        log(f"[WARN] 요청 실패: {url} (status={resp.status_code})")
        return None

    log(f"[WARN] 재시도 후에도 HTML을 가져오지 못했습니다: {url} (마지막 status={last_status})")
    return None

# ---------------------------------------------------------
# HTML에서 키워드 링크와 모집기간 찾기
# ---------------------------------------------------------

def extract_period(a_tag: Tag) -> str:
    """
    주어진 <a> 태그를 포함하는 블록에서 모집 기간을 추출한다.
    - 모바일 구조 예시:
        <li class="banner ...">
          ...
          <div class="banner-information ...">
            <a class="banner-text-link" ...>
              <div class="date-text">25.12.01~내일마감</div>
              ...
    """
    # 우선 a_tag가 속한 최상위 <li>를 찾는다.
    li = a_tag.find_parent("li")
    if not li:
        return "(모집기간 정보 없음)"

    # 1) 모바일(hibrain m 사이트) 구조: .date-text 안에 기간이 들어있음
    date_div = li.find("div", class_="date-text")
    if date_div:
        text = date_div.get_text(strip=True)
        if text:
            # 예: "25.12.01~내일마감"
            return text

    # 2) 기존 PC 버전(또는 다른 구조) 대응: span.td_receipt 내부 숫자/특수기호 조합
    li_row = li if ("row" in li.get("class", []) and "sortRoot" in li.get("class", [])) else li.find_parent("li", class_="row sortRoot")
    if not li_row:
        return "(모집기간 정보 없음)"

    receipt_span = li_row.find("span", class_="td_receipt")
    if not receipt_span:
        return "(모집기간 정보 없음)"

    period_parts = []
    for content in receipt_span.contents:
        if isinstance(content, Tag) and 'number' in content.get('class', []):
            period_parts.append(content.get_text(strip=True))
        elif isinstance(content, Tag) and 'specialCharacter' in content.get('class', []):
            period_parts.append('~')
        elif isinstance(content, str):
            text = content.strip()
            if text and text != '&nbsp;~&nbsp;':
                period_parts.append(text)

    period_str = "".join(period_parts).replace('~~', '~').strip()

    if period_str and '~' in period_str:
        return period_str

    return "(모집기간 정보 없음)"


def find_keyword_links_in_html(html: str, base_url: str, keyword: str, max_links: int = 2):
    """HTML 본문에서 키워드가 포함된 '교수 임용(채용)' 공고 링크를 찾는다.

    반환값: (절대 URL, 모집기간, 공고 제목) 튜플의 리스트.
    키워드(대학명)가 제목에 포함되면서, 동시에 교수 임용 공고로 판별된
    (is_faculty_posting) 링크만 수집한다. → 기업/연구원/Post-Doc/시간강사 등
    비전임 공고는 제외된다.
    """
    soup = BeautifulSoup(html, "html.parser")
    results = []
    seen_urls = set()

    parsed = urlparse(base_url)
    origin = f"{parsed.scheme}://{parsed.netloc}"

    for a in soup.find_all("a", href=True):
        raw_href = a["href"].strip()
        if not raw_href:
            continue

        if raw_href.lower().startswith(("javascript:", "mailto:", "#")):
            continue

        if raw_href.startswith(("http://", "https://")):
            href_abs = raw_href
        else:
            href_abs = urljoin(origin, raw_href)

        text = a.get_text(" ", strip=True)
        if not text:
            continue

        if keyword not in text:
            continue

        # ★ 교수 임용(채용) 공고만 수집 (그 외 직군/광고성 링크 제외)
        if not is_faculty_posting(text):
            log(f"[SKIP] 교수 임용 공고 아님으로 제외: {text[:60]}")
            continue

        key = recruit_key(href_abs)
        if key not in seen_urls:
            period = extract_period(a)
            results.append((href_abs, period, text))
            seen_urls.add(key)
            if len(results) >= max_links:
                break

    return results

# ---------------------------------------------------------
# 이메일 본문 생성
# ---------------------------------------------------------

REPO_URL = "https://github.com/leemgs/hibrain-prof-notifier/"
DASHBOARD_URL = "https://leemgs.github.io/hibrain-prof-notifier/"

# 이메일 배지/행 스타일 — classifier.analyze_posting() 의 level_key 기준
_ROW_STYLES = {
    # 최우선: 산학·실무 (기존 산학 강조 스타일을 계승)
    "industry": {
        "td": ("padding:12px 14px;vertical-align:top;background:#fffbeb;"
               "border:1px solid #fcd34d;border-left:4px solid #f59e0b;border-radius:10px;"),
        "link_color": "#b45309",
        "link_bg": "background:#fef3c7;",
        "index_bg": "#f59e0b",
        "badge_bg": "#f59e0b", "badge_fg": "#ffffff",
        "chip_bg": "#fde68a", "chip_fg": "#78350f",
        "score_color": "#92400e",
    },
    # 적합: 비전임·초빙
    "non_tenure": {
        "td": ("padding:12px 14px;vertical-align:top;background:#ecfdf5;"
               "border:1px solid #6ee7b7;border-left:4px solid #10b981;border-radius:10px;"),
        "link_color": "#065f46",
        "link_bg": "background:#d1fae5;",
        "index_bg": "#059669",
        "badge_bg": "#059669", "badge_fg": "#ffffff",
        "chip_bg": "#a7f3d0", "chip_fg": "#065f46",
        "score_color": "#047857",
    },
    # 차선: 연구·강의 교수직
    "research_fit": {
        "td": ("padding:10px 14px;vertical-align:top;background:#f0f9ff;"
               "border:1px solid #bae6fd;border-left:4px solid #0ea5e9;border-radius:10px;"),
        "link_color": "#0369a1",
        "link_bg": "",
        "index_bg": "#0ea5e9",
        "badge_bg": "#e0f2fe", "badge_fg": "#075985",
        "chip_bg": "#bae6fd", "chip_fg": "#075985",
        "score_color": "#0369a1",
    },
}

_PLAIN_TAG_BY_LEVEL = {
    "industry": "🎯[산학·비전임 추천] ",
    "non_tenure": "⭐[56세 박사 적합] ",
    "research_fit": "🔹[연구·강의] ",
}


def _kst_now():
    from datetime import datetime, timezone, timedelta
    return datetime.now(timezone(timedelta(hours=9)))


def _fit_banner_text(fit_total: int, priority_total: int) -> str:
    """헤더 요약 배너 한 줄 — '이 중 56세 박사 적합 N건(산학·비전임)'."""
    if fit_total <= 0:
        return "이 중 56세 박사 적합 공고 없음 — 일반 전임·연구원 위주"
    if priority_total == fit_total:
        return f"이 중 56세 박사 적합 {fit_total}건(산학·비전임)"
    if priority_total == 0:
        return f"이 중 56세 박사 적합 {fit_total}건(연구·강의)"
    return f"이 중 56세 박사 적합 {fit_total}건(산학·비전임 {priority_total}건 포함)"


def _prepare_email_cards(matches: dict, today=None):
    """matches 를 분류·점수화하고 '적합 공고가 맨 위'로 오도록 공고/대학 카드를 정렬한다.

    반환: (cards, fit_total, priority_total)
      cards: [{keyword, rows:[{url, period, title, order, cls}], fit_count, priority_count, best, orig}]
    """
    detected_at = _kst_now()
    cards = []
    for orig_idx, (kw, link_periods) in enumerate(matches.items()):
        rows = []
        for order, (u, period, title) in enumerate(link_periods):
            cls = classifier.analyze_posting(
                title or "", period, detected_at=detected_at, today=today
            )
            rows.append({"url": u, "period": period, "title": title or "",
                         "order": order, "cls": cls})
        # 공고 정렬: 적합 → 산학·비전임 → 점수 높은 순 → 원래 순서
        rows.sort(key=lambda r: (
            0 if r["cls"]["fit"] else 1,
            0 if r["cls"]["priority"] else 1,
            -r["cls"]["score"],
            r["order"],
        ))
        fit_count = sum(1 for r in rows if r["cls"]["fit"])
        priority_count = sum(1 for r in rows if r["cls"]["priority"])
        best = max((r["cls"]["score"] for r in rows), default=0)
        cards.append({
            "keyword": kw, "rows": rows, "orig": orig_idx,
            "fit_count": fit_count, "priority_count": priority_count, "best": best,
        })
    # 대학 카드 정렬: 우선 적합 보유 → 적합 보유 → 그 외(원래 순서)
    cards.sort(key=lambda c: (
        0 if c["priority_count"] else (1 if c["fit_count"] else 2),
        -c["best"],
        c["orig"],
    ))
    fit_total = sum(c["fit_count"] for c in cards)
    priority_total = sum(c["priority_count"] for c in cards)
    return cards, fit_total, priority_total


def _row_badges_html(cls: dict) -> str:
    """공고 행 상단의 배지 + 매칭 사유 태그 + 적합도 점수 HTML."""
    level_key = cls["level_key"]
    style = _ROW_STYLES.get(level_key)
    chips = []
    for tag in cls.get("tags", [])[:3]:
        if style:
            chips.append(
                f'<span style="display:inline-block;background:{style["chip_bg"]};'
                f'color:{style["chip_fg"]};font-size:11px;font-weight:700;'
                f'padding:2px 8px;border-radius:8px;margin-right:4px;">{_esc(tag)}</span>'
            )
        else:
            chips.append(
                '<span style="display:inline-block;background:#e2e8f0;color:#475569;'
                'font-size:11px;font-weight:700;padding:2px 8px;border-radius:8px;'
                f'margin-right:4px;">{_esc(tag)}</span>'
            )
    for syn in cls.get("synergy", [])[:2]:
        chips.append(
            '<span style="display:inline-block;background:#e0f2fe;color:#075985;'
            'font-size:11px;font-weight:700;padding:2px 8px;border-radius:8px;'
            f'margin-right:4px;">⚡ {_esc(syn)}</span>'
        )
    if style:
        badge = (
            f'<span style="display:inline-block;background:{style["badge_bg"]};'
            f'color:{style["badge_fg"]};font-size:11px;font-weight:800;padding:2px 9px;'
            f'border-radius:20px;margin-right:6px;vertical-align:middle;white-space:nowrap;">'
            f'{_esc(cls["badge"])}</span>'
        )
        score_html = (
            f'<span style="color:{style["score_color"]};font-size:11px;font-weight:800;'
            f'margin-left:2px;white-space:nowrap;">적합도 {cls["score"]}점</span>'
        )
    else:
        badge = (
            '<span style="display:inline-block;background:#f1f5f9;color:#64748b;'
            'font-size:11px;font-weight:700;padding:2px 9px;border-radius:20px;'
            'margin-right:6px;vertical-align:middle;white-space:nowrap;">'
            f'{_esc(cls["badge"])}</span>'
        )
        score_html = ""
    return (
        '<div style="margin-bottom:7px;line-height:1.9;">'
        f'{badge}{"".join(chips)}{score_html}'
        '</div>'
    )


def build_email_body(matches: dict, ip: str | None = None):
    """matches 딕셔너리를 기반으로 평문(plain text) 이메일 본문을 생성한다."""
    if ip is None:
        ip = get_public_ip()

    cards, fit_total, priority_total = _prepare_email_cards(matches)

    lines = []
    lines.append("[Hibrain 임용 알리미] 지정 키워드 신규 감지 결과\n")
    lines.append(f"- 깃허브 액션 IP주소: {ip}")
    lines.append(f"- 🎯 {_fit_banner_text(fit_total, priority_total)} — 적합 공고를 맨 위로 우선 정렬\n")
    for card in cards:
        kw = card["keyword"]
        rows = card["rows"]
        period_info = rows[0]["period"] if rows else "(모집기간 정보 없음)"
        lines.append(f"■ 키워드: {kw} (모집기간: {period_info})")

        if rows:
            for i, row in enumerate(rows, start=1):
                title = row["title"]
                cls = row["cls"]
                tag = _PLAIN_TAG_BY_LEVEL.get(cls["level_key"], "")
                if title:
                    lines.append(f"  - 관련 링크 {i}: {tag}[{title}] {row['url']}")
                else:
                    lines.append(f"  - 관련 링크 {i}: {tag}{row['url']}")
        else:
            lines.append("  - (교수 임용 공고 링크 없음)")
        lines.append("")

    lines.append("-----")
    lines.append(f"📊 56세 박사 적합도 대시보드: {DASHBOARD_URL}")
    lines.append("GitHub Repo Address:")
    lines.append(REPO_URL)

    return "\n".join(lines)


def _esc(text: str) -> str:
    """HTML 특수문자 이스케이프."""
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def build_email_html(matches: dict, ip: str | None = None):
    """matches 딕셔너리를 기반으로 가독성 높은 HTML 이메일 본문을 생성한다.

    * 56세 희망퇴직 박사가 응시하기 좋은 공고(산학·비전임·연구/강의)를
      대학 카드와 공고 행 모두에서 맨 위로 우선 정렬한다.
    * 해당 공고에는 강조 테두리 + 배지(🎯 산학·비전임 추천 / ⭐ 56세 박사 적합 /
      🔹 연구·강의 트랙)와 매칭 사유 태그·적합도 점수를 붙인다.
    * 이메일 클라이언트(Gmail 등) 호환성을 위해 모든 스타일은 인라인으로 작성한다.
    """
    if ip is None:
        ip = get_public_ip()

    cards_data, fit_total, priority_total = _prepare_email_cards(matches)
    total_kw = len(cards_data)
    total_links = sum(len(c["rows"]) for c in cards_data)

    # 카드 색상 팔레트 (대학별로 순환)
    accents = ["#2563eb", "#0891b2", "#7c3aed", "#db2777", "#ea580c", "#16a34a"]

    cards = []
    for idx, card in enumerate(cards_data):
        kw = card["keyword"]
        rows = card["rows"]
        accent = accents[idx % len(accents)]
        count = len(rows)

        link_rows = []
        if rows:
            for i, row in enumerate(rows, start=1):
                u = row["url"]
                period = row["period"]
                title = row["title"]
                cls = row["cls"]
                style = _ROW_STYLES.get(cls["level_key"])

                title_html = _esc(title) if title else "공고 바로가기"
                badge_html = _row_badges_html(cls)
                period_html = (
                    f'<span style="color:#64748b;font-size:12px;margin-left:32px;">🗓 {_esc(period)}</span>'
                    if period and period != "(모집기간 정보 없음)" else ""
                )

                if style:
                    td_style = style["td"]
                    link_style = (
                        f'color:{style["link_color"]};text-decoration:none;font-size:15px;'
                        'word-break:break-word;font-weight:800;'
                        f'{style["link_bg"]}padding:1px 4px;border-radius:4px;'
                        'box-decoration-break:clone;-webkit-box-decoration-break:clone;'
                    )
                    index_bg = style["index_bg"]
                else:
                    td_style = "padding:8px 0;vertical-align:top;"
                    link_style = (
                        f"color:{accent};text-decoration:none;font-size:15px;"
                        "word-break:break-word;font-weight:700;"
                    )
                    index_bg = accent

                link_rows.append(
                    f'''
                    <tr>
                      <td style="{td_style}">
                        {badge_html}
                        <span style="display:inline-block;min-width:22px;height:22px;line-height:22px;text-align:center;
                                     background:{index_bg};color:#ffffff;border-radius:11px;font-size:12px;font-weight:700;
                                     margin-right:10px;vertical-align:middle;">{i}</span>
                        <a href="{_esc(u)}" target="_blank" style="{link_style}">{title_html} →</a>
                        {period_html}
                        <div style="color:#94a3b8;font-size:11px;margin:3px 0 0 32px;word-break:break-all;">{_esc(u)}</div>
                      </td>
                    </tr>
                    <tr><td style="height:8px;line-height:8px;font-size:0;">&nbsp;</td></tr>'''
                )
        else:
            link_rows.append(
                '<tr><td style="padding:6px 0;color:#94a3b8;font-size:14px;">교수 임용 공고 링크 없음</td></tr>'
            )

        fit_badge = (
            '<span style="display:inline-block;background:#f59e0b;color:#ffffff;font-size:12px;font-weight:700;'
            f'padding:5px 12px;border-radius:20px;margin-right:6px;">🎯 56세 박사 적합 {card["fit_count"]}건</span>'
            if card["fit_count"] else ""
        )

        cards.append(
            f'''
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0"
                   style="margin:0 0 16px 0;border:1px solid #e2e8f0;border-left:4px solid {accent};
                          border-radius:10px;background:#ffffff;">
              <tr>
                <td style="padding:18px 20px;">
                  <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
                    <tr>
                      <td style="font-size:18px;font-weight:800;color:#0f172a;">🎓 {_esc(kw)}</td>
                      <td align="right" style="white-space:nowrap;">
                        {fit_badge}<span style="display:inline-block;background:#f1f5f9;color:#475569;font-size:12px;font-weight:600;
                                     padding:5px 12px;border-radius:20px;">교수 임용 공고 {count}건</span>
                      </td>
                    </tr>
                  </table>
                  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin-top:10px;">
                    {''.join(link_rows)}
                  </table>
                </td>
              </tr>
            </table>'''
        )

    banner_text = _fit_banner_text(fit_total, priority_total)
    if fit_total > 0:
        banner_html = (
            '<div style="display:inline-block;margin-top:14px;background:#fef3c7;color:#92400e;'
            'font-size:13.5px;font-weight:800;padding:9px 14px;border-radius:10px;">'
            f'🎯 {_esc(banner_text)}</div>'
        )
    else:
        banner_html = (
            '<div style="display:inline-block;margin-top:14px;background:#e2e8f0;color:#475569;'
            'font-size:13.5px;font-weight:800;padding:9px 14px;border-radius:10px;">'
            f'🎯 {_esc(banner_text)}</div>'
        )

    html = f'''<!DOCTYPE html>
<html lang="ko">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1.0"></head>
<body style="margin:0;padding:0;background:#f1f5f9;
             font-family:-apple-system,BlinkMacSystemFont,'Segoe UI','Apple SD Gothic Neo','Malgun Gothic',sans-serif;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f1f5f9;padding:24px 12px;">
    <tr>
      <td align="center">
        <table role="presentation" width="600" cellpadding="0" cellspacing="0"
               style="max-width:600px;width:100%;">

          <!-- 헤더 -->
          <tr>
            <td style="background:linear-gradient(135deg,#1e3a8a 0%,#2563eb 100%);
                       border-radius:12px 12px 0 0;padding:28px 28px 24px 28px;">
              <div style="color:#bfdbfe;font-size:13px;font-weight:600;letter-spacing:1px;">HIBRAIN · 교수 임용 알리미</div>
              <div style="color:#ffffff;font-size:24px;font-weight:800;margin-top:6px;">교수 임용 공고 신규 감지 🔔</div>
              <div style="color:#dbeafe;font-size:14px;margin-top:8px;">
                대학교 <b style="color:#ffffff;">{total_kw}</b>곳 · 교수 임용 공고 <b style="color:#ffffff;">{total_links}</b>건이 새로 감지되었습니다.
              </div>
              {banner_html}
              <div style="color:#dbeafe;font-size:12px;margin-top:8px;">
                🎯 표시·⭐ 표시 공고를 카드 맨 위로 우선 정렬했습니다 ·
                <a href="{DASHBOARD_URL}" target="_blank" style="color:#ffffff;text-decoration:underline;">대시보드에서 전체 보기</a>
              </div>
            </td>
          </tr>

          <!-- 본문 -->
          <tr>
            <td style="background:#f8fafc;padding:22px 22px 6px 22px;">
              {''.join(cards)}
            </td>
          </tr>

          <!-- 푸터 -->
          <tr>
            <td style="background:#f8fafc;border-radius:0 0 12px 12px;padding:12px 22px 24px 22px;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0"
                     style="border-top:1px solid #e2e8f0;padding-top:16px;">
                <tr>
                  <td style="padding-bottom:14px;">
                    <a href="{DASHBOARD_URL}" target="_blank"
                       style="display:inline-block;background:#2563eb;color:#ffffff;text-decoration:none;
                              font-size:13px;font-weight:700;padding:10px 16px;border-radius:10px;">
                      📊 56세 박사 적합도 대시보드 바로가기 →
                    </a>
                    <div style="color:#64748b;font-size:11px;margin-top:6px;">{DASHBOARD_URL}</div>
                  </td>
                </tr>
                <tr>
                  <td style="color:#94a3b8;font-size:12px;line-height:1.7;">
                    🌐 GitHub Actions IP: <span style="color:#475569;font-weight:600;">{_esc(ip)}</span><br>
                    📦 Repository:
                    <a href="{REPO_URL}" target="_blank" style="color:#2563eb;text-decoration:none;">{REPO_URL}</a><br>
                    <span style="color:#cbd5e1;">본 메일은 자동 발송되었습니다 · Self-hosted</span>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

        </table>
      </td>
    </tr>
  </table>
</body>
</html>'''
    return html


def update_dashboard_data(matches: dict):
    """수집한 공고를 data/postings.json 아카이브에 기록하고 docs/data.json 을 다시 만든다.

    이메일 발송 성공/실패와 무관하게 대시보드 데이터는 갱신되도록 main() 에서 먼저 호출한다.
    실패해도 알림(이메일·Issue) 흐름은 막지 않는다.
    """
    try:
        base_dir = os.path.dirname(os.path.abspath(__file__))
        store_path = os.path.join(base_dir, "data", "postings.json")
        out_path = os.path.join(base_dir, "docs", "data.json")
        store = postings.load_store(store_path)
        stats = postings.record_matches(store, matches)
        postings.save_store(store, store_path)
        data = build_dashboard.build_and_write(store_path, out_path)
        k = data["kpis"]
        log(f"[INFO] 대시보드 데이터 갱신: 공고 신규 {stats['added']}건 · 갱신 {stats['updated']}건 · "
            f"전체 {k['total_postings']}건 · 56세 박사 적합 {k['fit_postings']}건 · "
            f"산학·비전임 {k['priority_postings']}건")
        return stats
    except Exception as e:
        log(f"[WARN] 대시보드 데이터 갱신 실패: {type(e).__name__}: {e}")
        return None


# ---------------------------------------------------------
# SMTP 사전 연결 테스트
# ---------------------------------------------------------

def smtp_connection_test() -> bool:
    """SMTP 서버 연결 및 인증을 사전 검증한다.

    main() 시작 시 호출되어 GitHub Actions 로그에서 인증 상태를
    빠르게 확인할 수 있도록 단계별 결과를 출력한다.
    테스트 실패 시에도 메인 로직은 계속 진행된다.
    """
    SEP = "=" * 55
    log(SEP)
    log("[SMTP 연결 테스트] 시작")

    # email.json 에서 기본값 로드
    base_dir = os.path.dirname(os.path.abspath(__file__))
    email_json_path = os.path.join(base_dir, "data", "email.json")

    smtp_host = "smtp.gmail.com"
    smtp_port = 465
    smtp_user = None

    if os.path.exists(email_json_path):
        try:
            with open(email_json_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
                smtp_host = cfg.get("smtp_host", smtp_host)
                smtp_port = int(cfg.get("smtp_port", smtp_port))
                smtp_user = cfg.get("smtp_user")
        except Exception as e:
            log(f"[SMTP 연결 테스트] email.json 파싱 실패: {e}")

    # 환경변수 오버라이드
    env_user = os.environ.get("GMAIL_USER")
    smtp_pass = os.environ.get("GMAIL_APP_PASSWORD") or os.environ.get("SMTP_PASS")
    if env_user:
        smtp_user = env_user

    # ── 설정 출력 ──────────────────────────────────────────
    log(f"[SMTP 연결 테스트] Host : {smtp_host}")
    log(f"[SMTP 연결 테스트] Port : {smtp_port}")
    log(f"[SMTP 연결 테스트] User : {smtp_user or '(미설정)'}")

    if smtp_pass:
        # 비밀번호는 일부라도 로그/Issue에 남기지 않는다 (길이만 표시)
        masked = "*" * len(smtp_pass)
        log(f"[SMTP 연결 테스트] Pass : {masked} (길이: {len(smtp_pass)}자)")
        if len(smtp_pass) == 16:
            log("[SMTP 연결 테스트] 비밀번호 길이 16자 → Gmail 앱 비밀번호 형식 정상")
        else:
            log(
                f"[SMTP 연결 테스트] 경고: 비밀번호 길이 {len(smtp_pass)}자"
                " → Gmail 앱 비밀번호는 16자여야 합니다"
            )
    else:
        log("[SMTP 연결 테스트] Pass : (미설정 — GMAIL_APP_PASSWORD 환경변수 없음)")

    # ── 필수값 누락 조기 종료 ──────────────────────────────
    if not smtp_pass or not smtp_user:
        log("[SMTP 연결 테스트] FAIL — 필수 설정(계정/비밀번호) 누락")
        log(SEP)
        return False

    # ── 실제 연결 및 인증 테스트 ──────────────────────────
    try:
        if smtp_port == 465:
            log(f"[SMTP 연결 테스트] {smtp_host}:{smtp_port} SSL 연결 시도...")
            with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=15) as smtp:
                log("[SMTP 연결 테스트] SSL 연결 성공")
                code, _ = smtp.ehlo()
                log(f"[SMTP 연결 테스트] EHLO 응답 코드: {code}")
                log(f"[SMTP 연결 테스트] 로그인(인증) 시도: {smtp_user}")
                smtp.login(smtp_user, smtp_pass)
                log("[SMTP 연결 테스트] OK — 인증 성공 ✓")
        else:
            import ssl as _ssl
            ctx = _ssl.create_default_context()
            log(f"[SMTP 연결 테스트] {smtp_host}:{smtp_port} STARTTLS 연결 시도...")
            with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as smtp:
                smtp.ehlo()
                log("[SMTP 연결 테스트] TCP 연결 성공")
                smtp.starttls(context=ctx)
                log("[SMTP 연결 테스트] STARTTLS 협상 성공")
                log(f"[SMTP 연결 테스트] 로그인(인증) 시도: {smtp_user}")
                smtp.login(smtp_user, smtp_pass)
                log("[SMTP 연결 테스트] OK — 인증 성공 ✓")

        log(SEP)
        return True

    except smtplib.SMTPAuthenticationError as e:
        log(f"[SMTP 연결 테스트] FAIL — 인증 거부 (코드: {e.smtp_code}): {e.smtp_error}")
        log(
            "  Gmail은 일반 비밀번호로 SMTP 직접 접근을 허용하지 않습니다.\n"
            "  해결 방법:\n"
            "  1. Google 계정에서 2단계 인증(2FA) 활성화\n"
            "  2. https://myaccount.google.com/apppasswords 에서 앱 비밀번호(16자리) 생성\n"
            "  3. 생성된 앱 비밀번호를 GitHub Secret 'GMAIL_APP_PASSWORD' 값으로 업데이트"
        )
    except smtplib.SMTPConnectError as e:
        log(f"[SMTP 연결 테스트] FAIL — 서버 연결 실패: {e}")
    except smtplib.SMTPException as e:
        log(f"[SMTP 연결 테스트] FAIL — SMTP 오류: {type(e).__name__}: {e}")
    except OSError as e:
        log(f"[SMTP 연결 테스트] FAIL — 네트워크 오류: {e}")
    except Exception as e:
        log(f"[SMTP 연결 테스트] FAIL — 예외 발생: {type(e).__name__}: {e}")

    log(SEP)
    return False


# ---------------------------------------------------------
# 이메일 발송
# ---------------------------------------------------------

def send_email(subject: str, body: str, html_body: str | None = None):
    # 1. 기본값 설정 및 email.json 로드
    base_dir = os.path.dirname(os.path.abspath(__file__))
    email_json_path = os.path.join(base_dir, "data", "email.json")
    
    smtp_host = "smtp.gmail.com"
    smtp_port = 465
    smtp_user = None
    sender = None
    receivers = []
    
    if os.path.exists(email_json_path):
        try:
            with open(email_json_path, "r", encoding="utf-8") as f:
                email_cfg = json.load(f)
                smtp_host = email_cfg.get("smtp_host", smtp_host)
                smtp_port = int(email_cfg.get("smtp_port", smtp_port))
                smtp_user = email_cfg.get("smtp_user")
                sender = email_cfg.get("sender", smtp_user)
                
                recv_val = email_cfg.get("receivers", [])
                if isinstance(recv_val, list):
                    receivers = recv_val
                elif isinstance(recv_val, str):
                    receivers = [recv_val]
        except Exception as e:
            log(f"[WARN] 이메일 설정 파일(email.json) 파싱 실패: {e}")

    # 2. 환경변수 오버라이드 및 폴백 지원
    env_smtp_user = os.environ.get("GMAIL_USER")
    env_target_email = os.environ.get("TARGET_EMAIL")
    smtp_pass = os.environ.get("GMAIL_APP_PASSWORD") or os.environ.get("SMTP_PASS")
    
    if env_smtp_user:
        smtp_user = env_smtp_user
        sender = env_smtp_user
    if env_target_email:
        receivers = [env_target_email]

    # 유효성 검증
    if not smtp_pass:
        raise RuntimeError("GMAIL_APP_PASSWORD (또는 하위 호환용 SMTP_PASS) 환경변수를 설정해야 합니다.")
    if not smtp_user:
        raise RuntimeError("SMTP 사용자 계정(smtp_user)이 지정되지 않았습니다.")
    if not receivers:
        raise RuntimeError("수신자 이메일(receivers)이 지정되지 않았습니다.")

    to_addrs = [r.strip() for r in receivers if r.strip()]

    if html_body:
        # 평문 + HTML 멀티파트 (HTML 미지원 클라이언트는 평문 표시)
        msg = MIMEMultipart("alternative")
        msg.attach(MIMEText(body, "plain", _charset="utf-8"))
        msg.attach(MIMEText(html_body, "html", _charset="utf-8"))
    else:
        msg = MIMEText(body, _charset="utf-8")
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = ", ".join(to_addrs)

    log(f"[INFO] 이메일 발송 시도... Host: {smtp_host}, Port: {smtp_port}, User: {smtp_user}, To: {to_addrs}")

    try:
        if smtp_port == 465:
            with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=20) as smtp:
                smtp.login(smtp_user, smtp_pass)
                smtp.send_message(msg)
        else:
            import ssl
            ctx = ssl.create_default_context()
            with smtplib.SMTP(smtp_host, smtp_port, timeout=20) as smtp:
                smtp.ehlo()
                smtp.starttls(context=ctx)
                smtp.login(smtp_user, smtp_pass)
                smtp.sendmail(sender, to_addrs, msg.as_string())
    except smtplib.SMTPAuthenticationError:
        log(
            "[ERROR] SMTP 인증 실패 (535 Bad Credentials)\n"
            "  Gmail은 일반 비밀번호로 SMTP 직접 접근을 허용하지 않습니다.\n"
            "  해결 방법:\n"
            "  1. Google 계정에서 2단계 인증(2FA) 활성화\n"
            "  2. https://myaccount.google.com/apppasswords 에서 앱 비밀번호(16자리) 생성\n"
            "  3. 생성된 앱 비밀번호를 GitHub Secret 'GMAIL_APP_PASSWORD' 값으로 업데이트"
        )
        raise

    log("이메일 발송 완료")

# ---------------------------------------------------------
# GitHub Issue 자동 생성 (추가된 부분)
# ---------------------------------------------------------

def create_github_issue(title: str, body: str):
    """
    크롤링 결과를 GitHub Issue로도 남긴다.
    - GITHUB_REPOSITORY: 'owner/repo' 형식 (GitHub Actions에서 기본 제공)
    - GITHUB_TOKEN: GitHub API 인증 토큰 (GitHub Actions의 GITHUB_TOKEN 사용 권장)
    """
    repo = os.environ.get("GITHUB_REPOSITORY")
    token = os.environ.get("GITHUB_TOKEN")

    if not repo or not token:
        log("[WARN] GITHUB_REPOSITORY 또는 GITHUB_TOKEN 이 설정되어 있지 않아 Issue를 생성하지 않습니다.")
        return

    api_url = f"https://api.github.com/repos/{repo}/issues"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    }
    payload = {
        "title": title,
        "body": body,
    }

    try:
        resp = requests.post(api_url, headers=headers, json=payload, timeout=10)
    except Exception as e:
        log(f"[ERROR] GitHub Issue 생성 중 예외 발생: {e}")
        return

    if resp.status_code == 201:
        issue_url = resp.json().get("html_url")
        log(f"[INFO] GitHub Issue 생성 완료: {issue_url}")
    else:
        log(f"[WARN] GitHub Issue 생성 실패: status={resp.status_code}, body={resp.text}")


def build_email_failure_issue(error: Exception) -> tuple[str, str]:
    """
    GMAIL_APP_PASSWORD(SMTP 앱 비밀번호)로 이메일 전송이 실패했을 때,
    GitHub Issue로 등록할 제목/본문을 구성한다.
    비밀번호 값 자체는 절대 노출하지 않고, 설정 여부/길이 등 진단 정보만 남긴다.
    """
    from datetime import datetime, timezone, timedelta

    kst = timezone(timedelta(hours=9))
    now_kst = datetime.now(kst).strftime("%Y-%m-%d %H:%M:%S KST")

    # ── SMTP 설정값 수집 (값 자체는 노출하지 않음) ──────────
    base_dir = os.path.dirname(os.path.abspath(__file__))
    email_json_path = os.path.join(base_dir, "data", "email.json")
    smtp_host = "smtp.gmail.com"
    smtp_port = 465
    smtp_user = None
    if os.path.exists(email_json_path):
        try:
            with open(email_json_path, "r", encoding="utf-8") as f:
                email_cfg = json.load(f)
                smtp_host = email_cfg.get("smtp_host", smtp_host)
                smtp_port = email_cfg.get("smtp_port", smtp_port)
                smtp_user = email_cfg.get("smtp_user")
        except Exception:
            pass
    smtp_user = os.environ.get("GMAIL_USER") or smtp_user

    # ── 비밀번호 시크릿 설정 여부 진단 ─────────────────────
    app_pw = os.environ.get("GMAIL_APP_PASSWORD")
    legacy_pw = os.environ.get("SMTP_PASS")
    if app_pw:
        pw_status = f"GMAIL_APP_PASSWORD 설정됨 (길이 {len(app_pw)}자)"
        if len(app_pw) != 16:
            pw_status += " — ⚠️ Gmail 앱 비밀번호는 16자여야 합니다"
    elif legacy_pw:
        pw_status = f"SMTP_PASS(하위호환) 설정됨 (길이 {len(legacy_pw)}자)"
        if len(legacy_pw) != 16:
            pw_status += " — ⚠️ Gmail 앱 비밀번호는 16자여야 합니다"
    else:
        pw_status = "❌ 미설정 (GMAIL_APP_PASSWORD / SMTP_PASS 모두 없음)"

    auth_hint = ""
    if isinstance(error, smtplib.SMTPAuthenticationError):
        auth_hint = (
            "\n### 인증 실패(535) 해결 방법\n"
            "1. Google 계정에서 2단계 인증(2FA) 활성화\n"
            "2. https://myaccount.google.com/apppasswords 에서 앱 비밀번호(16자리) 생성\n"
            "3. 생성된 앱 비밀번호를 GitHub Secret `GMAIL_APP_PASSWORD` 값으로 업데이트\n"
        )

    logs = "\n".join(LOG_MESSAGES) if LOG_MESSAGES else "(로그 없음)"

    subject = "[Hibrain] 이메일 전송 실패 — SMTP 발송 오류 자동 보고"
    body = (
        "GMAIL_APP_PASSWORD(Gmail SMTP 앱 비밀번호)를 이용한 이메일 전송이 실패하여 "
        "자동으로 등록된 이슈입니다.\n\n"
        "### 실패 요약\n"
        f"- 발생 시각: {now_kst}\n"
        f"- 오류 유형: `{type(error).__name__}`\n"
        f"- 오류 메시지: {error}\n\n"
        "### SMTP 설정\n"
        f"- SMTP Host: {smtp_host}\n"
        f"- SMTP Port: {smtp_port}\n"
        f"- SMTP User: {smtp_user or '(미설정)'}\n"
        f"- 앱 비밀번호 시크릿: {pw_status}\n"
        f"{auth_hint}"
        "\n### 실행 로그\n"
        "```\n"
        f"{logs}\n"
        "```\n"
    )
    return subject, body

# ---------------------------------------------------------
# 메인 로직
# ---------------------------------------------------------

def main():
    smtp_connection_test()

    keywords = load_keywords()
    log(f"로드된 키워드: {keywords}")

    html_pages = []

    for u in CONFIG_URLS:
        t = random.uniform(1.0, 3.0)
        log(f"[{u}] 접근 전 {t:.2f}초 대기...")
        time.sleep(t)

        html = fetch_page(u)
        if html:
            html_pages.append((u, html))
        else:
            log(f"[WARN] HTML을 가져오지 못함: {u}")

    # ✅ 모든 URL에서 HTML을 못 가져왔고, 마지막 상태가 403인 경우 → IP 차단 에러 메일/Issue
    if not html_pages:
        if LAST_FORBIDDEN_INFO and LAST_FORBIDDEN_INFO.get("status") == 403:
            ip = get_public_ip()
            logs = "\n".join(LOG_MESSAGES) if LOG_MESSAGES else "(로그 없음)"

            subject = "[Hibrain] 임용 공지 알리미 (서버측 IP차단으로 정보수집 실패)"
            body = (
                "Hibrain 서버측의 특정 IP 차단(403 에러)으로 인한 정보 수집 불가\n"
                f"- 깃허브 액션 IP주소: {ip}\n"
                "- 로그 메세지:\n"
                f"{logs}\n"
            )

            log("=== IP 차단 에러 발생: 이메일/Issue 전송 ===")
            email_error = None
            try:
                send_email(subject, body)
            except Exception as e:
                log(f"[ERROR] 이메일 발송 실패: {e}")
                email_error = e
            create_github_issue(subject, body)
            if email_error:
                log("=== 이메일 전송 실패: 실패 정보 GitHub Issue 등록 ===")
                fail_subject, fail_body = build_email_failure_issue(email_error)
                create_github_issue(fail_subject, fail_body)
        else:
            log("[WARN] 어떤 URL에서도 HTML을 가져오지 못했습니다. 이메일/Issue 발송 없음.")
        return

    matches = {}

    for kw in keywords:
        found = []
        for base, html in html_pages:
            pairs = find_keyword_links_in_html(html, base, kw, max_links=MAX_LINKS)
            if pairs:
                found.extend(pairs)

        if found:
            unique = []
            seen = set()
            for url, period, title in found:
                key = recruit_key(url)
                if key not in seen:
                    unique.append((url, period, title))
                    seen.add(key)
                    if len(unique) >= MAX_LINKS:
                        break
            if unique:
                matches[kw] = unique

    if not matches:
        log("키워드 관련 링크 없음. 이메일/Issue 발송하지 않음.")
        return

    # 대시보드 데이터 갱신 (수집 공고 아카이브 기록 + docs/data.json 재생성)
    #   이메일 발송 성공/실패와 무관하게 대시보드가 최신 상태가 되도록 먼저 수행한다.
    update_dashboard_data(matches)

    ip = get_public_ip()
    body = build_email_body(matches, ip)
    html_body = build_email_html(matches, ip)
    subject = f"[Hibrain] 임용 공지 알리미 (최대 {MAX_LINKS}개 링크, Self-hosted)"

    log("=== 이메일/Issue 미리보기 ===")
    log(f"Subject: {subject}")
    log(body)
    log("=======================")

    # 이메일 발송 (HTML + 평문 멀티파트)
    email_error = None
    try:
        send_email(subject, body, html_body=html_body)
    except Exception as e:
        log(f"[ERROR] 이메일 발송 실패: {e}")
        email_error = e

    # GitHub Issue 생성 (이메일 발송 성공 여부와 관계없이 항상 시도)
    create_github_issue(subject, body)

    if email_error:
        # 이메일 전송 실패 → 실패 상세 정보를 별도 GitHub Issue로 등록
        log("=== 이메일 전송 실패: 실패 정보 GitHub Issue 등록 ===")
        fail_subject, fail_body = build_email_failure_issue(email_error)
        create_github_issue(fail_subject, fail_body)
        raise SystemExit(1)

if __name__ == "__main__":
    main()
