import json
from collections.abc import Iterator
from typing import Any

from django.template.loader import render_to_string

from .models import RacePendingChange


LABELS = {
    'name': '이름', 'distance_meter': '거리', 'fee': '참가비', 'start_time': '출발 시간',
    'cutoff': '제한 시간', 'fee_options': '참가비 옵션', 'price': '금액', 'general': '일반 참가',
    'giveaways': '기념품', 'type': '유형', 'label': '단계', 'start': '시작', 'end': '마감',
}


def _cell(key: str, value: Any) -> str:
    if value is None:
        return '—'
    if isinstance(value, bool):
        return '예' if value else '아니요'
    if isinstance(value, list):
        separator = '\n' if any(isinstance(item, dict) for item in value) else ', '
        return separator.join(_cell(key, item) for item in value) or '없음'
    if isinstance(value, dict):
        return ' · '.join(f'{LABELS.get(k, k)}: {_cell(k, v)}' for k, v in value.items()) or '없음'
    if key in ('fee', 'price', 'distance_meter') and isinstance(value, (int, float)):
        return f'{value:,}{"m" if key == "distance_meter" else "원"}'
    return str(value)


def _decode(raw: Any) -> Any:
    if not isinstance(raw, str):
        return raw
    try:
        return json.loads(raw or 'null')
    except (ValueError, RecursionError):
        return raw


Record = dict[str, Any]


def _records(value: Any) -> list[Record]:
    if value is None:
        return []
    items = value if isinstance(value, list) else [value]
    return [item if isinstance(item, dict) else {'내용': item} for item in items]


def _changed_courses(old: list[Record], new: list[Record]) -> tuple[list[Record], list[Record]]:
    # 같은 출발 조가 중복될 수 있어 일치하는 항목을 하나씩만 제외한다.
    remaining = new.copy()
    changed = []
    for course in old:
        if course in remaining:
            remaining.remove(course)
        else:
            changed.append(course)
    return changed, remaining


def _pairs(old: list[Record], new: list[Record], courses: bool) -> Iterator[tuple[Record | None, Record | None]]:
    remaining = new.copy()
    matched: dict[int, Record] = {}
    # 같은 종목의 출발 조가 여러 개면 동일 시각을 먼저 짝지어 순서 변경을 구분한다.
    if courses:
        for same_start in (True, False):
            for position, before in enumerate(old):
                if position in matched or not before.get('name') or before.get('distance_meter') is None:
                    continue
                for index, item in enumerate(remaining):
                    if same_start and item.get('start_time') != before.get('start_time'):
                        continue
                    if item.get('name') == before['name'] and item.get('distance_meter') == before['distance_meter']:
                        matched[position] = remaining.pop(index)
                        break
    for position, before in enumerate(old):
        yield before, matched.get(position)
    for item in remaining:
        yield None, item


def comparison_data(field: str, before_value: Any, after_value: Any) -> dict[str, Any] | None:
    if field not in RacePendingChange.JSON_FIELDS:
        return None
    values = [_decode(before_value), _decode(after_value)]
    if not any(isinstance(items, list) for items in values):
        return None
    old, new = (_records(value) for value in values)
    courses = field == 'distances'
    empty_old, empty_new = not old, not new
    if courses:
        old, new = _changed_courses(old, new)
    labels = {**LABELS, 'name': '종목'} if courses else LABELS
    keys = {key for item in old + new for key in item} or {'내용'}
    columns = [key for key in labels if key in keys] + sorted(keys - labels.keys())
    rows = [
        [(_cell(key, before.get(key)) if before is not None else None,
          _cell(key, after.get(key)) if after is not None else None) for key in columns]
        for before, after in _pairs(old, new, courses)
    ]
    return {
        'headers': [labels.get(key, key) for key in columns],
        'rows': rows, 'empty_old': empty_old, 'empty_new': empty_new,
    }


def comparison_table(change: RacePendingChange) -> str | None:
    data = comparison_data(change.field_name, change.old_value, change.new_value)
    if data is None:
        return None
    if change.field_name == 'distances' and not data['rows']:
        return '변경된 종목 없음'
    return render_to_string('admin/races/pending_comparison.html', {'field': change.field_label, **data})
