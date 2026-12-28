"""Offline regression tests for the plain-text issue archive."""
import unittest

import postings


class PostingsTests(unittest.TestCase):
    def test_preserve_title_with_brackets_and_url(self):
        body = """■ 키워드: 예시대학교 (모집기간: 26.12.21~26.12.29)
  - 관련 링크 1: 🎯[산학·비전임 추천] [[공학] 교수 초빙 (https://example.org/info)] https://m.hibrain.net/recruitment/recruits/100
  - 관련 링크 2: ⭐[56세 박사 적합] https://m.hibrain.net/recruitment/recruits/200
  - 관련 링크 3: [교수 초빙] https://m.hibrain.net/recruitment/recruits/300
"""
        result = postings.parse_issue_body(body)
        self.assertEqual([r["id"] for r in result], ["100", "200", "300"])
        self.assertEqual([r["title"] for r in result],
                         ["[공학] 교수 초빙 (https://example.org/info)", "", "교수 초빙"])

    def test_preserve_issue_on_first_import_and_reimport(self):
        store = postings.empty_store()
        issue = {"number": 12, "title": "[Hibrain] 임용 공지 알리미",
                 "body": "■ 키워드: 예시대학교 (모집기간: 26.12.21~26.12.29)\n"
                         "  - 관련 링크 1: [교수 초빙] https://m.hibrain.net/recruitment/recruits/100",
                 "created_at": "2026-12-27T02:00:00Z"}
        self.assertEqual(postings.sync_issues([issue], store)["added"], 1)
        self.assertEqual(store["postings"][0]["issue"], 12)
        self.assertEqual(postings.sync_issues([issue], store)["unchanged"], 1)


if __name__ == "__main__":
    unittest.main()
