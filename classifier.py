#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""56세 희망퇴직 박사(공학·AI/SW/시스템 연구 경력) 관점의 공고 분류·적합도 점수·마감일 파서.

설계 원칙
---------
* 모든 판단은 공고 **제목**(과 수집 시점에 읽어낸 모집기간 문자열)만으로 결정되는
  결정적(deterministic) 키워드 규칙이다. 외부 API·LLM·임의 추정값을 쓰지 않는다.
* 어떤 키워드에 왜 매칭됐는지(`tags`, `synergy`, `reason`)를 항상 함께 돌려줘
  대시보드와 이메일이 '적합 이유'를 그대로 보여 줄 수 있다.
* 규칙은 이 파일 하나에만 있다. main.py(이메일), build_dashboard.py(대시보드),
  테스트가 모두 같은 규칙 함수를 호출한다.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))

TARGET_PROFILE = "56세 희망퇴직 박사(공학·AI/SW/시스템 연구 경력)"

# ---------------------------------------------------------
# 트랙 정의 (분류 우선순위 순)
# ---------------------------------------------------------
# brief의 '최우선 적합' 키워드를 트랙별로 나눠 두되, 아래처럼 실제 공고 제목에서
# 오탐이 나기 쉬운 표현은 규칙으로 보정한다.
#   - '산학협력단'(조직명), '다산학부'(아주대 다산학부대학)는 산학 트랙 신호가 아니므로
#     산학 신호 계산 전에 그 표현을 지운다.
#   - '초빙'은 일반 전임교원 공고 제목에도 흔히 쓰이므로(예: "전임교원 초빙")
#     '초빙교수/초빙교원'처럼 직위 이름일 때만 비전임 신호로 인정한다.
#   - '강사'는 교수직이 아닌 시간제 강의직이므로 연구·강의 트랙에 두고 감점한다.

INDUSTRY_TERMS = [
    "산학협력중점교수", "산학중점교수", "산학협력교수", "산학협력중점교원",
    "산학중점교원", "산학협력", "산학중점", "산학",
]
# 산학 신호 계산 전에 지워야 하는 '산학' 부분일치 오탐 표현.
#   - '산학협력단'  : 산학 트랙 교수가 아니라 산학협력단(조직) 소속 연구교수 공고
#   - '다산학부'    : 아주대 다산학부대학(교양 단과대학 이름) — '산학'이 우연히 들어감
FALSE_INDUSTRY_PHRASES = ["산학협력단", "다산학부"]

NON_TENURE_TERMS = [
    "비전임교원", "비전임", "겸임교수", "겸임교원", "겸임",
    "초빙교수", "초빙교원", "특임교수", "특임",
    "객원교수", "객원", "계약교수", "계약교원", "특별계약교원",
    "특별임용교원", "특별임용", "강의전담", "전담교수",
    "교육중점", "실무", "현장", "센터장", "단장",
]

RESEARCH_TERMS = ["학술연구교수", "BK연구교수", "연구교수", "연구교원", "강의교수"]
LECTURER_TERMS = ["강사"]
STAFF_TERMS = ["전문연구원", "선임연구원", "연구원"]
TENURE_TERMS = ["전임교원", "신임교원", "정년트랙", "정년", "전임"]
GENERIC_FACULTY_SIGNALS = ["초빙", "채용", "모집", "임용", "특별채용", "특별 채용", "공고"]

TRACK_LABELS = {
    "industry": "산학·실무",
    "non_tenure": "비전임·초빙",
    "research": "연구·강의",
    "tenure": "일반 전임",
    "staff": "연구원(비교수)",
    "other": "판별 불가",
}
TRACK_ORDER = ["industry", "non_tenure", "research", "tenure", "staff", "other"]

# 적합도 등급(라벨은 대시보드·이메일 공통 배지로 쓰인다)
LEVEL_LABELS = {
    "industry": "🎯 최우선 적합 · 산학·비전임",
    "non_tenure": "⭐ 56세 박사 적합",
    "research_fit": "🔹 연구·강의 교수직",
    "research_low": "강의(강사) 트랙",
    "tenure": "일반 전임(경쟁 높음)",
    "staff": "연구원(비교수 직군)",
    "other": "판별 불가",
}
SHORT_BADGES = {
    "industry": "🎯 산학·비전임 추천",
    "non_tenure": "⭐ 56세 박사 적합",
    "research_fit": "🔹 연구·강의 트랙",
    "research_low": "강의(강사) 트랙",
    "tenure": "일반 전임 · 경쟁 높음",
    "staff": "연구원(비교수)",
    "other": "판별 불가",
}

# ---------------------------------------------------------
# 전공/경력 시너지 키워드 (brief 지정 목록)
# ---------------------------------------------------------
# (표시명, 정규식). 짧은 영문 약어(AI/SW)는 단어 경계로만 매칭해 오탐을 막는다.
SYNERGY_PATTERNS = [
    ("AI", r"(?<![A-Za-z])AI(?![A-Za-z])"),
    ("인공지능", r"인공지능"),
    ("SW", r"(?<![A-Za-z])SW(?![A-Za-z])"),
    ("소프트웨어", r"소프트웨어"),
    ("컴퓨터", r"컴퓨터"),
    ("데이터", r"데이터"),
    ("반도체", r"반도체"),
    ("전자", r"전자"),
    ("정보통신", r"정보통신"),
    ("로봇", r"로봇"),
    ("보안", r"보안"),
    ("빅데이터", r"빅데이터"),
    ("임베디드", r"임베디드"),
    ("클라우드", r"클라우드"),
]

# 점수 규칙 (투명한 가산/감산식)
BASE_SCORES = {
    "industry": 70,
    "non_tenure": 62,
    "research": 50,
    "tenure": 32,
    "staff": 25,
    "other": 0,
}
SYNERGY_BONUS_PER = 8      # 시너지 키워드 1개당
SYNERGY_BONUS_CAP = 24     # 최대 3개까지 반영
SENIOR_BONUS_PER = 4       # 우선 신호(비전임·겸임·초빙·연구교수 등) 1개당
SENIOR_BONUS_CAP = 12
LECTURER_PENALTY = 12      # '강사' 단독(교수직 없음) 감점
FIT_SCORE_THRESHOLD = 50   # 연구·강의 트랙이 '적합'으로 인정받는 최소 점수

SENIOR_SIGNAL_TERMS = INDUSTRY_TERMS + NON_TENURE_TERMS + RESEARCH_TERMS


# ---------------------------------------------------------
# 키워드 매칭 헬퍼
# ---------------------------------------------------------
def normalize_title(title: str | None) -> str:
    """제목 문자열 정규화(공백 정리)."""
    return re.sub(r"\s+", " ", str(title or "")).strip()


def _match_terms(title: str, terms: list[str]) -> list[str]:
    """terms 중 제목에 나타난 것을 '긴 것 우선'으로 뽑는다.

    더 긴 매칭 안에 완전히 포함되는 짧은 매칭(예: '산학협력중점교수' 안의 '산학')은
    중복으로 세지 않는다. 반환값은 제목에 처음 나타난 순서다.
    """
    hits: list[tuple[int, str]] = []
    covered: list[tuple[int, int]] = []
    for term in sorted(set(terms), key=len, reverse=True):
        for m in re.finditer(re.escape(term), title, flags=re.IGNORECASE):
            s, e = m.span()
            if any(cs <= s and e <= ce for cs, ce in covered):
                continue
            covered.append((s, e))
            hits.append((s, term))
    hits.sort(key=lambda x: x[0])
    out: list[str] = []
    for _, term in hits:
        if term not in out:
            out.append(term)
    return out


def match_synergy(title: str) -> list[str]:
    """전공/경력 시너지 키워드 매칭 목록(중복 제거)."""
    t = normalize_title(title)
    if not t:
        return []
    found: list[str] = []
    for name, pattern in SYNERGY_PATTERNS:
        if re.search(pattern, t, flags=re.IGNORECASE):
            found.append(name)
    return found


# ---------------------------------------------------------
# 트랙 분류
# ---------------------------------------------------------
def classify_track(title: str | None) -> str:
    """공고 제목 → 트랙 키(industry/non_tenure/research/tenure/staff/other)."""
    t = normalize_title(title)
    if not t:
        return "other"

    # 1) 산학·실무 트랙 — 조직명 '산학협력단'은 제외하고 검사
    t_no_org = t
    for phrase in FALSE_INDUSTRY_PHRASES:
        t_no_org = t_no_org.replace(phrase, " ")
    if _match_terms(t_no_org, INDUSTRY_TERMS):
        return "industry"

    # 2) 비전임·초빙 트랙
    if _match_terms(t, NON_TENURE_TERMS):
        return "non_tenure"

    # 3) 연구·강의 교수직 트랙 (연구교수/학술연구교수/강의교수)
    if _match_terms(t, RESEARCH_TERMS):
        return "research"

    # 4) 강사(시간제 강의직)
    if _match_terms(t, LECTURER_TERMS):
        return "research"

    # 5) 비교수 연구원 (수집 필터의 '교수' 부분일치 — 예: 교수학습개발센터 전문연구원 — 로 유입)
    if _match_terms(t, STAFF_TERMS):
        return "staff"

    # 6) 일반 전임(정년트랙 계열)
    if _match_terms(t, TENURE_TERMS):
        return "tenure"

    # 7) '교수 초빙/채용/모집' 같은 일반 교수 공고는 일반 전임 비교군으로 둔다.
    if "교수" in t and any(sig in t for sig in GENERIC_FACULTY_SIGNALS):
        return "tenure"

    return "other"


# ---------------------------------------------------------
# 마감일 파싱
# ---------------------------------------------------------
_DATE_RE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{2})$")
UNKNOWN_PERIOD_NOTES = {"(모집기간 정보 없음)"}


def _yy_mm_dd(text: str) -> date | None:
    m = _DATE_RE.match(text)
    if not m:
        return None
    yy, mm, dd = (int(g) for g in m.groups())
    try:
        return date(2000 + yy, mm, dd)
    except ValueError:
        return None


def kst_date_of(value) -> date | None:
    """ISO 문자열/ datetime → KST 기준 date."""
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    return dt.astimezone(KST).date()


def parse_period(period: str | None, detected_at=None) -> dict:
    """모집기간 문자열 → {'start','deadline','deadline_note'}.

    - '26.12.21~26.12.29'      → start/deadline 모두 계산
    - '26.12.18~내일마감'      → 감지 시점(detected_at, KST) 기준 +1일
    - '26.12.02~오늘마감'      → 감지 시점(KST) 당일
    - '채용시까지', '상시', '공고문참조', '관련URL참조' → deadline None + note
    """
    raw = str(period or "").strip()
    if not raw or raw in UNKNOWN_PERIOD_NOTES:
        return {"start": None, "deadline": None, "deadline_note": "모집기간 미상"}

    compact = raw.replace(" ", "")
    if "~" in compact:
        left, right = compact.split("~", 1)
        start = _yy_mm_dd(left)
        end = _yy_mm_dd(right)
        note = None
        if end is None:
            ref = kst_date_of(detected_at)
            if right == "오늘마감" and ref:
                end = ref
                note = "오늘마감"
            elif right == "내일마감" and ref:
                end = ref + timedelta(days=1)
                note = "내일마감"
            else:
                note = right or "마감일 미상"
        return {
            "start": start.isoformat() if start else None,
            "deadline": end.isoformat() if end else None,
            "deadline_note": note,
        }

    return {"start": None, "deadline": None, "deadline_note": compact}


# ---------------------------------------------------------
# 공고 1건 분석
# ---------------------------------------------------------
def analyze_posting(
    title: str | None,
    period: str | None = None,
    detected_at=None,
    today: date | str | None = None,
) -> dict:
    """공고 1건에 대한 트랙·점수·태그·마감 정보를 계산한다.

    Args:
        title: 공고 제목(수집하지 못했으면 빈 문자열)
        period: 모집기간 문자열(예: '26.12.21~26.12.29')
        detected_at: 모집기간 문자열을 읽어낸 시점(ISO 문자열/datetime).
                     '오늘마감'/'내일마감' 상대 표현 환산에 쓰인다.
        today: D-day 계산 기준일(기본: KST 오늘)
    """
    t = normalize_title(title)
    track = classify_track(t)

    # 태그: 트랙 판정에 쓴 키워드 + 시너지 키워드
    tags: list[str] = []
    if t:
        if track == "industry":
            t_no_org = t
            for phrase in FALSE_INDUSTRY_PHRASES:
                t_no_org = t_no_org.replace(phrase, " ")
            tags = _match_terms(t_no_org, INDUSTRY_TERMS)[:2]
        elif track == "non_tenure":
            tags = _match_terms(t, NON_TENURE_TERMS)[:3]
        elif track == "research":
            tags = (_match_terms(t, RESEARCH_TERMS) or _match_terms(t, LECTURER_TERMS))[:2]
        elif track == "tenure":
            tags = _match_terms(t, TENURE_TERMS)[:2]
        elif track == "staff":
            tags = _match_terms(t, STAFF_TERMS)[:2]
    synergy = match_synergy(t) if t else []

    # 점수
    base = BASE_SCORES[track]
    synergy_bonus = min(SYNERGY_BONUS_CAP, SYNERGY_BONUS_PER * len(synergy))
    senior_hits = _match_terms(t, SENIOR_SIGNAL_TERMS) if t else []
    senior_bonus = min(SENIOR_BONUS_CAP, SENIOR_BONUS_PER * len(senior_hits))
    penalty = LECTURER_PENALTY if (track == "research" and "강사" in t and "교수" not in t) else 0
    score = max(0, min(100, base + synergy_bonus + senior_bonus - penalty))

    # 적합 판정
    if track in ("industry", "non_tenure"):
        fit = True
        priority = True
    elif track == "research" and score >= FIT_SCORE_THRESHOLD:
        fit = True
        priority = False
    else:
        fit = False
        priority = False

    if track == "research":
        level_key = "research_fit" if fit else "research_low"
    else:
        level_key = track

    # 마감 정보
    period_info = parse_period(period, detected_at)

    # 기준일
    if isinstance(today, str):
        today_d = date.fromisoformat(today[:10])
    elif isinstance(today, date):
        today_d = today
    else:
        today_d = datetime.now(KST).date()

    deadline = period_info["deadline"]
    start = period_info["start"]
    d_day = None
    status = "unknown"
    if deadline:
        deadline_d = date.fromisoformat(deadline)
        d_day = (deadline_d - today_d).days
        if d_day < 0:
            status = "closed"
        elif start and date.fromisoformat(start) > today_d:
            status = "upcoming"
        else:
            status = "open"
    elif period_info["deadline_note"] in ("채용시까지", "상시"):
        status = "open"  # 상시 모집

    # 사람이 읽는 판정 사유
    reason_parts = []
    if track == "other":
        reason_parts.append("제목 미수집 또는 판별 키워드 없음")
    else:
        if tags:
            reason_parts.append(f"제목에 '{tags[0]}' 포함 → {TRACK_LABELS[track]} 트랙")
        else:
            reason_parts.append(f"{TRACK_LABELS[track]} 트랙")
    if synergy:
        reason_parts.append(f"전공 시너지: {', '.join(synergy)} (+{synergy_bonus})")
    if penalty:
        reason_parts.append(f"강사 단독 감점 (-{penalty})")
    reason_parts.append(f"점수 {base}+{senior_bonus}+{synergy_bonus}-{penalty}={score}")

    return {
        "track": track,
        "track_label": TRACK_LABELS[track],
        "level": LEVEL_LABELS[level_key],
        "badge": SHORT_BADGES[level_key],
        "level_key": level_key,
        "score": score,
        "fit": fit,
        "priority": priority,
        "tags": tags,
        "synergy": synergy,
        "senior_hits": senior_hits,
        "reason": " · ".join(reason_parts),
        "start": start,
        "deadline": deadline,
        "deadline_note": period_info["deadline_note"],
        "d_day": d_day,
        "status": status,
    }


def rules_document() -> dict:
    """대시보드 '적합 기준' 패널과 데이터 파일에 넣을 규칙 설명(투명성)."""
    return {
        "target_profile": TARGET_PROFILE,
        "tracks": [
            {
                "key": "industry",
                "label": TRACK_LABELS["industry"],
                "priority": True,
                "terms": INDUSTRY_TERMS,
                "note": "최우선 적합. '산학협력단'(조직명)·'다산학부'(아주대 다산학부대학)는 '산학' 부분일치 오탐이므로 판정 전 제거한다.",
            },
            {
                "key": "non_tenure",
                "label": TRACK_LABELS["non_tenure"],
                "priority": True,
                "terms": NON_TENURE_TERMS,
                "note": "'초빙'은 '초빙교수/초빙교원' 형태일 때만 비전임 신호로 인정한다(일반 전임 공고의 '전임교원 초빙'과 구분).",
            },
            {
                "key": "research",
                "label": TRACK_LABELS["research"],
                "priority": False,
                "terms": RESEARCH_TERMS + LECTURER_TERMS,
                "note": f"연구교수·강의교수는 {FIT_SCORE_THRESHOLD}점 이상이면 적합, '강사' 단독은 {LECTURER_PENALTY}점 감점.",
            },
            {
                "key": "tenure",
                "label": TRACK_LABELS["tenure"],
                "priority": False,
                "terms": TENURE_TERMS + ["교수 + 초빙/채용/모집"],
                "note": "숨기지 않고 '일반 전임(경쟁 높음)' 비교군으로 표시한다.",
            },
            {
                "key": "staff",
                "label": TRACK_LABELS["staff"],
                "priority": False,
                "terms": STAFF_TERMS,
                "note": "수집 필터의 '교수' 부분일치(예: 교수학습개발센터 연구원)로 유입된 비교수 연구직.",
            },
            {
                "key": "other",
                "label": TRACK_LABELS["other"],
                "priority": False,
                "terms": [],
                "note": "제목을 수집하지 못한 과거 공고(2026-06 이전). 전체 집계에는 포함하되 적합 비율 계산에서는 제외한다.",
            },
        ],
        "synergy_terms": [name for name, _ in SYNERGY_PATTERNS],
        "scoring": {
            "base_scores": BASE_SCORES,
            "synergy_bonus_per_hit": SYNERGY_BONUS_PER,
            "synergy_bonus_cap": SYNERGY_BONUS_CAP,
            "senior_signal_bonus_per_hit": SENIOR_BONUS_PER,
            "senior_signal_bonus_cap": SENIOR_BONUS_CAP,
            "lecturer_penalty": LECTURER_PENALTY,
            "fit_score_threshold": FIT_SCORE_THRESHOLD,
            "formula": "score = min(100, 기본점수(트랙) + 우선신호 가산(최대 12) + 전공 시너지 가산(최대 24) - 강사 감점)",
            "fit_rule": "적합 = 산학·실무 트랙 또는 비전임·초빙 트랙, 또는 연구·강의 트랙 중 50점 이상",
            "priority_rule": "산학·비전임 = 산학·실무 트랙 + 비전임·초빙 트랙",
        },
    }
