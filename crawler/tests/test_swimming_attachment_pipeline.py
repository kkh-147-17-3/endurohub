from dataclasses import replace
from datetime import date, datetime
from unittest import TestCase
from unittest.mock import MagicMock, patch

from crawler.official_extract import Assessment, OfficialRace, VerifiedRegistrationDeadline, assess
from crawler.official_preview import _assess_page, _swim_document_groups, run
from crawler.official_source import OfficialAttachment, OfficialFetcher, OfficialPage
from crawler.official_swimming import attachment_url
from crawler.official_swimming_notices import SwimmingNotice


URL = "https://www.kjaq.kr/41/14"
DOCUMENT = OfficialAttachment(
    "https://www.kjaq.kr/bbs/download.php?bo_table=41&wr_id=14&no=0", "pdf", "대회요강.pdf", URL,
)
PAGE = OfficialPage("swimming", "제주수영연맹", URL, "제39회 회장배 전도 수영대회",
                    "제주종합경기장 실내수영장", event_date="2026-11-15", attachments=(DOCUMENT,))
TEXT = "대회일시 2026년 11월 15일\n생활체육 성인부는 제주 거주 등록 동호인 누구나 참가 가능합니다.\n마감 뒤 추가 신청은 불가합니다."
TODAY = date(2026, 12, 13)
NOTICE_URL = "https://www.kjaq.kr/21/57"


def _proposal() -> Assessment:
    return Assessment(decision="amateur", reason="성인부 참가 근거 확인", event=OfficialRace(
        title=PAGE.title, discipline="swimming", event_date="2026-11-15", location="제주종합경기장 실내수영장",
        region="제주", event_evidence="대회일시 2026년 11월 15일",
        amateur_evidence="제주 거주 등록 동호인 누구나 참가 가능합니다.",
    ))


class AttachmentPipelineTests(TestCase):
    def test_newer_guide_and_pdf_equivalent_take_precedence(self):
        earlier = OfficialAttachment(DOCUMENT.url + "1", "hwp", "회장배 참가요강.hwp", URL)
        revised = OfficialAttachment(DOCUMENT.url, "pdf", "회장배 참가요강 재공지2차.pdf", URL)
        equivalent = OfficialAttachment(DOCUMENT.url + "2", "hwpx", "회장배 참가요강 재공지2차.hwpx", URL)
        other = OfficialAttachment(DOCUMENT.url + "3", "pdf", "경기 순서.pdf", URL)
        self.assertEqual(_swim_document_groups((earlier, equivalent, other, revised)),
                         [[revised, equivalent], [other]])

    def test_public_download_referer_and_octet_stream(self):
        session = MagicMock()
        res = session.get.return_value.__enter__.return_value
        res.is_redirect = False
        res.status_code = 200
        res.headers = {"Content-Type": "file/unknown"}
        res.iter_content.return_value = [b"%PDF-"]
        fetcher = OfficialFetcher(session, {"www.kjaq.kr"}, [])
        self.assertEqual(fetcher.attachment(DOCUMENT, attachment_url), b"%PDF-")
        self.assertEqual(session.get.call_args.kwargs["headers"], {"Referer": URL})
        self.assertFalse(session.get.call_args.kwargs["allow_redirects"])

    def test_download_does_not_follow_unapproved_redirect(self):
        session = MagicMock()
        res = session.get.return_value.__enter__.return_value
        res.is_redirect = True
        res.headers = {"Location": "https://www.korswim.co.kr/bbs/download.php?bo_table=11&wr_id=14&no=0"}
        fetcher = OfficialFetcher(session, {"www.kjaq.kr", "www.korswim.co.kr"}, [])
        with self.assertRaises(ValueError):
            fetcher.attachment(DOCUMENT, attachment_url)
        self.assertEqual(session.get.call_count, 1)

    @patch("crawler.official_preview.read_document", return_value=(TEXT, ()))
    @patch("crawler.official_extract._extract")
    @patch("crawler.official_source.OfficialFetcher.attachment", return_value=b"fixture")
    @patch("crawler.official_preview.read_race_rows", return_value=[])
    @patch("crawler.official_swimming.discover", return_value=[PAGE])
    @patch("crawler.official_swimming_notices.discover_notices", return_value=[])
    @patch.dict("os.environ", {"LLM_API_KEY": "fixture", "LLM_PROVIDER": "openai", "OPENAI_API_KEY": ""})
    def test_full_preview_uses_eligibility_from_document(self, notices, discover, compare, _download, model, read):
        model.return_value = _proposal()
        report = run(sports={"swimming"}, years={2026, 2027}, event_from=date(2026, 1, 1))
        self.assertFalse(report["db_write"])
        self.assertEqual(report["counts"]["new"], 1)
        self.assertEqual(report["attachment_reads"], [{"source_url": URL, "kind": "pdf", "status": "read"}])
        read.assert_called_once_with("pdf", b"fixture")
        prompt = model.call_args.args[0]
        self.assertIn("제주 거주 등록 동호인", prompt)
        self.assertNotIn("download.php", prompt)
        self.assertNotIn("download.php", repr(report))

    @patch("crawler.official_preview.read_document", return_value=(TEXT, ()))
    @patch("crawler.official_extract._extract")
    @patch("crawler.official_source.OfficialFetcher.attachment", return_value=b"fixture")
    @patch("crawler.official_preview.read_race_rows", return_value=[])
    @patch("crawler.official_swimming.discover")
    @patch("crawler.official_swimming_notices.discover_notices")
    @patch.dict("os.environ", {"LLM_API_KEY": "fixture", "LLM_PROVIDER": "openai", "OPENAI_API_KEY": ""})
    def test_full_preview_applies_and_cites_the_same_race_extension(self, notices, discover, compare, download,
                                                                  model, read):
        discover.return_value = [replace(PAGE, registration_end="2026-11-06")]
        notices.return_value = [SwimmingNotice(
            url=NOTICE_URL, title=f"{PAGE.title} 참가신청 기간 연장 안내",
            text="참가신청 기간 연장", posted_at="2026-11-06",
            target_urls=(URL,), event_date=PAGE.event_date, previous_end="2026-11-06",
            registration_end="2026-11-07", previous_deadline="2026-11-06T18:00:00+09:00",
            deadline="2026-11-07T18:00:00+09:00",
        )]
        proposal = _proposal()
        proposal.event.registration_end = "2026-11-06"  # A legacy attachment still has this date.
        model.return_value = proposal
        report = run(sports={"swimming"}, years={2026, 2027}, event_from=date(2026, 1, 1))
        self.assertFalse(report["db_write"])
        self.assertEqual(report["review"], [])
        self.assertEqual(report["new"][0]["event"]["registration_end"], "2026-11-07")
        self.assertIn(NOTICE_URL, report["new"][0]["sources"])
        self.assertEqual(report["registration_deadline_notices"][0]["deadline"], "2026-11-07T18:00:00+09:00")
        self.assertIn("verified_registration_deadline", model.call_args.args[0])

    @patch("crawler.official_extract._extract")
    def test_verified_notice_does_not_hide_other_deadlines_or_division_conflict(self, model):
        proposal = _proposal()
        proposal.event.registration_end = "2026-11-05"
        model.return_value = proposal
        page = replace(PAGE, text=TEXT, registration_end="2026-11-07")
        update = VerifiedRegistrationDeadline(NOTICE_URL, "2026-11-07", "2026-11-07T18:00:00+09:00",
                                              ("2026-11-06",))
        self.assertEqual(assess(page, deadline_update=update).decision, "review")
        model.reset_mock()
        self.assertEqual(assess(replace(page, registration_conflict=True), deadline_update=update).decision, "review")
        model.assert_not_called()

    @patch("crawler.official_preview.read_race_rows", return_value=[])
    @patch("crawler.official_extract._extract")
    @patch("crawler.official_swimming.discover", return_value=[replace(PAGE, attachments=())])
    @patch("crawler.official_swimming_notices.discover_notices")
    @patch.dict("os.environ", {"LLM_API_KEY": "fixture", "LLM_PROVIDER": "openai", "OPENAI_API_KEY": ""})
    def test_notice_board_failure_requires_review_before_import(self, notices, discover, model, compare):
        def unavailable(fetcher, _years, *, hosts):
            fetcher.issues.append({"source_url": "https://www.kjaq.kr/21", "message": "ReadTimeout"})
            return []

        notices.side_effect = unavailable
        report = run(sports={"swimming"}, years={2026, 2027}, event_from=date(2026, 1, 1))
        self.assertEqual(report["status"], "partial")
        self.assertEqual(report["counts"]["new"], 0)
        self.assertIn("접수 변경 공지", report["review"][0]["reason"])
        model.assert_not_called()

    @patch("crawler.official_preview.assess")
    def test_closure_before_extended_deadline_requires_review(self, model):
        proposal = _proposal()
        proposal.event.registration_status = "closed"
        proposal.event.registration_status_evidence = "모집마감"
        model.return_value = proposal
        fetcher = MagicMock(hosts={"www.kjaq.kr"})
        page = replace(PAGE, attachments=())
        update = VerifiedRegistrationDeadline(NOTICE_URL, "2026-11-07", "2026-11-07T18:00:00+09:00")
        for timestamp, expected_status in (("17:30", "unknown"), ("18:30", "closed")):
            with self.subTest(timestamp=timestamp):
                now = datetime.fromisoformat(f"2026-11-07T{timestamp}:00+09:00")
                report = {"issues": [], "review": [], "excluded": []}
                candidate, _ = _assess_page(page, "swimming", fetcher, {2026}, date(2026, 1, 1), None,
                                             report, now.date(), deadline_update=update, checked_at=now)
                self.assertEqual(candidate.event.registration_status, expected_status)
                self.assertEqual(bool(candidate.review_reason), expected_status == "unknown")

    @patch("crawler.official_preview.assess", return_value=_proposal())
    def test_unavailable_attachment_prevents_an_automatic_proposal(self, model):
        fetcher = MagicMock(hosts={"www.kjaq.kr"})
        fetcher.attachment.side_effect = ValueError("download failed")
        report = {"issues": [], "review": [], "excluded": []}
        result = _assess_page(PAGE, "swimming", fetcher, {2026}, date(2026, 1, 1), None, report, TODAY)
        self.assertIsNotNone(result)
        self.assertIn("읽지 못한", result[0].review_reason)
        self.assertEqual(report["attachment_reads"][0]["status"], "unread")
