import json
from unittest import TestCase
from unittest.mock import patch

from crawler.instagram_match import RaceDecision
from crawler.instagram_preview import Candidate, build_report
from crawler.official_comparison import compare
from crawler.official_extract import OfficialRace
from crawler.tests.test_instagram_preview import announcement, db_row, POST, TODAY


@patch("crawler.instagram_match._extract")
class InstagramMatchTests(TestCase):
    def test_rules_and_empty_pool_skip_model(self, extract):
        notice = Candidate(announcement(), POST, "대관령")
        for rows in ([db_row()], [], [db_row(sport="swimming")], [db_row(raceDate="2027-01-31")]):
            build_report([notice], rows, TODAY)
        extract.assert_not_called()

    def test_english_repost_only_sends_eligible_public_fields(self, extract):
        notice = Candidate(announcement(title="The 4th Mudeungsan Double Heart International Trail Run",
                                        event_date="2027-04-18", location="Mudeungsan, Gwangju"),
                           POST, "", account_type="creator", verification_url="https://cuk-sports.com/?x=private")
        rows = [db_row(id=766, title="제4회 무등산더블하트국제트레일런", raceDate="2027-04-18",
                       location="조선대학교", officialUrl="https://cuk-sports.com/", description="private"),
                db_row(id=99), db_row(id=101, raceDate="2027-04-18", sport="cycling")]
        extract.return_value = RaceDecision(decision="same", race_id=766)
        report = build_report([notice], rows, TODAY)
        extract.assert_called_once()
        prompt = extract.call_args.args[0]
        self.assertNotIn("private", prompt)
        inputs = json.loads(prompt.splitlines()[-1])
        self.assertEqual([r["id"] for r in inputs["candidates"]], [766])
        self.assertEqual(inputs["notice"]["host"], "cuk-sports.com")
        entry, = report["review"]
        self.assertEqual(entry["matches"][0]["id"], 766)
        self.assertIn("공식 대회 페이지", entry["reason"])
        self.assertFalse(report["new"] or report["changes"])

    def test_official_period_overlaps_single_day_and_never_auto_approves(self, extract):
        event = OfficialRace(**announcement(title="장수트레일레이스 Spring with 노스페이스",
                                             event_date="2027-04-02", event_end_date="2027-04-04").model_dump())
        candidate = Candidate(event, "https://rocknrun.kr/JTR", "락앤런")
        rows = [db_row(id=757, title="장수트레일레이스 Spring 노스페이스", raceDate="2027-04-03")]
        extract.return_value = RaceDecision(decision="same", race_id=757)
        review = []
        result = compare([(candidate, (POST,))], [], rows, TODAY, review)
        self.assertEqual(review[0]["matches"][0]["id"], 757)
        self.assertNotIn("approval_id", review[0])
        self.assertFalse(result["new"] or result["changes"])
        plain = compare([(candidate, ())], [], rows, TODAY, [])
        self.assertEqual(len(plain["new"]), 1)
        extract.assert_called_once()

    def test_uncertain_invalid_or_failed_calls_stay_in_review(self, extract):
        notice = Candidate(announcement(title="GO Winter"), POST, "대관령")
        for outcome in (RaceDecision(decision="uncertain", race_id=None),
                        RaceDecision(decision="same", race_id=999),
                        RaceDecision(decision="different", race_id=718),
                        RuntimeError("failure"), TimeoutError()):
            with self.subTest(outcome=outcome):
                extract.side_effect = [outcome]
                report = build_report([notice], [db_row(id=718), db_row(id=789)], TODAY)
                entry, = report["review"]
                self.assertIn("#718, #789", entry["reason"])
                self.assertFalse(entry["matches"] or report["new"] or report["changes"])
                self.assertEqual(report["counts"]["review"], 1)

    def test_different_preserves_new_and_large_pool_is_not_truncated(self, extract):
        notice = Candidate(announcement(title="GO Winter"), POST, "대관령")
        extract.return_value = RaceDecision(decision="different", race_id=None)
        self.assertEqual(len(build_report([notice], [db_row()], TODAY)["new"]), 1)
        report = build_report([notice], [db_row(id=i) for i in range(1, 14)], TODAY)
        self.assertIn("13건", report["review"][0]["reason"])
        extract.assert_called_once()
