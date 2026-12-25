from crawler.notices import observe


def test_deadline_announcement_does_not_close_registration_early():
    payload = {}
    observe(payload, "참가 접수 마감", "접수 마감 2027년 2월 12일 12시 예정", "https://example.org/news", None)
    assert payload["registrationEndTime"] == "12:00"
    assert "registrationState" not in payload
    closed = {}
    observe(closed, "참가 접수 조기 마감 확정", "", "https://example.org/news", None)
    assert closed["registrationState"] == "closed"


def test_reopened_general_registration_wins_over_previous_closure_for_review():
    payload = {}
    observe(payload, "참가자 재접수 안내", "", "https://example.org/new", None)
    observe(payload, "참가 접수 조기 마감 확정", "", "https://example.org/old", None)
    assert payload["registrationState"] == "open"
    assert payload["noticeUrl"] == "https://example.org/new"



def test_category_cancellation_is_a_review_notice_only():
    payload = {}
    observe(payload, "5km 부문 취소 안내", "", "https://example.org/5k", None)
    assert payload == {"reviewNotices": ["5km 부문 취소 안내"]}


def test_whole_event_cancellation_has_priority_over_registration_and_refund():
    from crawler import notices

    for title in ("2026 코리아 시즌 레이스 대회 개최 취소 및 전액 환불 안내", "광주 무등산트레일<대회취소>"):
        assert notices.CHANGE.search(title)
        payload = {"registrationState": "closed"}
        observe(payload, title, "", "https://example.org/cancel", None)
        assert payload == {"cancellation": title, "noticeUrl": "https://example.org/cancel"}
        observe(payload, "참가 접수 조기 마감 확정", "", "https://example.org/old", None)
        assert "registrationState" not in payload

    for title in ("대회 참가 취소 및 환불", "5km 부문 취소", "대회 개최 취소 시 환불 안내", "지난 대회 취소 문의",
                  "대회 개최 취소가 아닙니다", "대회 취소 가능성 안내", "대회 취소 철회", "10km 종목 대회 개최 취소"):
        payload = {}
        observe(payload, title, "", "https://example.org/news", None)
        assert "cancellation" not in payload, title


def test_individual_refund_or_contingency_instructions_are_not_an_event_cancellation():
    for title in ("대회 취소 신청 방법", "대회 취소 및 환불 규정", "대회 취소 접수 마감", "대회 개최 취소에 대비하여",
                  "우천시 대회취소 기준", "대회 취소 신청서", "대회 취소를 요청합니다", "대회취소 FAQ",
                  "폭설이면 대회 개최 취소", "대회 취소되지 않습니다", "대회 취소 안내 취소합니다"):
        payload = {}
        observe(payload, title, "", "https://race.example/notice", None)
        assert "cancellation" not in payload, title
    payload = {}
    observe(payload, "폭설로 인한 2027 한빛마라톤 대회 개최 취소 및 전액 환불 안내", "",
            "https://race.example/notice", None)
    assert "cancellation" in payload
