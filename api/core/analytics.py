import logging
import threading
from typing import Any

from django.contrib.auth.models import User
from django.db import connection
from django.http import HttpRequest

from .models import AnalyticsEvent
from .utils import hash_ip, is_bot_request

logger = logging.getLogger(__name__)

SESSION_COOKIE = 'ehub_sid'
RACE_ACTIONS = {
    'edition_view': '다음 회차 노출',
    'edition_click': '다음 회차 선택',
    'past_official': '지난 대회 공식 사이트 선택',
    'past_recap': '지난 대회 후기 선택',
    'plan_view': '구간표 만들기 노출',
    'plan_open': '구간표 열기',
    'plan_result': '목표 입력 후 구간표 확인',
    'plan_save': '구간표 다운로드 시작',
    'plan_copy': '구간표 복사',
    'plan_share': '구간표 기기 공유',
    'compare_open': '비교표 열기',
    'compare_copy': '비교 링크 복사',
    'compare_share': '비교표 기기 공유',
    'compare_received': '공유된 비교표 열람',
}
BROWSER_ACTIONS = (
    *RACE_ACTIONS, 'guest_favorite_add', 'guest_favorite_import', 'calendar_expand_search',
    'registration_schedule_click', 'register_click',
)
BROWSER_EVENTS = frozenset({'page_view', *BROWSER_ACTIONS})


def _get_session_id(request: HttpRequest | None) -> str:
    if request is None:
        return ''
    # Try cookie first, then X-Session-Id header (from SvelteKit SSR)
    return (
        request.COOKIES.get(SESSION_COOKIE, '')
        or request.META.get('HTTP_X_SESSION_ID', '')
    )


def track(event_type: str, request: HttpRequest | None = None,
          properties: dict[str, Any] | None = None, user: User | None = None,
          item_id: str = '', item_type: str = '') -> None:
    """비즈니스 이벤트를 비동기로 기록한다. 뷰 응답 속도에 영향을 주지 않는다.

    크롤러/봇 요청은 기록하지 않는다. 봇은 쿠키를 유지하지 않아 매 요청마다
    새 session_id가 발급되므로, 기록하면 분석 데이터가 1회성 세션으로 오염된다.
    """
    if is_bot_request(request):
        return

    session_id = _get_session_id(request)
    if event_type in BROWSER_EVENTS:
        # 순 브라우저 집계에는 로그인 계정, IP, 페이지 URL이나 개별 대회 정보가 필요 없다.
        session_id = session_id.strip()
        if not session_id:
            return
        ip = item_id = item_type = ''
        user = None
        detail = event_type == 'page_view' and (properties or {}).get('section') == 'race_detail'
        properties = {'section': 'race_detail'} if detail else {}
    else:
        ip = hash_ip(request) if request else ''
        if user is None and request and hasattr(request, 'user'):
            u = request.user
            if u and u.is_authenticated:
                user = u

    _item_id = str(item_id) if item_id else ''
    _item_type = str(item_type) if item_type else ''

    def _save() -> None:
        try:
            AnalyticsEvent.objects.create(
                event_type=event_type,
                properties=properties or {},
                ip_hash=ip,
                user=user,
                item_id=_item_id,
                item_type=_item_type,
                session_id=session_id,
            )
        except Exception:
            logger.warning('Failed to save analytics event', extra={
                'event_type': event_type,
            })
        finally:
            # Django only closes connections at the end of a request, never for our own threads.
            connection.close()

    threading.Thread(target=_save, daemon=True).start()
