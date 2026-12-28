#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""수집 공고 아카이브(data/postings.json) 관리.

역할
----
* main.py 가 새로 감지한 공고를 아카이브에 기록(신규 추가/기존 갱신)
* GitHub Issue(알림 이력)를 파싱해 과거 수집분을 아카이브로 복원/동기화
* 동일 공고는 하이브레인 채용 고유번호(/recruits/{id})로 중복을 제거한다.

아카이브 레코드 스키마
----------------------
{
  "id": "3609902",             # 하이브레인 채용 고유번호(중복 판별 키)
  "university": "명지대학교",   # keywords.txt 키워드(대학명)
  "title": "명지대학교 ... 초빙", # 공고 제목(수집 못한 과거분은 "")
  "url": "https://m.hibrain.net/recruitment/recruits/3609902?...",
  "period": "26.12.21~26.12.29", # 최근 감지 시점의 모집기간 문자열
  "first_seen": "2026-12-25T11:56:33+09:00",
  "last_seen":  "2026-12-27T11:21:58+09:00",
  "issue": 381                  # 마지막으로 기록한 알림 Issue 번호(선택)
}

파생 필드(트랙·점수·마감일·D-day)는 저장하지 않고 build_dashboard.py 가
매번 classifier.py 로 계산한다(규칙이 바뀌면 과거 데이터에도 자동 반영).
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import urllib.request
import urllib.error
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
SCHEMA_VERSION = 1
DEFAULT_STORE_PATH = os.path.join("data", "postings.json")
DEFAULT_REPO = "leemgs/hibrain-prof-notifier"


# ---------------------------------------------------------
# 시간/경로 헬퍼
# ---------------------------------------------------------
def now_kst_iso() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


def to_kst_iso(value) -> str:
    """'2026-12-27T02:21:58Z' 같은 GitHub API 시각 → KST ISO 문자열."""
    if not value:
        return now_kst_iso()
    if isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    return dt.astimezone(KST).isoformat(timespec="seconds")


def recruit_key(url: str) -> str:
    """공고 URL 에서 채용 고유번호를 추출한다(main.recruit_key 와 동일 규칙)."""
    m = re.search(r"/recruits/(\d+)", url or "")
    return m.group(1) if m else (url or "")


# ---------------------------------------------------------
# 저장소(store) 입출력
# ---------------------------------------------------------
def empty_store() -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "updated_at": None,
        "source": "hibrain-prof-notifier 알림 Issue 아카이브 + main.py 실시간 수집",
        "postings": [],
    }


def load_store(path: str = DEFAULT_STORE_PATH) -> dict:
    if path and os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("postings"), list):
            data.setdefault("schema_version", SCHEMA_VERSION)
            return data
    return empty_store()


def save_store(store: dict, path: str = DEFAULT_STORE_PATH) -> None:
    """원자적 쓰기(임시 파일 → 교체)."""
    store["schema_version"] = SCHEMA_VERSION
    store["postings"].sort(key=lambda p: (p.get("first_seen") or "", p.get("id") or ""))
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".postings-", suffix=".json",
                                    dir=os.path.dirname(os.path.abspath(path)))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(store, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp_path, path)
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


# ---------------------------------------------------------
# GitHub Issue 본문 파서
# ---------------------------------------------------------
_NOTIFICATION_TITLE_MARKERS = ("임용 공지 알리미",)
_NOTIFICATION_TITLE_EXCLUDES = ("실패", "차단")


def is_notification_issue(title: str) -> bool:
    """알림 Issue(새 공고 감지 결과)인지 판별한다. IP 차단·실패 Issue 는 제외."""
    t = title or ""
    if "[Hibrain]" not in t:
        return False
    if not any(m in t for m in _NOTIFICATION_TITLE_MARKERS):
        return False
    return not any(ex in t for ex in _NOTIFICATION_TITLE_EXCLUDES)


_KEYWORD_HEADER_RE = re.compile(r"^■\s*키워드:\s*(?P<univ>.*?)\s*\(모집기간:\s*(?P<period>.*?)\)\s*$")
_LINK_LINE_RE = re.compile(r"^\s*-\s*관련\s*링크\s*\d+\s*:\s*(?P<rest>.+?)\s*$")
_URL_RE = re.compile(r"https?://\S+$")
_PLAIN_TAG_RE = re.compile(r"^(?:🎯\[산학·비전임 추천\]|⭐\[56세 박사 적합\]|🔹\[연구·강의\])\s*")


def parse_issue_body(body: str) -> list[dict]:
    """알림 Issue 평문 본문에서 공고 레코드를 추출한다.

    반환: [{"id","university","title","url","period"}, ...] (본문 등장 순서)
    """
    results: list[dict] = []
    if not body:
        return results
    current_univ = None
    current_period = None

    for raw_line in body.splitlines():
        line = raw_line.rstrip()
        if line.startswith("-----"):
            break  # 푸터(저장소/대시보드 링크) 구간은 공고가 아니다

        header = _KEYWORD_HEADER_RE.match(line.strip())
        if header:
            current_univ = header.group("univ").strip()
            current_period = header.group("period").strip()
            continue

        if line.strip().startswith("■"):  # 다른 형식의 헤더를 만나면 초기화
            current_univ = None
            current_period = None
            continue

        if current_univ is None:
            continue

        link = _LINK_LINE_RE.match(line)
        if not link:
            continue
        rest = link.group("rest")
        url_match = _URL_RE.search(rest)
        if not url_match:
            continue
        url = url_match.group(0).strip()
        before_url = rest[: url_match.start()].strip()
        # 알려진 배지만 제거하고 제목의 외부 대괄호만 벗긴다.
        # 제목 자체에 [학과] 등의 대괄호가 있어도 전체 제목을 보존한다.
        title_text = _PLAIN_TAG_RE.sub("", before_url).strip()
        title = title_text[1:-1].strip() if title_text.startswith("[") and title_text.endswith("]") else ""
        results.append({
            "id": recruit_key(url),
            "university": current_univ,
            "title": title,
            "url": url,
            "period": current_period or "",
        })
    return results


# ---------------------------------------------------------
# 병합 로직
# ---------------------------------------------------------
def merge_into(store: dict, rec: dict, detected_at) -> str:
    """레코드 1건을 store 에 병합. 반환: 'added' | 'updated' | 'unchanged'."""
    ts = to_kst_iso(detected_at)
    postings = store.setdefault("postings", [])
    pid = str(rec.get("id") or recruit_key(rec.get("url", "")))
    if not pid:
        return "unchanged"

    existing = next((p for p in postings if str(p.get("id")) == pid), None)
    if existing is None:
        entry = {
            "id": pid,
            "university": rec.get("university", ""),
            "title": rec.get("title", "") or "",
            "url": rec.get("url", ""),
            "period": rec.get("period", "") or "",
            "first_seen": ts,
            "last_seen": ts,
        }
        if rec.get("issue") is not None:
            entry["issue"] = rec["issue"]
        postings.append(entry)
        return "added"

    # 시간 순서 보장: 더 이른 감지가 뒤늦게 들어와도 first_seen 은 최솟값 유지
    changed = False
    if ts < (existing.get("first_seen") or ts):
        existing["first_seen"] = ts
        changed = True
    if ts >= (existing.get("last_seen") or ""):
        # 최신 감지의 모집기간/제목/URL 을 반영
        if rec.get("period") and rec["period"] != existing.get("period"):
            existing["period"] = rec["period"]
            changed = True
        if rec.get("title") and rec["title"] != existing.get("title"):
            existing["title"] = rec["title"]
            changed = True
        if rec.get("url") and rec["url"] != existing.get("url"):
            existing["url"] = rec["url"]
            changed = True
        if rec.get("university") and rec["university"] != existing.get("university"):
            existing["university"] = rec["university"]
            changed = True
        if ts > (existing.get("last_seen") or ""):
            existing["last_seen"] = ts
            changed = True
        if rec.get("issue") and rec["issue"] != existing.get("issue"):
            existing["issue"] = rec["issue"]
            changed = True
    return "updated" if changed else "unchanged"


def _record_issue(store: dict, issue: dict) -> dict:
    stats = {"added": 0, "updated": 0, "unchanged": 0, "issues": 0}
    body = issue.get("body") or ""
    created = issue.get("created_at")
    for rec in parse_issue_body(body):
        rec["issue"] = issue.get("number")
        stats[merge_into(store, rec, created)] += 1
    stats["issues"] = 1
    return stats


def sync_issues(issues: list[dict], store: dict) -> dict:
    """Issue 목록(임의 순서)을 시간순으로 정렬해 store 에 동기화한다."""
    total = {"added": 0, "updated": 0, "unchanged": 0, "issues": 0}
    eligible = [i for i in issues if is_notification_issue(i.get("title", ""))]
    eligible.sort(key=lambda i: (to_kst_iso(i.get("created_at")), i.get("number") or 0))
    for issue in eligible:
        st = _record_issue(store, issue)
        for k in total:
            total[k] += st[k]
    store["updated_at"] = now_kst_iso()
    return total


def record_matches(store: dict, matches: dict, now_iso: str | None = None) -> dict:
    """main.py 의 matches {키워드: [(url, period, title), ...]} 를 아카이브에 기록한다."""
    ts = now_iso or now_kst_iso()
    stats = {"added": 0, "updated": 0, "unchanged": 0}
    for university, link_periods in (matches or {}).items():
        for url, period, title in link_periods:
            rec = {
                "id": recruit_key(url),
                "university": university,
                "title": title or "",
                "url": url,
                "period": period or "",
            }
            stats[merge_into(store, rec, ts)] += 1
    if any(stats.values()):
        store["updated_at"] = now_kst_iso()
    return stats


# ---------------------------------------------------------
# GitHub API 동기화
# ---------------------------------------------------------
def fetch_all_issues(repo: str = DEFAULT_REPO, token: str | None = None, timeout: int = 20) -> list[dict]:
    """저장소의 모든 Issue(state=all, PR 제외)를 페이지네이션으로 가져온다."""
    issues: list[dict] = []
    page = 1
    while True:
        url = (f"https://api.github.com/repos/{repo}/issues"
               f"?state=all&per_page=100&page={page}")
        req = urllib.request.Request(url)
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("User-Agent", "hibrain-prof-notifier-dashboard")
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            batch = json.loads(resp.read().decode("utf-8"))
        if not isinstance(batch, list) or not batch:
            break
        for item in batch:
            if item.get("pull_request"):
                continue
            issues.append({
                "number": item.get("number"),
                "title": item.get("title", ""),
                "body": item.get("body") or "",
                "created_at": item.get("created_at"),
            })
        if len(batch) < 100:
            break
        page += 1
    return issues


def sync_from_github(store: dict, repo: str | None = None, token: str | None = None) -> dict:
    repo = repo or os.environ.get("GITHUB_REPOSITORY") or DEFAULT_REPO
    token = token or os.environ.get("GITHUB_TOKEN")
    issues = fetch_all_issues(repo, token)
    return sync_issues(issues, store)


# ---------------------------------------------------------
# CLI: python postings.py sync [--store data/postings.json]
# ---------------------------------------------------------
def _main(argv: list[str]) -> int:
    command = argv[1] if len(argv) > 1 else "sync"
    store_path = DEFAULT_STORE_PATH
    if "--store" in argv:
        store_path = argv[argv.index("--store") + 1]
    if command != "sync":
        print("사용법: python postings.py sync [--store data/postings.json]")
        return 2
    store = load_store(store_path)
    before = len(store["postings"])
    stats = sync_from_github(store)
    save_store(store, store_path)
    print(f"[postings] 동기화 완료: Issue {stats['issues']}건 → 공고 {before} → {len(store['postings'])}건 "
          f"(신규 {stats['added']}, 갱신 {stats['updated']}, 변동없음 {stats['unchanged']})")
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv))
