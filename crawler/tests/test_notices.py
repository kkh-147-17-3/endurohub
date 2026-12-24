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
