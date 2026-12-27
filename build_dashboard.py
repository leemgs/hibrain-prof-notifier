#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""수집 공고 아카이브(data/postings.json) → GitHub Pages 대시보드 데이터(docs/data.json).

* docs/index.html 은 이 파일이 만든 docs/data.json 만 읽어서 화면을 그린다.
* 숫자는 전부 실제 수집 데이터(알림 Issue 아카이브 + main.py 실시간 수집)에서만 나온다.
  가짜/샘플 값은 없다.
* 트랙·점수·마감일·D-day 는 저장된 원본(제목·모집기간·감지시각)에서 classifier.py 로
  매번 다시 계산하므로, 규칙이 바뀌면 과거 공고에도 자동 반영된다.

사용법:
    python build_dashboard.py                 # data/postings.json → docs/data.json
    python build_dashboard.py --sync-issues   # GitHub Issue 아카이브를 먼저 동기화한 뒤 생성
    python build_dashboard.py --store data/postings.json --out docs/data.json --now 2026-12-27T12:00:00+09:00
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone

import classifier
import postings as postings_mod

KST = timezone(timedelta(hours=9))

REPO = "leemgs/hibrain-prof-notifier"
REPO_URL = f"https://github.com/{REPO}"
DASHBOARD_URL = "https://leemgs.github.io/hibrain-prof-notifier/"

DEFAULT_STORE_PATH = os.path.join("data", "postings.json")
DEFAULT_OUT_PATH = os.path.join("docs", "data.json")
DATA_SCHEMA_VERSION = 1

DEADLINE_BUCKETS = [
    ("closed", "마감 지남"),
    ("d0_3", "D-3 이내"),
    ("d4_7", "D-4 ~ D-7"),
    ("d8_14", "D-8 ~ D-14"),
    ("d15_30", "D-15 ~ D-30"),
    ("d31_plus", "D-31 이상"),
    ("rolling", "상시·채용시까지"),
    ("unknown", "마감일 미상"),
]

SCORE_BINS = [
    ("0–19", 0, 19), ("20–39", 20, 39), ("40–49", 40, 49), ("50–59", 50, 59),
    ("60–69", 60, 69), ("70–79", 70, 79), ("80–89", 80, 89), ("90–100", 90, 100),
]


def _today_from(now) -> date:
    if now is None:
        return datetime.now(KST).date()
    if isinstance(now, datetime):
        dt = now if now.tzinfo else now.replace(tzinfo=KST)
        return dt.astimezone(KST).date()
    if isinstance(now, date):
        return now
    return classifier.kst_date_of(str(now)) or datetime.now(KST).date()


def enrich_posting(p: dict, today: date) -> dict:
    """아카이브 레코드 1건 → 대시보드용 공고 1건(분류·점수·마감 계산 포함)."""
    title = p.get("title") or ""
    period = p.get("period") or ""
    # 모집기간 문자열은 마지막 감지 시점(last_seen)에 읽어낸 값이다.
    detected_at = p.get("last_seen") or p.get("first_seen")
    info = classifier.analyze_posting(title, period, detected_at=detected_at, today=today)
    out = {
        "id": str(p.get("id") or ""),
        "university": p.get("university") or "",
        "title": title,
        "url": p.get("url") or "",
        "period": period,
        "first_seen": p.get("first_seen"),
        "last_seen": p.get("last_seen"),
    }
    out.update(info)
    return out


def _deadline_bucket(p: dict) -> str:
    if p["deadline"]:
        d = p["d_day"]
        if d is None:
            return "unknown"
        if d < 0:
            return "closed"
        if d <= 3:
            return "d0_3"
        if d <= 7:
            return "d4_7"
        if d <= 14:
            return "d8_14"
        if d <= 30:
            return "d15_30"
        return "d31_plus"
    note = p.get("deadline_note") or ""
    if note in ("채용시까지", "상시"):
        return "rolling"
    return "unknown"


def build_dashboard_data(store: dict, now=None) -> dict:
    """아카이브 store → 대시보드 데이터(dict)."""
    today = _today_from(now)
    generated_at = (now.astimezone(KST).isoformat(timespec="seconds")
                    if isinstance(now, datetime) else
                    (now if isinstance(now, str) else datetime.now(KST).isoformat(timespec="seconds")))

    raw_postings = [p for p in (store.get("postings") or []) if p.get("id") or p.get("url")]
    enriched = [enrich_posting(p, today) for p in raw_postings]

    # 목록 정렬: 모집 중/예정 → 적합 → 우선(산학·비전임) → 점수 높은 순 → 마감 임박 순
    status_rank = {"open": 0, "upcoming": 1, "unknown": 2, "closed": 3}

    def sort_key(p):
        if p["deadline"] and p["d_day"] is not None and p["d_day"] >= 0:
            dd = p["d_day"]
        else:
            dd = 9999
        return (
            status_rank.get(p["status"], 5),
            0 if p["fit"] else 1,
            0 if p["priority"] else 1,
            -p["score"],
            dd,
            p["first_seen"] or "",
        )
    enriched.sort(key=sort_key)

    total = len(enriched)
    classified = [p for p in enriched if p["track"] != "other"]
    fit = [p for p in classified if p["fit"]]
    priority = [p for p in classified if p["priority"]]
    industry = [p for p in classified if p["track"] == "industry"]
    non_tenure = [p for p in classified if p["track"] == "non_tenure"]
    research_fit = [p for p in classified if p["track"] == "research" and p["fit"]]
    tenure = [p for p in classified if p["track"] == "tenure"]
    staff = [p for p in classified if p["track"] == "staff"]

    closing7 = [p for p in enriched if p["deadline"] and p["d_day"] is not None and 0 <= p["d_day"] <= 7]
    closing7_fit = [p for p in closing7 if p["fit"]]
    open_now = [p for p in enriched if p["status"] == "open"]
    open_fit = [p for p in open_now if p["fit"]]
    upcoming = [p for p in enriched if p["status"] == "upcoming"]

    universities = sorted({p["university"] for p in enriched if p["university"]})
    universities_fit = sorted({p["university"] for p in fit if p["university"]})

    kpis = {
        "total_postings": total,
        "classified_postings": len(classified),
        "unclassified_postings": total - len(classified),
        "fit_postings": len(fit),
        "fit_ratio": round(len(fit) / len(classified), 4) if classified else 0.0,
        "fit_ratio_of_all": round(len(fit) / total, 4) if total else 0.0,
        "priority_postings": len(priority),
        "industry_postings": len(industry),
        "non_tenure_postings": len(non_tenure),
        "research_fit_postings": len(research_fit),
        "tenure_postings": len(tenure),
        "staff_postings": len(staff),
        "open_postings": len(open_now),
        "open_fit_postings": len(open_fit),
        "upcoming_postings": len(upcoming),
        "closing_soon_7d": len(closing7),
        "closing_soon_7d_fit": len(closing7_fit),
        "universities": len(universities),
        "universities_with_fit": len(universities_fit),
    }

    # ① 트랙별 분포
    tracks = []
    for key in classifier.TRACK_ORDER:
        rows = [p for p in enriched if p["track"] == key]
        tracks.append({
            "key": key,
            "label": classifier.TRACK_LABELS[key],
            "count": len(rows),
            "fit": sum(1 for p in rows if p["fit"]),
            "priority": sum(1 for p in rows if p["priority"]),
        })

    # ② 마감 일정 분포
    buckets = {k: {"key": k, "label": label, "total": 0, "fit": 0} for k, label in DEADLINE_BUCKETS}
    for p in enriched:
        b = buckets[_deadline_bucket(p)]
        b["total"] += 1
        if p["fit"]:
            b["fit"] += 1
    deadline_buckets = [buckets[k] for k, _ in DEADLINE_BUCKETS]

    # ③ 상위 대학 (공고 수 상위 12곳, 적합/기타 구분)
    by_univ: dict[str, dict] = {}
    for p in enriched:
        u = p["university"] or "(미상)"
        rec = by_univ.setdefault(u, {"university": u, "total": 0, "fit": 0, "priority": 0,
                                     "open_fit": 0})
        rec["total"] += 1
        if p["fit"]:
            rec["fit"] += 1
        if p["priority"]:
            rec["priority"] += 1
        if p["fit"] and p["status"] in ("open", "upcoming"):
            rec["open_fit"] += 1
    top_universities = sorted(by_univ.values(), key=lambda r: (-r["total"], -r["fit"], r["university"]))[:12]
    for r in top_universities:
        r["other"] = r["total"] - r["fit"]

    # ④-a 적합도 분포(판별 가능 공고만)
    score_histogram = []
    for label, lo, hi in SCORE_BINS:
        count = sum(1 for p in classified if lo <= p["score"] <= hi)
        score_histogram.append({"label": label, "count": count})

    # ④-b 전공 키워드 히트
    synergy_counts = {name: 0 for name, _ in classifier.SYNERGY_PATTERNS}
    for p in enriched:
        for s in p["synergy"]:
            if s in synergy_counts:
                synergy_counts[s] += 1
    synergy_hits = [{"term": k, "count": v} for k, v in
                    sorted(synergy_counts.items(), key=lambda kv: (-kv[1], kv[0]))]

    data = {
        "schema_version": DATA_SCHEMA_VERSION,
        "generated_at": generated_at,
        "generated_date": today.isoformat(),
        "source": {
            "repo": REPO,
            "repo_url": REPO_URL,
            "dashboard_url": DASHBOARD_URL,
            "archive": "data/postings.json",
            "archive_updated_at": store.get("updated_at"),
            "periods_note": "전체 기간에 걸쳐 수집된 고유 공고(하이브레인 채용번호 중복 제거) 기준",
        },
        "rules": classifier.rules_document(),
        "kpis": kpis,
        "charts": {
            "tracks": tracks,
            "deadline_buckets": deadline_buckets,
            "top_universities": top_universities,
            "score_histogram": score_histogram,
            "synergy_hits": synergy_hits,
        },
        "postings": enriched,
    }
    return data


def write_json_atomic(data: dict, out_path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".data-", suffix=".json",
                                    dir=os.path.dirname(os.path.abspath(out_path)))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
            f.write("\n")
        os.replace(tmp_path, out_path)
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


def build_and_write(store_path: str = DEFAULT_STORE_PATH,
                    out_path: str = DEFAULT_OUT_PATH,
                    now=None) -> dict:
    """data/postings.json → docs/data.json 생성. 생성된 데이터 dict 를 돌려준다."""
    store = postings_mod.load_store(store_path)
    data = build_dashboard_data(store, now=now)
    write_json_atomic(data, out_path)
    return data


def _main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="하이브레인 임용 알리미 대시보드 데이터 생성")
    parser.add_argument("--store", default=DEFAULT_STORE_PATH)
    parser.add_argument("--out", default=DEFAULT_OUT_PATH)
    parser.add_argument("--sync-issues", action="store_true",
                        help="GitHub Issue 아카이브를 먼저 data/postings.json 으로 동기화")
    parser.add_argument("--now", default=None, help="생성 기준 시각(ISO, 테스트/재현용)")
    args = parser.parse_args(argv[1:])

    if args.sync_issues:
        store = postings_mod.load_store(args.store)
        before = len(store["postings"])
        stats = postings_mod.sync_from_github(store)
        postings_mod.save_store(store, args.store)
        print(f"[dashboard] Issue 동기화: {stats['issues']}건 → 공고 {before} → {len(store['postings'])}건 "
              f"(신규 {stats['added']}, 갱신 {stats['updated']})")

    data = build_and_write(args.store, args.out, now=args.now)
    k = data["kpis"]
    print(f"[dashboard] 생성 완료: {args.out} — 전체 {k['total_postings']}건 / 판별가능 {k['classified_postings']}건 / "
          f"56세 박사 적합 {k['fit_postings']}건({k['fit_ratio']*100:.1f}%) / 산학·비전임 {k['priority_postings']}건 / "
          f"마감 임박(D-7) {k['closing_soon_7d']}건 / 대학 {k['universities']}곳")
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv))
