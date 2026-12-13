from typing import Any

from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from .analytics import BROWSER_EVENTS, SESSION_COOKIE, track
from .models import AnalyticsEvent
from .utils import is_bot_request

RECOMMENDATION_EVENTS = {'recommendation_impression', 'recommendation_click'}

ALLOWED_EVENT_TYPES = BROWSER_EVENTS | {
    'outbound_click',
    'share',
    'tool_use',
    'calendar_view',
    *RECOMMENDATION_EVENTS,
}

MAX_PROPERTIES_SIZE = 20


class EventTrackView(APIView):
    """POST /api/v1/events/ — 프론트엔드 이벤트를 AnalyticsEvent 테이블에 기록한다."""

    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        events = request.data if isinstance(request.data, list) else [request.data]

        if len(events) > 10:
            return Response(
                {'error': 'Maximum 10 events per request.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        saved = 0
        recommendations: list[AnalyticsEvent] = []
        session_id = request.COOKIES.get(SESSION_COOKIE, '').strip()
        for event in events:
            if not isinstance(event, dict):
                continue
            event_type = event.get('event_type') or event.get('eventType')
            if not isinstance(event_type, str) or event_type not in ALLOWED_EVENT_TYPES:
                continue

            properties = event.get('properties', {})
            if not isinstance(properties, dict) or len(properties) > MAX_PROPERTIES_SIZE:
                continue

            item_id = properties.pop('item_id', '') or ''
            item_type = properties.pop('item_type', '') or ''
            if event_type in RECOMMENDATION_EVENTS:
                surface = properties.get('surface')
                strategy = properties.get('strategy')
                position = properties.get('position')
                if (
                    not session_id or len(session_id) > 64 or is_bot_request(request)
                    or item_type != 'race' or not str(item_id).isascii() or not str(item_id).isdigit()
                    or not 0 < len(str(item_id)) <= 19 or type(position) is not int or not 1 <= position <= 6
                    or (surface, strategy) not in (
                        ('home', 'popular'), ('home', 'personalized'),
                        ('detail', 'related'), ('detail', 'next_edition'), ('detail', 'nearby'),
                    )
                ):
                    continue
                # Store only the public race ID, placement and browser ID used by the report.
                recommendations.append(AnalyticsEvent(
                    event_type=event_type, session_id=session_id, item_type='race', item_id=str(item_id),
                    properties={'surface': surface, 'strategy': strategy, 'position': position},
                ))
                continue
            track(event_type, request, properties,
                  item_id=item_id, item_type=item_type)
            saved += 1

        # An impression and its click can arrive in one beacon. Preserve their
        # order instead of racing a separate background thread per event.
        if recommendations:
            AnalyticsEvent.objects.bulk_create(recommendations)
            saved += len(recommendations)
        return Response({'saved': saved}, status=status.HTTP_202_ACCEPTED)
