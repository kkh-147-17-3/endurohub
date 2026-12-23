import json
import os
import unittest
from dataclasses import replace
from datetime import date, datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from crawler.celery_app import official_preview_task, queue_review_report
from crawler.instagram_client import InstagramPost
from crawler.instagram_extract import InstagramExtraction
from crawler.instagram_preview import Candidate, read_race_rows
from crawler.official_comparison import compare
from crawler.official_extract import Assessment, OfficialRace, assess
from crawler.official_preview import _current_status, run
from crawler.official_source import OfficialFetcher, OfficialPage, allowed_url

TODAY = date(2026, 12, 12)
PAGE = OfficialPage(
    "trail_running", "주최사", "https://rocknrun.kr/JTR", "2027 장수 트레일레이스",
    "2027년 4월 2일 개최. 일반부 누구나 참가 가능. 10K 30,000원",
    event_date="2027-04-02", event_end_date="2027-04-04", location="장수종합경기장",
    registration_start="2026-12-02", status="open",
)


def race(**fields):
    values = {
        "title": PAGE.title, "discipline": PAGE.discipline,
        "event_date": PAGE.event_date, "event_end_date": PAGE.event_end_date,
        "amateur_evidence": "일반부 누구나 참가 가능", "event_evidence": "2027년 4월 2일 개최",
        "location": PAGE.location, "region": "전북",
    }
    return OfficialRace(**(values | fields))


def proposal(**fields):
    return Assessment(decision="amateur", reason="일반부", event=race(**fields))


def row(**fields):
    return {
        "id": 3, "slug": "race", "sport": "trail_running", "title": "장수 트레일레이스 대회",
        "raceDate": PAGE.event_date, "raceEndDate": PAGE.event_end_date, "location": PAGE.location,
        "officialUrl": PAGE.url, "source": "crawler", "status": "registration_open", **fields,
    }


class ExtractionTests(unittest.TestCase):
    @patch("crawler.official_extract._extract")
    def test_only_explicit_admission_and_consistent_dates(self, extract):
        for fields in ({"amateur_evidence": "프로 선수만"}, {"amateur_evidence": "동호인 등록"},
                       {"discipline": "swimming"}, {"event_date": "2027-02-05"},
                       {"registration_start": "2026-11-12"}, {"registration_end": "2027-04-12"},
                       {"registration_status": "sold_out", "registration_status_evidence": "매진"}):
            with self.subTest(fields=fields):
                extract.return_value = proposal(**fields)
                self.assertEqual(assess(PAGE).decision, "review")

    @patch("crawler.official_extract._extract")
    def test_non_amateur_and_division_conflict_do_not_reach_model(self, extract):
        self.assertEqual(assess(replace(PAGE, title="국가대표 선발전")).decision, "excluded")
        self.assertEqual(assess(replace(PAGE, text="전문선수만 참가 가능")).decision, "review")
        self.assertEqual(assess(replace(PAGE, registration_conflict=True)).decision, "review")
        extract.assert_not_called()

    @patch("crawler.official_extract._extract")
    def test_drops_unsubstantiated_fees_links_and_closure(self, extract):
        extract.return_value = proposal(
            distances=[{"name": "10K", "fee": 30000}, {"name": "20K", "fee": 0}],
            registration_url="https://untrusted.invalid", registration_status="closed",
            registration_status_evidence="신청마감",
        )
        event = assess(replace(PAGE, status="unknown")).event
        self.assertEqual([d.fee for d in event.distances], [30000, None])
        self.assertIsNone(event.registration_url)
        self.assertEqual(event.registration_start, PAGE.registration_start)
        self.assertEqual(event.registration_status, "unknown")


    @patch("crawler.official_extract._extract")
    def test_course_number_does_not_hide_price_and_countdown_can_expire(self, extract):
        page = replace(PAGE, text=PAGE.text + " JTR 70 220,000원 참가접수 오픈까지", status="unknown")
        extract.return_value = proposal(distances=[{"name": "JTR 70", "fee": 220000}],
                                        registration_status="upcoming", registration_status_evidence="참가접수 오픈까지")
        event = assess(page).event
        self.assertEqual(event.distances[0].fee, 220000)
        self.assertEqual(_current_status(event, TODAY).registration_status, "unknown")
        self.assertEqual(_current_status(event, date(2026, 11, 1)).registration_status, "upcoming")


class ComparisonTests(unittest.TestCase):
    def compare_one(self, rows, **fields):
        candidate = Candidate(race(**fields), PAGE.url, PAGE.organizer)
        review = []
        result = compare([(candidate, ())], [], rows, TODAY, review)
        return {**result, "review": review}

    def test_changed_fee_is_review_only_and_missing_fee_preserves_existing_data(self):
        current = {"name": "22km", "fee": 30000, "startTime": "08:15", "distanceMeter": 22000}
        existing = row(distances=[current, {"name": "10km", "fee": 20000}])
        changed = {"name": "22 K", "fee": 50000}
        result = self.compare_one([existing], distances=[changed])
        item, = result["review"]
        self.assertEqual(item["changes"]["distances"], {"old": [current], "new": [changed]})
        self.assertNotIn("approval_id", item)
        self.assertEqual(result["changes"], [])
        for fee in (None, 30000):
            result = self.compare_one([existing], distances=[{"name": "22km", "fee": fee}])
            self.assertEqual(result["counts"]["unchanged"], 1)

    def test_same_title_inside_festival_is_duplicate_without_direct_link(self):
        output = self.compare_one([row(raceDate="2027-04-03", officialUrl=None, sport="running")])
        self.assertEqual(output["counts"]["duplicates"], 1)
        self.assertNotIn("approval_id", output["duplicates"][0])

    def test_url_correction_and_closing_must_match_unique_unlocked_race(self):
        output = self.compare_one([row(officialUrl=PAGE.url + "/?utm_source=ad", raceDate="2027-01-01")],
                                  registration_status="closed", registration_status_evidence="신청 마감")
        self.assertEqual(set(output["changes"][0]["changes"]), {"raceDate", "status"})
        self.assertEqual(len(output["changes"][0]["approval_id"]), 20)
        self.assertEqual(self.compare_one([row()])["counts"]["unchanged"], 1)
        self.assertEqual(self.compare_one([row(), row(id=4)])["counts"]["duplicates"], 1)
        for changes in ({"source": "manual"}, {"isVerified": True}, {"registrationPhases": [{}]},
                        {"registrationEnd": "2026-11-01"}):
            result = self.compare_one([row(**changes)], registration_start=PAGE.registration_start)
            self.assertNotIn("approval_id", result["review"][0])
            self.assertEqual(result["counts"]["changes"], 0)

    def test_registration_status_conflict_blocks_approval(self):
        first = Candidate(race(registration_status="closed"), PAGE.url, PAGE.organizer)
        for status in ("open", "sold_out"):
            second = Candidate(race(registration_status=status), "https://ktra.kr/1", "협회")
            review = []
            result = compare([(first, ()), (second, ())], [], [], TODAY, review)
            self.assertEqual(len(result["new"]), int(status == "sold_out"))
            self.assertEqual(len(review), int(status == "open"))

    def test_conflicting_later_sources_are_reviewed_even_if_first_has_no_status(self):
        first = Candidate(race(), PAGE.url, PAGE.organizer)
        second = Candidate(race(registration_status="open"), "https://ktra.kr/1", "협회")
        latest = Candidate(race(registration_status="closed"), "https://ktra.kr/2", "협회")
        review = []
        result = compare([(item, ()) for item in (first, second, latest)], [], [], TODAY, review)
        self.assertFalse(result["new"])
        self.assertEqual(len(review), 1)
        self.assertNotIn("approval_id", review[0])

    def test_cross_source_conflict_and_instagram_only_are_never_approved(self):
        official = Candidate(race(registration_end="2026-12-13"), PAGE.url, PAGE.organizer)
        other = Candidate(race(registration_end="2026-12-14"), "https://ktra.kr/1", "협회")
        post = Candidate(race(), "https://www.instagram.com/p/test/", "주최사")
        review = []
        output = compare([(official, ()), (other, ())], [], [], TODAY, review)
        self.assertFalse(output["new"])
        self.assertEqual(len(review), 1)
        self.assertFalse(compare([], [post], [], TODAY, review)["new"])
        self.assertEqual(len(review), 2)
        entry, = compare([(official, ())], [post], [], TODAY, [])["new"]
        self.assertEqual(entry["sources"], [PAGE.url, post.source_url])

    @patch("crawler.instagram_preview.requests.Session")
    def test_comparison_fetches_whole_year_and_stops_if_list_incomplete(self, session):
        http = session.return_value.__enter__.return_value
        response = http.get.return_value
        response.status_code = 200
        response.json.return_value = {"count": 1, "results": [],
                                      "applied": {"monthFrom": "2027-01", "monthTo": "2027-12"}}
        with self.assertRaises(RuntimeError):
            read_race_rows([Candidate(race(), PAGE.url, "주최사")], full_years=True)
        params = http.get.call_args.kwargs["params"]
        self.assertEqual((params["month_from"], params["month_to"]), ("2027-01", "2027-12"))
        self.assertEqual(len(http.method_calls), 1)


class PipelineTests(unittest.TestCase):
    def test_disallow_aggregators_credentials_and_redirects_to_unlisted_hosts(self):
        hosts = {"rocknrun.kr"}
        for url in ("https://trailrunners.kr/", "http://rocknrun.kr/", "https://rocknrun.kr:123/",
                    "https://user@rocknrun.kr/", "https://rocknrun.kr.example.org/"):
            self.assertFalse(allowed_url(url, hosts))
        session, issues = MagicMock(), []
        response = session.get.return_value.__enter__.return_value
        response.is_redirect = True
        response.headers = {"Location": "https://unlisted.invalid/"}
        fetch = OfficialFetcher(session, hosts, issues)
        self.assertFalse(fetch.poster(PAGE.url))
        self.assertEqual(session.get.call_count, 1)
        self.assertEqual(len(issues), 1)

    @patch.dict(os.environ, LLM_API_KEY="dummy", LLM_PROVIDER="openai", OPENAI_API_KEY="", INSTAGRAM_ACCESS_TOKEN="")
    @patch("crawler.official_preview.read_race_rows")
    @patch("crawler.official_preview.assess", return_value=proposal())
    @patch("crawler.official_trail.discover", return_value=[PAGE, replace(PAGE, url="https://ktra.kr/83", event_date=None)])
    def test_cached_assessment_refreshes_db_snapshot_and_handles_missing_ig(self, discover, extract, read):
        read.side_effect = [[], [row()]]
        with TemporaryDirectory() as cache:
            kwargs = dict(sports={"trail_running"}, years={2027}, event_from=TODAY, cache=Path(cache))
            first = run(**kwargs, instagram_posts=1)
            self.assertEqual(first["status"], "partial")
            self.assertFalse(first["db_write"])
            self.assertEqual(first["counts"]["new"], 1)
            self.assertEqual(len(first["review"]), 1)
            second = run(**kwargs)
            self.assertEqual(second["status"], "ok")
            self.assertEqual(second["counts"]["unchanged"], 1)
            extract.assert_called_once()
            self.assertEqual(read.call_count, 2)

    @patch.dict(os.environ, LLM_API_KEY="dummy", LLM_PROVIDER="openai", OPENAI_API_KEY="", INSTAGRAM_ACCESS_TOKEN="token", INSTAGRAM_IG_USER_ID="123")
    @patch("crawler.official_preview.read_race_rows", return_value=[])
    @patch("crawler.official_preview.extract_leads", return_value=InstagramExtraction(events=[race()]))
    @patch("crawler.official_preview.InstagramClient")
    @patch("crawler.official_trail.discover", return_value=[])
    def test_cached_instagram_lead_has_organizer_link_but_cannot_create_a_race(self, discover, client, extract, read):
        post = InstagramPost("1", "jangsutrailrace", "https://www.instagram.com/p/test/",
                             datetime.now(timezone.utc), "트레일", ("temporary-url",))
        client.return_value.fetch_posts.side_effect = lambda username, *args: [post] if username == post.username else []
        client.return_value.fetch_image.return_value = b"poster"
        with TemporaryDirectory() as directory:
            for _ in range(2):
                output = run(sports={"trail_running"}, years={2027}, event_from=TODAY,
                             cache=Path(directory), instagram_posts=1)
                self.assertEqual(output["counts"]["new"], 0)
                self.assertEqual(output["review"][0]["verification_url"].rstrip("/"), PAGE.url)
                self.assertNotIn("temporary-url", json.dumps(output))
                self.assertNotIn("approval_id", output["review"][0])
            extract.assert_called_once_with("트레일", b"poster")

    @patch("crawler.celery_app.app.send_task")
    @patch("crawler.official_preview.run")
    def test_failed_task_does_not_replace_previous_preview(self, preview, send):
        with TemporaryDirectory() as directory, patch.dict(
            os.environ, OFFICIAL_RACE_REPORT_DIR=directory, OFFICIAL_RACE_INSTAGRAM_POSTS="2",
        ):
            preview.return_value = {"status": "ok", "counts": {}, "review": [], "issues": []}
            official_preview_task.run()
            preview.assert_called_once_with(cache=Path(directory) / "cache", instagram_posts=2)
            preview.return_value = {"status": "failed"}
            with self.assertRaises(RuntimeError):
                official_preview_task.run()
            self.assertEqual(json.loads((Path(directory) / "latest.json").read_text())["status"], "ok")
            self.assertTrue((Path(directory) / "failed.json").exists())

            send.assert_called_once()
            self.assertEqual(send.call_args.args, ("races.tasks.notify_race_review",))
            self.assertEqual(send.call_args.kwargs["queue"], "celery")
            self.assertEqual(send.call_args.kwargs["args"][0]["status"], "failed")

    @patch("crawler.celery_app.app.send_task")
    def test_queue_includes_only_actionable_groups_and_no_recipient(self, send):
        report = {"source": "official_organizers", "unchanged": [{}], "excluded": [{}],
                  "to": "not-admin@example.com", "issues": [{"kind": "filtered"}]}
        self.assertFalse(queue_review_report(report))
        send.assert_not_called()
        report.update(review=[{"title": "접수 확인"}], duplicates=[{"title": "중복"}])
        self.assertTrue(queue_review_report(report))
        self.assertEqual(set(send.call_args.kwargs["args"][0]), {"source", "review", "duplicates"})

    @patch("crawler.celery_app.app.send_task")
    @patch("crawler.official_preview.run", side_effect=RuntimeError("token=secret"))
    def test_snapshot_failure_reports_only_safe_reason(self, run_preview, send):
        with self.assertRaises(RuntimeError):
            official_preview_task.run()
        self.assertNotIn("secret", str(send.call_args))
        self.assertEqual(send.call_args.kwargs["args"][0]["status"], "failed")


class SocialReviewTests(unittest.TestCase):
    def post(self, number, **fields):
        event = race(**({"title": "2027 카카오페이 롱런", "discipline": "marathon",
                         "location": "미사경정공원", "event_end_date": None} | fields))
        return Candidate(event, f"https://www.instagram.com/p/post{number}/", "", username=f"runner{number}",
                         account_type="creator")

    def test_four_accounts_and_additional_round_become_one_review_with_db_match(self):
        posts = [self.post(1), self.post(2, title="카카오페이 LONG RUN"),
                 self.post(3, title="카카오페이 롱런 (추가 접수)", registration_phase="additional",
                           registration_start="2027-03-29", location="하남 미사경정공원"),
                 self.post(4, registration_phase="additional", registration_start="2027-03-29")]
        review = []
        result = compare([], posts, [row(sport="running", title="카카오페이 롱런")], TODAY, review)
        self.assertFalse(result["new"] or result["changes"])
        item, = review
        self.assertEqual(len(item["sources"]), 4)
        self.assertEqual(len(item["reporters"]), 4)
        self.assertEqual(item["matches"][0]["id"], 3)
        update, = item["registration_updates"]
        self.assertEqual(update["phase"], "additional")
        self.assertNotIn("approval_id", item)

    def test_separate_location_discipline_edition_and_date(self):
        review = []
        posts = [self.post(1), self.post(2, location="부산"), self.post(3, discipline="trail_running"),
                 self.post(4, title="제2회 카카오페이 롱런"), self.post(5, event_date="2027-04-03")]
        compare([], posts, [], TODAY, review)
        self.assertEqual(len(review), 5)

    def test_extra_round_never_rewrites_regular_dates_even_if_official_unchanged(self):
        event = self.post(1, registration_end="2027-03-18").event
        official = Candidate(event, "https://fest.kakaopay.com/esg/longrun/offline", "카카오페이")
        existing = row(sport="running", title="카카오페이 롱런", officialUrl=official.source_url,
                       raceEndDate=None, location=event.location, registrationEnd="2027-03-18")
        post = self.post(2, registration_phase="additional", registration_start="2027-03-29")
        review = []
        result = compare([(official, ())], [post], [existing], TODAY, review)
        self.assertFalse(any(result["counts"].values()))
        item, = review
        self.assertEqual(item["event"]["registration_end"], "2027-03-18")
        self.assertIn("추가 접수", item["reason"])
        self.assertNotIn("approval_id", item)
        self.assertEqual(item["matches"][0]["id"], 3)
        self.assertFalse(compare([(official, ())], [], [existing], TODAY, [])["duplicates"])

    @patch.dict(os.environ, LLM_API_KEY="dummy", LLM_PROVIDER="openai", OPENAI_API_KEY="")
    @patch("crawler.official_preview.instagram_official.verify_lead")
    @patch("crawler.official_preview.assess")
    @patch("crawler.official_preview.read_race_rows", return_value=[])
    @patch("crawler.official_preview._instagram_leads")
    def test_only_dated_amateur_official_evidence_can_create_proposal(self, collect, read, extract, verify):
        collect.return_value = [self.post(1), self.post(2)]
        url = "https://fest.kakaopay.com/esg/longrun/offline"
        verify.return_value = replace(PAGE, title="카카오페이 롱런", discipline="marathon",
                                      url=url, organizer="카카오페이", event_end_date=None)
        extract.return_value = Assessment(decision="amateur", event=self.post(1).event, reason="일반부")
        output = run(sports={"marathon"}, years={2027}, event_from=TODAY, instagram_posts=1)
        verify.assert_called_once()
        self.assertEqual(len(read.call_args.args[0]), 2)
        item, = output["new"]
        self.assertEqual(item["source_url"], url)
        self.assertEqual(item["reporters"], ["runner1", "runner2"])
        self.assertIn("approval_id", item)
        extract.return_value = Assessment(decision="excluded", event=None, reason="전문 선수 전용")
        output = run(sports={"marathon"}, years={2027}, event_from=TODAY, instagram_posts=1)
        self.assertFalse(output["review"] or output["new"])
        self.assertEqual(len(output["excluded"]), 1)
