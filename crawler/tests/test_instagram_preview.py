from datetime import date, datetime, timezone
from io import StringIO
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

from crawler.instagram_client import InstagramAuthError, InstagramError, InstagramPost
from crawler.instagram_extract import InstagramExtraction, RaceAnnouncement
from crawler.instagram_preview import (
    Account, Candidate, _compatible_sport, _load_accounts, build_report, collect_posts, main, read_race_rows,
)


TODAY = date(2026, 12, 3)
POSTED = datetime(2026, 12, 1, tzinfo=timezone.utc)
POST = "https://www.instagram.com/p/abc/"


def announcement(**changes) -> RaceAnnouncement:
    values = {
        "title": "2027 대관령 시리즈 겨울편 트레일런",
        "discipline": "trail_running",
        "event_date": "2027-01-30",
        "amateur_evidence": "일반부 참가 가능",
        "event_evidence": "2027년 1월 30일 개최",
    }
    return RaceAnnouncement(**(values | changes))


def db_row(**changes) -> dict:
    return {
        "id": 1, "slug": "race", "title": "대관령 시리즈 겨울편 트레일런 대회", "sport": "trail_running",
        "raceDate": "2027-01-30", "registrationEnd": "2027-01-05", "status": "registration_open",
        **changes,
    }


class InstagramPreviewTests(TestCase):
    def test_reports_new_changed_and_duplicate_from_current_rows(self):
        candidates = [
            Candidate(announcement(registration_end="2027-01-10"), POST, "대관령", POSTED),
            Candidate(announcement(title="2027 제주 동호인 듀애슬론", discipline="duathlon"), POST, "제주"),
            Candidate(announcement(title="2027 부산 아쿠아슬론 대회", discipline="aquathlon",
                                   event_end_date="2027-01-31"), POST, "부산"),
        ]
        rows = [db_row(), db_row(id=2, title="2027 부산 아쿠아슬론", sport="triathlon", raceDate="2027-01-31"),
                db_row(id=3, title="2026 제주 동호인 듀애슬론", sport="triathlon", raceDate="2026-11-20")]
        report = build_report(candidates, rows, TODAY)
        self.assertEqual(report["counts"], {"new": 1, "changes": 1, "duplicates": 1, "unchanged": 0})
        self.assertEqual(report["new"][0]["event"]["discipline"], "duathlon")
        self.assertEqual(report["changes"][0]["changes"]["registrationEnd"],
                         {"old": "2027-01-05", "new": "2027-01-10"})
        self.assertEqual(report["duplicates"][0]["matches"][0]["id"], 2)
        self.assertIs(report["db_write"], False)

    def test_same_post_detects_a_date_correction_and_recent_close(self):
        candidates = [Candidate(announcement(registration_status="sold_out", registration_status_evidence="정원 마감"),
                                POST, "대관령", POSTED)]
        report = build_report(candidates, [db_row(sourceUrl=f"{POST}?igsh=123", raceDate="2027-01-31")], TODAY)
        self.assertEqual(report["changes"][0]["changes"], {
            "raceDate": {"old": "2027-01-31", "new": "2027-01-30"},
            "registrationStatus": {"old": "open", "new": "sold_out"},
        })

    def test_cross_posts_deduplicated_without_changing_missing_fields(self):
        event = announcement()
        candidates = [Candidate(event, POST, "대관령"),
                      Candidate(event, "https://www.instagram.com/p/def/", "대관령", POSTED)]
        report = build_report(candidates, [db_row()], TODAY)
        self.assertEqual(report["counts"]["duplicates"], 1)
        self.assertEqual(report["duplicates"][0]["changes"], {})
        self.assertEqual(len(report["duplicates"][0]["sources"]), 2)

    @patch("crawler.instagram_preview.extract_announcement")
    def test_collect_filters_sport_and_past_events_and_uses_caption_when_image_fails(self, extract):
        client = Mock()
        client.fetch_posts.return_value = [InstagramPost("id", "go_dgl", POST, POSTED, "캡션", ("image",))]
        client.fetch_image.side_effect = InstagramError("이미지 응답 오류")
        extract.return_value = InstagramExtraction(events=[
            announcement(), announcement(event_date="2026-12-01"), announcement(discipline="marathon"),
        ])
        accounts = [Account("go_dgl", "대관령", ("trail_running",), "https://example.com")]
        candidates, checks, issues = collect_posts(client, accounts, POSTED, TODAY, 4, 1)
        extract.assert_called_once_with("캡션", None)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(checks[0]["eligible"], 1)
        self.assertEqual(issues[0]["source_url"], POST)

    @patch("crawler.instagram_preview.requests.Session")
    def test_reads_only_date_bounded_list_without_search_analytics(self, session):
        response = Mock(status_code=200)
        response.json.return_value = {
            "applied": {"monthFrom": "2026-12", "monthTo": "2027-03"},
            "results": [db_row()], "count": 1,
        }
        http = session.return_value.__enter__.return_value
        http.headers = {}
        http.get.return_value = response
        rows = read_race_rows([Candidate(announcement(), POST, "대관령")], "https://endurohub.example")
        self.assertEqual(rows, [db_row()])
        http.get.assert_called_once_with("https://endurohub.example/api/v1/races/", timeout=20,
                                        allow_redirects=False, params={"month_from": "2026-12",
                                                                      "month_to": "2027-03",
                                                                      "per_page": 100, "page": 1})
        self.assertEqual(len(http.method_calls), 1)
        self.assertEqual(http.headers["User-Agent"], "EnduroHubPreview/1.0")

    def test_watchlist_roles_and_triathlon_compatibility(self):
        accounts = _load_accounts(Path(__file__).resolve().parents[1] / "instagram_accounts.json")
        creators = [a for a in accounts if a.account_type == "creator"]
        by_name = {account.username: account for account in accounts}
        for username in ("jejutrailrunning", "osk_kr", "rocknrun.kr"):
            self.assertIn("trail_running", by_name[username].disciplines)
        self.assertIn("cycling", by_name["xcworks"].disciplines)
        self.assertEqual(len(accounts), 44)
        self.assertEqual(len(creators), 16)
        self.assertTrue(all(not a.organizer and a.display_name for a in creators))
        self.assertTrue(any(a.username == "koreatriathlon" and "triathlon" in a.disciplines for a in accounts))
        for title in ("제주 듀애슬론", "서울 아쿠아슬론", "Aquathlon", "DUATHLON"):
            self.assertFalse(_compatible_sport("triathlon", db_row(sport="triathlon", title=title), "2027"))
        self.assertTrue(_compatible_sport("triathlon", db_row(sport="triathlon", title="고성 아이언맨"), "2027"))

    @patch("crawler.instagram_preview.extract_leads")
    def test_creator_is_not_organizer_even_for_identical_url(self, extract):
        account = Account("example", "크리에이터", ("trail_running",), "https://example.com", "creator")
        client = Mock()
        client.fetch_posts.return_value = [InstagramPost("id", "example", POST, POSTED, "캡션", ())]
        extract.return_value = InstagramExtraction(events=[announcement(registration_end="2027-01-18")])
        candidates, _, _ = collect_posts(client, [account], POSTED, TODAY, 1, 0)
        lead, = candidates
        self.assertEqual(lead.username, "example")
        self.assertEqual(lead.account_type, "creator")
        self.assertFalse(lead.organizer)
        self.assertIsNone(lead.verification_url)
        report = build_report(candidates, [db_row(sourceUrl=POST)], TODAY)
        self.assertFalse(report["changes"])
        self.assertFalse(report["new"])
        self.assertNotIn("approval_id", report["review"][0])

    def test_additional_registration_cannot_overwrite_general_window(self):
        event = announcement(registration_end="2027-01-11", registration_phase="additional")
        result = build_report([Candidate(event, POST, "주최자")], [db_row(sourceUrl=POST)], TODAY)
        self.assertFalse(result["changes"])
        self.assertEqual(len(result["review"]), 1)

    def test_auth_failure_stops_batch_but_profile_failure_is_local(self):
        client = Mock()
        client.fetch_posts.side_effect = [InstagramError("계정 오류"), InstagramAuthError("Meta 코드 190")]
        accounts = [Account(n, "주최자", ("marathon",), None) for n in ("one", "two", "three")]
        _, checks, issues = collect_posts(client, accounts, POSTED, TODAY, 1, 0)
        self.assertEqual(client.fetch_posts.call_count, 2)
        self.assertTrue(checks[2]["skipped"])
        self.assertEqual(len(issues), 2)
        self.assertIn("인증 오류", issues[1]["message"])

    @patch.dict("os.environ", INSTAGRAM_ACCESS_TOKEN="fake", INSTAGRAM_IG_USER_ID="123", LLM_API_KEY="fake", clear=True)
    @patch("crawler.celery_app.queue_review_report")
    @patch("crawler.instagram_preview.read_race_rows", return_value=[])
    @patch("crawler.instagram_preview.collect_posts")
    def test_only_explicit_notify_queues_review(self, collect, read, notify):
        c = Candidate(announcement(), POST, "", POSTED, username="example", account_type="creator")
        collect.return_value = ([c], [{"username": "example"}], [])
        with patch("sys.stdout", new_callable=StringIO), patch("sys.argv", ["instagram_preview"]):
            self.assertEqual(main(), 0)
            notify.assert_not_called()
        with patch("sys.stdout", new_callable=StringIO), patch("sys.argv", ["instagram_preview", "--notify-admin"]):
            self.assertEqual(main(), 0)
            notify.assert_called_once()
        self.assertEqual(len(notify.call_args.args[0]["review"]), 1)

    def test_creator_repost_enriches_sources_without_replacing_organizer_fields(self):
        creator = Candidate(announcement(registration_end="2027-01-01"), POST, "", POSTED,
                            username="example", account_type="creator")
        organizer = Candidate(announcement(registration_end="2027-01-07"),
                              "https://www.instagram.com/p/org/", "대관령")
        report = build_report([creator, organizer], [], TODAY)
        event, = report["new"]
        self.assertEqual(event["event"]["registration_end"], "2027-01-07")
        self.assertEqual(event["sources"], [organizer.source_url, POST])
        self.assertFalse(report.get("review"))

    @patch.dict("os.environ", OPENAI_API_KEY="old", clear=True)
    @patch("crawler.celery_app.queue_review_report")
    def test_explicit_notification_reports_missing_authentication_safely(self, notify):
        with patch("sys.stdout", new_callable=StringIO), patch("sys.argv", ["instagram_preview", "--notify-admin"]):
            self.assertEqual(main(), 2)
        self.assertEqual(notify.call_args.args[0]["status"], "blocked")
        self.assertIn("LLM_API_KEY", notify.call_args.args[0]["missing_config"])
        self.assertTrue(notify.call_args.args[0]["issues"])
