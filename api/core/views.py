from typing import Any
from uuid import UUID

from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from .analytics import BROWSER_EVENTS, SESSION_COOKIE, track
from .models import AnalyticsEvent
from .utils import is_bot_request

RECOMMENDATION_EVENTS = {'recommendation_impression', 'recommendation_click', 'recommendation_arrival'}
FIRST_CARD_FIELDS = (
    'experiment', 'variant', 'eligible', 'scope', 'sort', 'list_id', 'source_id', 'original_position',
)

ALLOWED_EVENT_TYPES = BROWSER_EVENTS | {
    'outbound_click',
    'share',
    'tool_use',
    'calendar_view',
    *RECOMMENDATION_EVENTS,
}

MAX_PROPERTIES_SIZE = 20


def _canonical_uuid(value: Any) -> bool:
    if not isinstance(value, str) or len(value) != 36:
        return False
    try:
        return str(UUID(value)) == value
    except ValueError:
        return False


def _valid_first_card_event(event_type: str, item_id: Any, props: dict[str, Any]) -> bool:
    source_id = props.get('source_id')
    original = props.get('original_position')
    days_left = props.get('days_left')
    eligible, scope, order = props.get('eligible'), props.get('scope'), props.get('sort')
    return (
        props.get('experiment') == 'detail_first_v1'
        and props.get('surface') == 'detail' and props.get('strategy') in ('related', 'nearby')
        and props.get('variant') in ('A', 'B')
        and type(eligible) is bool and scope in ('all', 'nearby') and order in ('recommended', 'deadline', 'date')
        and (not eligible or (props.get('strategy') == 'related' and scope == 'all' and order == 'recommended'))
        and isinstance(item_id, str)
        and isinstance(source_id, str) and 0 < len(source_id) <= 19
        and source_id.isascii() and source_id.isdigit() and int(source_id) > 0
        and type(original) is int and 1 <= original <= 9
        and ('days_left' not in props or (type(days_left) is int and days_left >= 0))
        and _canonical_uuid(props.get('list_id'))
        and (event_type == 'recommendation_impression' or _canonical_uuid(props.get('click_id')))
    )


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
                # The expanded detail list mixes up to 3 nearby and 6 related races.
                max_position = 9 if surface == 'detail' and strategy in ('related', 'nearby') else 6
                if (
                    not session_id or len(session_id) > 64 or is_bot_request(request)
                    or item_type != 'race' or not str(item_id).isascii() or not str(item_id).isdigit()
                    or not 0 < len(str(item_id)) <= 19 or type(position) is not int or not 1 <= position <= max_position
                    or (surface, strategy) not in (
                        ('home', 'popular'), ('home', 'personalized'),
                        ('detail', 'related'), ('detail', 'next_edition'), ('detail', 'nearby'),
                    )
                ):
                    continue
                placement = {'surface': surface, 'strategy': strategy, 'position': position}
                if 'experiment' in properties:
                    if not _valid_first_card_event(event_type, item_id, properties):
                        continue
                    placement.update({key: properties[key] for key in FIRST_CARD_FIELDS})
                    if 'days_left' in properties:
                        placement['days_left'] = properties['days_left']
                    if event_type != 'recommendation_impression':
                        placement['click_id'] = properties['click_id']
                elif event_type == 'recommendation_arrival':
                    continue
                recommendations.append(AnalyticsEvent(
                    event_type=event_type, session_id=session_id, item_type='race', item_id=str(item_id),
                    properties=placement,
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
