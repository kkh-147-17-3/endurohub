from dataclasses import replace
from unittest import TestCase

from crawler.official_source import OfficialPage
from crawler.official_swimming_notice_match import select_notice, superseded_ends
from crawler.official_swimming_notices import SwimmingNotice


_PAGE = OfficialPage(
    "swimming", "제주특별자치도수영연맹", "https://www.kjaq.kr/41/16",
    "제21회 수애기배 전국 마스터즈 수영대회", "",
    event_date="2026-12-05", event_end_date="2026-12-06",
    registration_start="2026-11-10", registration_end="2026-11-19",
)
_NOTICE = SwimmingNotice(
    url="https://www.kjaq.kr/21/57", title="제21회 수애기배 전국마스터즈 수영대회 참가신청 기간 연장 안내",
    text="1. 참가 신청 기간 연장 2. 유아부 경기 안내", posted_at="2026-11-18",
    previous_end="2026-11-18", registration_end="2026-11-19",
    previous_deadline="2026-11-18T18:00:00+09:00", deadline="2026-11-19T18:00:00+09:00",
)


class SwimmingNoticeMatchTests(TestCase):
    def assert_unresolved(self, *notices, page=_PAGE):
        notice, reason = select_notice(page, notices)
        self.assertIsNone(notice)
        self.assertTrue(reason)

    def test_jeju_same_edition_despite_whitespace_and_unrelated_section(self):
        self.assertEqual(select_notice(_PAGE, [_NOTICE]), (_NOTICE, ""))
        self.assertEqual(superseded_ends(_PAGE, [_NOTICE], _NOTICE), ("2026-11-18",))
        dated = replace(_NOTICE, title="[중요] 2026년 " + _NOTICE.title, event_date="2026-12-06")
        self.assertEqual(select_notice(_PAGE, [dated]), (dated, ""))

    def test_link_cannot_override_different_edition_year_host_title_or_dates(self):
        related = replace(_NOTICE, target_urls=(_PAGE.url,))
        for other in (
            replace(related, title=related.title.replace("제21회", "제20회")),
            replace(related, title=related.title.replace("전국", "전도")),
            replace(related, title="2025 " + related.title),
            replace(related, url="https://www.korswim.co.kr/21/57"),
            replace(related, event_date="2026-12-07"),
            replace(related, target_urls=("https://www.kjaq.kr/41/14",)),
            replace(_NOTICE, posted_at="2025-11-18"),
            replace(related, posted_at="2025-11-18"),
            replace(_NOTICE, title=_NOTICE.title.replace("제21회", "")),
        ):
            with self.subTest(other=other):
                self.assertEqual(select_notice(_PAGE, [other]), (None, ""))

    def test_generic_headline_requires_an_unambiguous_direct_link(self):
        generic = replace(_NOTICE, title="참가 신청 마감 연장 안내")
        self.assertEqual(select_notice(_PAGE, [generic]), (None, ""))
        linked = replace(generic, target_urls=(_PAGE.url,))
        self.assertEqual(select_notice(_PAGE, [linked]), (linked, ""))
        self.assert_unresolved(replace(linked, target_urls=(_PAGE.url, "https://www.kjaq.kr/41/14")))

    def test_division_and_additional_registration_do_not_change_entire_race(self):
        self.assert_unresolved(replace(_NOTICE, division="성인부"))
        self.assert_unresolved(replace(_NOTICE, title=_PAGE.title + " (유아부) 참가 신청 연장 안내"))
        self.assert_unresolved(replace(_NOTICE, title=_PAGE.title + " 추가 접수 연장"))
        self.assert_unresolved(_NOTICE, page=replace(_PAGE, registration_conflict=True))
        applications = ("https://www.kjaq.kr/41/13", "https://www.kjaq.kr/41/15")
        self.assert_unresolved(replace(_NOTICE, target_urls=applications[:1]),
                               page=replace(_PAGE, evidence_urls=applications))

    def test_unknown_order_missing_deadline_or_out_of_range_never_replaces_listing(self):
        for other in (
            replace(_NOTICE, registration_end=None, deadline=None),
            replace(_NOTICE, registration_end="2026-12-06", deadline=None),
            replace(_NOTICE, registration_end="2026-11-09", deadline=None, posted_at="2026-11-01"),
            replace(_NOTICE, posted_at=None),
            replace(_NOTICE, posted_at="2026-11-21"),
            replace(_NOTICE, deadline="2026-11-20T18:00:00+09:00"),
            replace(_NOTICE, reason="마감이 불명확함"),
        ):
            with self.subTest(other=other):
                self.assert_unresolved(other)

    def test_same_day_without_order_or_conflicting_times_requires_review(self):
        timed = replace(_NOTICE, posted_at="2026-11-18T09:00:00+09:00")
        self.assert_unresolved(_NOTICE, replace(timed, registration_end="2026-11-20", deadline=None))
        self.assert_unresolved(timed, replace(timed, deadline="2026-11-19T20:00:00+09:00"))
        self.assertEqual(select_notice(_PAGE, [_NOTICE, _NOTICE]), (_NOTICE, ""))

    def test_later_explicit_correction_can_be_shorter_and_retains_the_original_deadlines(self):
        earlier = replace(_NOTICE, posted_at="2026-11-18T10:00:00+09:00")
        later = replace(earlier, title=_PAGE.title + " 접수 기한 정정 안내", url="https://www.kjaq.kr/21/54",
                        posted_at="2026-11-18T16:00:00+09:00", previous_end=earlier.registration_end,
                        previous_deadline=earlier.deadline, registration_end="2026-11-18",
                        deadline="2026-11-18T20:00:00+09:00")
        for group in ([later, earlier], [earlier, later]):
            self.assertEqual(select_notice(_PAGE, group), (later, ""))
            self.assertEqual(superseded_ends(_PAGE, group, later), ("2026-11-19",))
        self.assert_unresolved(earlier, replace(later, title=earlier.title))
        self.assert_unresolved(earlier, replace(later, title=earlier.title, text="접수 내용 수정 불가"))
        self.assert_unresolved(earlier, replace(later, reason="정정 시각 불명"))

    def test_explicit_shorter_correction_after_extension_uses_immediately_preceding_notice(self):
        correction = replace(_NOTICE, title=_PAGE.title + " 신청 마감일 변경 안내",
                             posted_at="2026-11-18T16:00:00+09:00", previous_end=None, previous_deadline=None,
                             registration_end="2026-11-18", deadline="2026-11-18T20:00:00+09:00")
        first = replace(_NOTICE, posted_at="2026-11-17", previous_end=None, previous_deadline=None)
        self.assertEqual(select_notice(_PAGE, [correction, first]), (correction, ""))
        self.assertEqual(superseded_ends(_PAGE, [correction, first], correction), ("2026-11-19",))

    def test_earlier_deadlines_must_form_an_unbroken_chain(self):
        first = replace(_NOTICE, posted_at="2026-11-16", previous_end="2026-11-15", registration_end="2026-11-18",
                        previous_deadline=None, deadline=_NOTICE.previous_deadline)
        self.assertEqual(superseded_ends(_PAGE, [first, _NOTICE], _NOTICE), ("2026-11-18", "2026-11-15"))
        unmatched = replace(first, registration_end="2026-11-17", deadline=None)
        self.assertEqual(superseded_ends(_PAGE, [unmatched, _NOTICE], _NOTICE), ("2026-11-18",))
        self.assertEqual(superseded_ends(_PAGE, [first, _NOTICE], first), ())
