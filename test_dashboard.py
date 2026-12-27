#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""대시보드·이메일 고도화 회귀 테스트.

검증 범위
1. classifier — 56세 박사 적합 트랙 분류 / 적합도 점수 / 마감일 파싱
2. postings   — 알림 Issue 본문 파서 / 중복 제거 병합 / 신규·갱신 통계
3. build_dashboard — 대시보드 데이터(KPI·차트·정렬) 생성
4. main       — 개선된 이메일 HTML/평문 렌더(배너·배지·우선 정렬·대시보드 링크)
                및 weekly_summary 평문 파서 호환성
5. main.update_dashboard_data — 수집 시 아카이브·docs/data.json 자동 갱신

실행:
    python test_dashboard.py
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone

import classifier
import postings
import build_dashboard
import main
import weekly_summary

KST = timezone(timedelta(hours=9))
FAILURES = []
CHECKS = 0


def check(cond, msg):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"  [OK ] {msg}")
    else:
        print(f"  [FAIL] {msg}")
        FAILURES.append(msg)


# ---------------------------------------------------------
# 1. classifier
# ---------------------------------------------------------
def test_track_classification():
    print("\n── 1. 트랙 분류 (classify_track) ──")
    cases = [
        # 산학·실무 (최우선)
        ("경희대학교 경희의과학연구원 산학협력중점교수 모집", "industry"),
        ("아주대학교 첨단바이오융합대학 산학협력교수 모집", "industry"),
        ("명지대학교 취창업지원처 현장실습지원센터 산학협력교수 모집", "industry"),
        ("성결대학교 2027학년도 1학기 전임교원(정년/연구/산학협력) 초빙", "industry"),
        ("명지대학교 산학중점교수 채용", "industry"),
        # 비전임·초빙
        ("명지대학교 2027학년도 1학기 비전임교원 초빙", "non_tenure"),
        ("홍익대학교 2027학년도 제1학기 비전임교원(겸임/초빙/강사) 초빙", "non_tenure"),
        ("수원대학교 대학원 객원교수 모집", "non_tenure"),
        ("용인예술과학대학교 2027학년도 1학기 교원(전임, 겸임, 강사) 초빙", "non_tenure"),
        ("아주대학교의료원 2027학년도 1학기 특별임용교원(진료교수) 초빙", "non_tenure"),
        ("수원대학교 앵커사업단 전담교수 모집", "non_tenure"),
        ("단국대학교 창업지원단 초빙교수 모집", "non_tenure"),
        ("경기대학교 겸임 및 초빙교수 모집 (5차)", "non_tenure"),
        # 연구·강의
        ("경희대학교 국제캠퍼스 컴퓨터공학부 연구원/학술연구교수 채용", "research"),
        ("경기대학교 소프트웨어중심대학사업단 연구교수 모집", "research"),
        ("아주대학교 인문대학 문화콘텐츠학과 강의교수 모집", "research"),
        ("강남대학교 2026학년도 2학기 강사 초빙", "research"),
        # '다산학부'·'산학협력단'은 '산학' 부분일치 오탐이면 안 된다
        ("아주대학교 다산학부대학 강의교수 모집", "research"),
        ("한신대학교 산학협력단 연구교수 모집", "research"),
        # 비교수 연구원
        ("경기대학교 교수학습개발센터 전문연구원 모집", "staff"),
        ("용인대학교 교육혁신처 교수학습지원센터 선임연구원 모집", "staff"),
        # 일반 전임 (비교군)
        ("아주대학교 2027학년도 1학기 전임교원 초빙", "tenure"),
        ("성균관대학교 전자전기공학부 전임교원 초빙", "tenure"),
        ("경희대학교 서울캠퍼스 2026학년도 2학기 교수 초빙 (추가)", "tenure"),
        ("수원과학대학교 2027학년도 1학기 교수 초빙", "tenure"),
        ("한국외국어대학교 2027학년도 1학기 교수 초빙", "tenure"),
        # 판별 불가
        ("", "other"),
        ("   ", "other"),
    ]
    for title, expected in cases:
        actual = classifier.classify_track(title)
        check(actual == expected, f"track={actual:<10} (기대 {expected:<10}) | {title}")


def test_scoring_and_fit():
    print("\n── 2. 적합도 점수·적합 판정 (analyze_posting) ──")
    today = "2026-12-27"
    a = classifier.analyze_posting("경희대학교 경희의과학연구원 산학협력중점교수 모집", "26.10.22~26.11.03", today=today)
    check(a["priority"] and a["fit"], "산학협력중점교수 → 우선 적합(fit/priority)")
    check(a["score"] == 74, f"산학협력중점교수 점수 74 (실제 {a['score']})")
    check("산학협력중점교수" in a["tags"], "산학협력중점교수 태그 포함")

    b = classifier.analyze_posting("명지대학교 2027학년도 1학기 비전임교원 초빙", "26.12.21~26.12.29", today=today)
    check(b["priority"] and b["fit"], "비전임교원 → 적합(fit/priority)")
    check(b["score"] == 66, f"비전임교원 점수 66 (실제 {b['score']})")
    check(b["d_day"] == 2 and b["status"] == "open", f"명지대 비전임 D-2 open (실제 D{b['d_day']} {b['status']})")

    c = classifier.analyze_posting(
        "경희대학교 국제캠퍼스 컴퓨터공학부 Worlds & Robotics 연구실 연구원/학술연구교수 모집",
        "채용시까지", today=today)
    check(c["fit"] and not c["priority"], "학술연구교수+컴퓨터 → 적합(연구·강의, 우선 아님)")
    check(c["score"] == 62, f"학술연구교수(컴퓨터) 점수 62 (실제 {c['score']})")
    check("컴퓨터" in c["synergy"], "전공 시너지 '컴퓨터' 매칭")
    check(c["status"] == "open" and c["deadline"] is None, "채용시까지 → deadline None, open")

    d = classifier.analyze_posting("강남대학교 2026학년도 2학기 강사 초빙", "26.07.09~26.07.10", today=today)
    check(not d["fit"], "강사 단독 → 적합 아님")
    check(d["score"] == 38, f"강사 단독 점수 38 (실제 {d['score']})")

    e = classifier.analyze_posting("성균관대학교 전자전기공학부 전임교원 초빙", "26.10.29~26.11.10", today=today)
    check(not e["fit"] and e["track"] == "tenure", "일반 전임 → 비교군(적합 아님)")
    check(e["score"] == 40, f"전임교원+전자 점수 40 (실제 {e['score']})")
    check(e["badge"] == "일반 전임 · 경쟁 높음", "일반 전임 배지 문구")

    f = classifier.analyze_posting("경기대학교 교수학습개발센터 전문연구원 모집", "26.12.21~27.01.10", today=today)
    check(f["track"] == "staff" and not f["fit"], "전문연구원 → 비교수 직군(적합 아님)")

    g = classifier.analyze_posting("", "26.01.01~26.01.10", today=today)
    check(g["track"] == "other" and g["score"] == 0 and not g["fit"], "제목 미수집 → 판별 불가")


def test_period_parsing():
    print("\n── 3. 모집기간 → 마감일 파싱 (parse_period / analyze_posting) ──")
    p = classifier.parse_period("26.12.21~26.12.29")
    check(p["start"] == "2026-12-21" and p["deadline"] == "2026-12-29", "26.12.21~26.12.29 → 2026-12-21 / 2026-12-29")
    p = classifier.parse_period("26.12.18~27.01.07")
    check(p["start"] == "2026-12-18" and p["deadline"] == "2027-01-07", "연도 경계 26.12.18~27.01.07 해석")
    p = classifier.parse_period("26.12.18~내일마감", detected_at="2026-12-27T11:21:58+09:00")
    check(p["deadline"] == "2026-12-28" and p["deadline_note"] == "내일마감", "내일마감 → 마지막 감지일(KST)+1일")
    p = classifier.parse_period("26.12.02~오늘마감", detected_at="2026-12-02T01:00:00Z")
    check(p["deadline"] == "2026-12-02", "오늘마감 → 마지막 감지일(KST) 당일")
    p = classifier.parse_period("채용시까지")
    check(p["deadline"] is None and p["deadline_note"] == "채용시까지", "채용시까지 → 마감일 없음 + note")
    p = classifier.parse_period("(모집기간 정보 없음)")
    check(p["deadline"] is None and p["deadline_note"] == "모집기간 미상", "모집기간 미상 처리")

    a = classifier.analyze_posting("수원과학대학교 2027학년도 1학기 교수 초빙", "26.12.28~27.01.07", today="2026-12-27")
    check(a["d_day"] == 11 and a["status"] == "upcoming", f"시작 전 공고 → upcoming, D-11 (실제 D{a['d_day']} {a['status']})")
    b = classifier.analyze_posting("아주대학교 2027학년도 1학기 전임교원 초빙", "26.09.02~26.09.10", today="2026-12-27")
    check(b["d_day"] == -108 and b["status"] == "closed", f"지난 공고 → closed (실제 D{b['d_day']} {b['status']})")


# ---------------------------------------------------------
# 2. postings (Issue 파서/병합)
# ---------------------------------------------------------
SAMPLE_BODY = """[Hibrain 임용 알리미] 지정 키워드 신규 감지 결과

- 깃허브 액션 IP주소: 1.2.3.4
- 🎯 이 중 56세 박사 적합 1건(산학·비전임) — 적합 공고를 맨 위로 우선 정렬

■ 키워드: 호서대학교 (모집기간: 26.12.21~26.12.29)
  - 관련 링크 1: 🎯[산학·비전임 추천] [호서대학교 산학협력중점교수 채용] https://m.hibrain.net/recruitment/recruits/9990001?pagekey=9990001
  - 관련 링크 2: [호서대학교 2027학년도 1학기 전임교원 초빙] https://m.hibrain.net/recruitment/recruits/9990002?pagekey=9990002

■ 키워드: 아주대학교 (모집기간: 26.12.18~내일마감)
  - 관련 링크 1: https://m.hibrain.net/recruitment/recruits/9990003?listType=RECOMM

-----
📊 56세 박사 적합도 대시보드: https://leemgs.github.io/hibrain-prof-notifier/
GitHub Repo Address:
https://github.com/leemgs/hibrain-prof-notifier/
"""


def test_issue_parser():
    print("\n── 4. 알림 Issue 파서 (parse_issue_body) ──")
    recs = postings.parse_issue_body(SAMPLE_BODY)
    check(len(recs) == 3, f"공고 3건 추출 (실제 {len(recs)})")
    check(recs[0]["id"] == "9990001" and recs[0]["university"] == "호서대학교", "채용 고유번호/대학 추출")
    check(recs[0]["title"] == "호서대학교 산학협력중점교수 채용", f"배지 대괄호를 제외한 제목만 추출 (실제 {recs[0]['title']!r})")
    check(recs[0]["period"] == "26.12.21~26.12.29", "모집기간 추출")
    check(recs[1]["title"] == "호서대학교 2027학년도 1학기 전임교원 초빙", "두 번째 링크 제목 추출")
    check(recs[2]["title"] == "" and recs[2]["university"] == "아주대학교", "제목 없는 과거 형식 → title ''")
    check(all("hibrain-prof-notifier" not in r["url"] for r in recs), "푸터의 대시보드/저장소 URL은 공고로 오인하지 않음")

    check(postings.is_notification_issue("[Hibrain] 임용 공지 알리미 (최대 2개 링크, Self-hosted)"), "알림 Issue 판별 True")
    check(not postings.is_notification_issue("[Hibrain] 임용 공지 알리미 (서버측 IP차단으로 정보수집 실패)"), "IP차단 Issue는 제외")
    check(not postings.is_notification_issue("[Hibrain] 이메일 전송 실패 — SMTP 발송 오류 자동 보고"), "이메일 실패 Issue는 제외")


def test_merge_and_stats():
    print("\n── 5. 아카이브 병합·중복 제거 (merge_into / record_matches / sync_issues) ──")
    store = postings.empty_store()
    issues = [
        {"number": 1, "title": "[Hibrain] 임용 공지 알리미 (최대 2개 링크, Self-hosted)",
         "body": SAMPLE_BODY, "created_at": "2026-12-27T02:00:00Z"},
        {"number": 2, "title": "[Hibrain] 임용 공지 알리미 (서버측 IP차단으로 정보수집 실패)",
         "body": "차단", "created_at": "2026-12-26T02:00:00Z"},
    ]
    stats = postings.sync_issues(issues, store)
    check(len(store["postings"]) == 3, f"고유 공고 3건 (실제 {len(store['postings'])})")
    check(stats["added"] == 3 and stats["issues"] == 1, f"Issue 1건만 집계 (실제 {stats})")
    r1 = next(p for p in store["postings"] if p["id"] == "9990001")
    check(r1["first_seen"] == "2026-12-27T11:00:00+09:00", f"UTC → KST 변환 (실제 {r1['first_seen']})")

    # 같은 공고가 다음 날 다시 감지되면: 기존 1건 유지 + 모집기간/제목/최근 감지 갱신
    body2 = SAMPLE_BODY.replace("26.12.21~26.12.29", "26.12.21~26.12.30")
    issues2 = [{"number": 3, "title": "[Hibrain] 임용 공지 알리미 (최대 2개 링크, Self-hosted)",
                "body": body2, "created_at": "2026-12-28T02:00:00Z"}]
    stats2 = postings.sync_issues(issues2, store)
    check(len(store["postings"]) == 3, "중복 공고는 추가되지 않음")
    r1 = next(p for p in store["postings"] if p["id"] == "9990001")
    check(r1["period"] == "26.12.21~26.12.30", "최신 감지의 모집기간으로 갱신")
    check(r1["first_seen"] == "2026-12-27T11:00:00+09:00" and r1["last_seen"] == "2026-12-28T11:00:00+09:00",
          "first_seen 유지 · last_seen 갱신")
    check(stats2["added"] == 0 and stats2["updated"] == 3, f"신규 0 · 갱신 3 (실제 {stats2})")

    # main.py matches 기록 (신규 1건)
    st = postings.record_matches(store, {"호서대학교": [
        ("https://m.hibrain.net/recruitment/recruits/9990009?listType=RECOMM", "26.12.28~27.01.05", "호서대학교 2027 비전임교원 초빙")
    ]}, now_iso="2026-12-29T08:00:00+09:00")
    check(st["added"] == 1 and len(store["postings"]) == 4, f"record_matches 신규 기록 (실제 {st})")


# ---------------------------------------------------------
# 3. build_dashboard
# ---------------------------------------------------------
def _fixture_store():
    store = postings.empty_store()
    issues = [
        {"number": 1, "title": "[Hibrain] 임용 공지 알리미 (최대 2개 링크, Self-hosted)",
         "body": SAMPLE_BODY, "created_at": "2026-12-27T02:00:00Z"},
    ]
    postings.sync_issues(issues, store)
    # main.py 가 새로 감지한 비전임 공고 1건 (record_matches 경로)
    postings.record_matches(store, {"명지대학교": [
        ("https://m.hibrain.net/recruitment/recruits/9990004?listType=RECOMM",
         "26.12.25~26.12.31", "명지대학교 2027학년도 1학기 비전임교원 초빙")
    ]}, now_iso="2026-12-27T11:00:00+09:00")
    # 제목 없는 과거 공고 1건(구 형식 Issue와 같은 형태 — 판별 불가)
    store["postings"].append({
        "id": "8880000", "university": "경희대학교", "title": "",
        "url": "https://m.hibrain.net/recruitment/recruits/8880000",
        "period": "25.12.09~25.12.19",
        "first_seen": "2025-12-10T09:45:11+09:00", "last_seen": "2025-12-10T09:45:11+09:00",
    })
    return store


def test_dashboard_data():
    print("\n── 6. 대시보드 데이터 생성 (build_dashboard_data) ──")
    store = _fixture_store()
    now = datetime(2026, 12, 27, 12, 0, tzinfo=KST)
    data = build_dashboard.build_dashboard_data(store, now=now)
    k = data["kpis"]
    check(k["total_postings"] == 5, f"전체 5건 (실제 {k['total_postings']})")
    check(k["classified_postings"] == 3 and k["unclassified_postings"] == 2, "판별 가능 3 / 판별 불가 2")
    check(k["fit_postings"] == 2 and k["priority_postings"] == 2, f"적합 2 · 산학·비전임 2 (실제 {k['fit_postings']}/{k['priority_postings']})")
    check(abs(k["fit_ratio"] - round(2 / 3, 4)) < 1e-9, f"적합 비율 = 적합/판별가능 = {k['fit_ratio']}")
    check(k["closing_soon_7d"] == 4, f"마감 임박 D-7 4건 (실제 {k['closing_soon_7d']})")
    check(k["universities"] == 4, f"대학 4곳 (실제 {k['universities']})")

    charts = data["charts"]
    check(sum(t["count"] for t in charts["tracks"]) == 5, "트랙 분포 합 = 전체 5건")
    track_map = {t["key"]: t["count"] for t in charts["tracks"]}
    check(track_map["industry"] == 1 and track_map["non_tenure"] == 1 and track_map["tenure"] == 1 and track_map["other"] == 2,
          f"트랙별 산학1/비전임1/전임1/판별불가2 (실제 {track_map})")
    check(len(charts["deadline_buckets"]) == 8, "마감 구간 8개")
    check(sum(b["total"] for b in charts["deadline_buckets"]) == 5, "마감 구간 합 = 전체 5건")
    check(sum(h["count"] for h in charts["score_histogram"]) == 3, "적합도 히스토그램 합 = 판별 가능 3건")
    check(len(charts["top_universities"]) == 4, "상위 대학 4곳")
    check(data["rules"]["scoring"]["fit_score_threshold"] == 50, "규칙 문서에 점수 기준 포함")

    first = data["postings"][0]
    check(first["fit"] and first["priority"] and first["status"] == "open",
          f"정렬 첫 번째 = 모집 중 우선 적합 (실제 {first['university']} {first['title']} {first['status']})")
    check(data["source"]["dashboard_url"] == "https://leemgs.github.io/hibrain-prof-notifier/", "대시보드 URL 메타")


# ---------------------------------------------------------
# 4. main.py 이메일 렌더
# ---------------------------------------------------------
def _email_matches():
    return {
        "아주대학교": [
            ("https://m.hibrain.net/recruitment/recruits/111", "26.12.20~26.12.31",
             "아주대학교 2027학년도 1학기 전임교원 초빙"),
            ("https://m.hibrain.net/recruitment/recruits/112", "26.12.20~26.12.31",
             "아주대학교 첨단바이오융합대학 산학협력교수 모집"),
        ],
        "명지대학교": [
            ("https://m.hibrain.net/recruitment/recruits/221", "26.12.21~26.12.29",
             "명지대학교 2027학년도 1학기 비전임교원 초빙"),
        ],
        "성균관대학교": [
            ("https://m.hibrain.net/recruitment/recruits/331", "26.12.20~26.12.31",
             "성균관대학교 전자전기공학부 전임교원 초빙"),
        ],
    }


def test_email_render():
    print("\n── 7. 이메일 HTML/평문 렌더 (build_email_html / build_email_body) ──")
    matches = _email_matches()
    html = main.build_email_html(matches, ip="59.12.126.245")
    body = main.build_email_body(matches, ip="59.12.126.245")

    check("이 중 56세 박사 적합 2건(산학·비전임)" in html, "상단 배너: '이 중 56세 박사 적합 2건(산학·비전임)'")
    check("🎯 산학·비전임 추천" in html, "산학·비전임 공고 배지 표시")
    check("⭐ 56세 박사 적합" in html, "비전임 공고 배지 표시")
    check("적합도 " in html and "점" in html, "적합도 점수 표시")
    check("일반 전임 · 경쟁 높음" in html, "일반 전임 비교군 배지 표시")
    check("https://leemgs.github.io/hibrain-prof-notifier/" in html, "HTML 하단 대시보드 링크")
    check("56세 박사 적합도 대시보드 바로가기" in html, "HTML 대시보드 버튼 문구")

    # 대학 카드 우선 정렬: 명지대(비전임) → 아주대(산학협력 포함) → 성균관대(전임만)
    i_myong = html.index("🎓 명지대학교")
    i_aju = html.index("🎓 아주대학교")
    i_skk = html.index("🎓 성균관대학교")
    # 적합도 최고(아주대 산학협력 78점) → 비전임(66점) → 전임만 있는 대학(비교군) 순
    check(i_aju < i_myong < i_skk, "대학 카드가 적합 보유 대학 우선(점수 높은 순)으로 재정렬")
    # 같은 카드 안에서도 산학협력(우선) 행이 전임 행보다 위
    i_ia = html.index("아주대학교 첨단바이오융합대학 산학협력교수 모집")
    i_tenure = html.index("아주대학교 2027학년도 1학기 전임교원 초빙")
    check(i_ia < i_tenure, "대학 카드 내부: 산학협력 공고가 일반 전임보다 위")

    # 평문 본문
    check("이 중 56세 박사 적합 2건(산학·비전임)" in body, "평문 요약 줄")
    check("🎯[산학·비전임 추천]" in body and "⭐[56세 박사 적합]" in body, "평문 배지 태그")
    check("56세 박사 적합도 대시보드: https://leemgs.github.io/hibrain-prof-notifier/" in body, "평문 대시보드 링크")
    check(body.index("■ 키워드: 명지대학교") < body.index("■ 키워드: 성균관대학교"), "평문 대학 순서 우선 정렬")
    check("🤝[산학]" not in body, "구 평문 산학 태그 잔재 없음(새 배지로 대체)")

    # weekly_summary 파서 호환
    parsed = weekly_summary.get_hiring_data_from_body(body)
    univs = {p["university"] for p in parsed}
    check(univs == {"아주대학교", "명지대학교", "성균관대학교"}, f"weekly_summary 파싱 대학 일치 (실제 {sorted(univs)})")
    total_links = sum(len(p["links"]) for p in parsed)
    check(total_links == 4, f"weekly_summary 파싱 링크 4건 (실제 {total_links})")
    check(all(p["period"] for p in parsed), "weekly_summary 모집기간 파싱")

    # 적합 공고가 없을 때
    only_tenure = {"성균관대학교": [("https://m.hibrain.net/recruitment/recruits/331", "26.12.20~26.12.31",
                                    "성균관대학교 전자전기공학부 전임교원 초빙")]}
    html2 = main.build_email_html(only_tenure, ip="1.1.1.1")
    check("이 중 56세 박사 적합 공고 없음" in html2, "적합 0건 배너 문구")
    check("🎯 56세 박사 적합 " not in html2, "적합 0건이면 카드 적합 배지 없음")

    # HTML 이스케이프
    evil = {"테스트대학교": [("https://m.hibrain.net/recruitment/recruits/999", "26.12.20~26.12.31",
                            "테스트대학교 <img src=x onerror=alert(1)> 비전임교원 초빙")]}
    html3 = main.build_email_html(evil, ip="1.1.1.1")
    check("<img src=x" not in html3 and "&lt;img src=x" in html3, "제목 HTML 이스케이프")


# ---------------------------------------------------------
# 5. main.update_dashboard_data (자동 갱신 연결)
# ---------------------------------------------------------
def test_update_dashboard_data():
    print("\n── 8. 수집 시 대시보드 자동 갱신 (main.update_dashboard_data) ──")
    tmp = tempfile.mkdtemp(prefix="hibrain-dash-test-")
    real_file = main.__file__
    try:
        os.makedirs(os.path.join(tmp, "data"), exist_ok=True)
        os.makedirs(os.path.join(tmp, "docs"), exist_ok=True)
        main.__file__ = os.path.join(tmp, "main.py")
        stats = main.update_dashboard_data(_email_matches())
        store_path = os.path.join(tmp, "data", "postings.json")
        out_path = os.path.join(tmp, "docs", "data.json")
        check(os.path.exists(store_path) and os.path.exists(out_path), "data/postings.json · docs/data.json 생성")
        store = json.load(open(store_path, encoding="utf-8"))
        data = json.load(open(out_path, encoding="utf-8"))
        check(len(store["postings"]) == 4 and stats["added"] == 4, f"신규 4건 기록 (실제 {len(store['postings'])})")
        check(data["kpis"]["total_postings"] == 4 and data["kpis"]["fit_postings"] == 2,
              f"대시보드 KPI 반영: 전체 4 · 적합 2 (실제 {data['kpis']['total_postings']}/{data['kpis']['fit_postings']})")
        # 같은 매치를 다시 기록해도 중복이 늘지 않는다
        stats2 = main.update_dashboard_data(_email_matches())
        store2 = json.load(open(store_path, encoding="utf-8"))
        check(len(store2["postings"]) == 4 and stats2["added"] == 0, "재실행 시 중복 없음(멱등)")
    finally:
        main.__file__ = real_file
        shutil.rmtree(tmp, ignore_errors=True)


def test_weekly_summary_dashboard_hook():
    print("\n── 9. 주간 요약 스크립트 대시보드 갱신 훅 (weekly_summary.update_dashboard) ──")
    tmp = tempfile.mkdtemp(prefix="hibrain-weekly-test-")
    real_file = weekly_summary.__file__
    real_fetch = postings.fetch_all_issues
    try:
        os.makedirs(os.path.join(tmp, "data"), exist_ok=True)
        os.makedirs(os.path.join(tmp, "docs"), exist_ok=True)
        weekly_summary.__file__ = os.path.join(tmp, "weekly_summary.py")
        issues = [{"number": 1, "title": "[Hibrain] 임용 공지 알리미 (최대 2개 링크, Self-hosted)",
                   "body": SAMPLE_BODY, "created_at": "2026-12-27T02:00:00Z"}]

        def _offline(*a, **k):
            raise RuntimeError("offline")
        postings.fetch_all_issues = _offline

        data = weekly_summary.update_dashboard(issues, "leemgs/hibrain-prof-notifier", None)
        store_path = os.path.join(tmp, "data", "postings.json")
        out_path = os.path.join(tmp, "docs", "data.json")
        check(os.path.exists(store_path) and os.path.exists(out_path), "Issue → data/postings.json · docs/data.json 생성")
        check(data is not None and data["kpis"]["total_postings"] == 3,
              f"KPI 반영: 전체 3건 (실제 {data['kpis']['total_postings'] if data else None})")
        check(data is not None and data["kpis"]["industry_postings"] == 1,
              "산학협력중점교수 1건 반영")

        old_env = os.environ.pop("GITHUB_ACTIONS", None)
        try:
            check(weekly_summary.auto_commit_from_actions() is False, "로컬 실행(GITHUB_ACTIONS 아님)에서는 자동 커밋 안 함")
        finally:
            if old_env is not None:
                os.environ["GITHUB_ACTIONS"] = old_env
    finally:
        weekly_summary.__file__ = real_file
        postings.fetch_all_issues = real_fetch
        shutil.rmtree(tmp, ignore_errors=True)


def test_auto_commit_in_actions_env():
    print("\n── 10. GitHub Actions 환경 자동 커밋·푸시 (weekly_summary.auto_commit_from_actions) ──")
    tmp = tempfile.mkdtemp(prefix="hibrain-git-test-")
    real_file = weekly_summary.__file__
    old_env = os.environ.get("GITHUB_ACTIONS")
    try:
        bare = os.path.join(tmp, "remote.git")
        work = os.path.join(tmp, "work")
        subprocess.run(["git", "init", "--bare", "-q", bare], check=True, capture_output=True)
        subprocess.run(["git", "-C", bare, "symbolic-ref", "HEAD", "refs/heads/main"], check=True, capture_output=True)
        subprocess.run(["git", "clone", "-q", bare, work], check=True, capture_output=True)
        ident = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]
        for rel, content in [("data/university_hiring_status.json", '{"v":1}'),
                             ("data/postings.json", '{"postings":[]}'),
                             ("docs/data.json", '{"kpis":{}}')]:
            fp = os.path.join(work, rel)
            os.makedirs(os.path.dirname(fp), exist_ok=True)
            with open(fp, "w", encoding="utf-8") as f:
                f.write(content + "\n")
        subprocess.run(["git", "-C", work, "add", "-A"], check=True)
        subprocess.run(["git", "-C", work, *ident, "commit", "-q", "-m", "init"], check=True, capture_output=True)
        subprocess.run(["git", "-C", work, "push", "-q", "origin", "main"], check=True, capture_output=True)

        # 세 파일이 모두 바뀐 상황을 만든다
        for rel in ["data/university_hiring_status.json", "data/postings.json", "docs/data.json"]:
            with open(os.path.join(work, rel), "a", encoding="utf-8") as f:
                f.write("// updated\n")

        weekly_summary.__file__ = os.path.join(work, "weekly_summary.py")
        os.environ["GITHUB_ACTIONS"] = "true"
        ok = weekly_summary.auto_commit_from_actions()
        check(ok is True, "GITHUB_ACTIONS=true → 자동 커밋·푸시 성공")

        log_out = subprocess.run(["git", "--git-dir", bare, "log", "-1", "--name-only", "--format=%s"],
                                 capture_output=True, text=True).stdout
        check("Update weekly hiring status and dashboard" in log_out, "커밋 메시지 기록")
        for rel in ["data/university_hiring_status.json", "data/postings.json", "docs/data.json"]:
            check(rel in log_out, f"원격 저장소 커밋에 {rel} 포함")
        status = subprocess.run(["git", "-C", work, "status", "--porcelain"], capture_output=True, text=True).stdout.strip()
        check(status == "", f"커밋 후 작업 트리 깨끗 (실제 {status!r})")
        # 워크플로우의 기존 커밋 단계처럼 다시 add 해도 변동이 없어야 한다
        subprocess.run(["git", "-C", work, "add", "data/university_hiring_status.json"], check=True)
        diff_rc = subprocess.run(["git", "-C", work, "diff", "--cached", "--quiet"], capture_output=True).returncode
        check(diff_rc == 0, "이어지는 워크플로우 커밋 단계는 '변경 없음'으로 자연히 건너뜀")
    finally:
        weekly_summary.__file__ = real_file
        if old_env is None:
            os.environ.pop("GITHUB_ACTIONS", None)
        else:
            os.environ["GITHUB_ACTIONS"] = old_env
        shutil.rmtree(tmp, ignore_errors=True)


def main_runner() -> int:
    test_track_classification()
    test_scoring_and_fit()
    test_period_parsing()
    test_issue_parser()
    test_merge_and_stats()
    test_dashboard_data()
    test_email_render()
    test_update_dashboard_data()
    test_weekly_summary_dashboard_hook()
    test_auto_commit_in_actions_env()
    print()
    if FAILURES:
        print(f"❌ {len(FAILURES)}/{CHECKS}개 검증 실패:")
        for f in FAILURES:
            print("   -", f)
        return 1
    print(f"✅ 전체 {CHECKS}개 검증 통과 — 분류기·대시보드 데이터·이메일 렌더·자동 갱신 확인")
    return 0


if __name__ == "__main__":
    sys.exit(main_runner())
