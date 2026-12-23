from typing import Any

from django import template
from unfold.templatetags.unfold_list import result_list

from core.admin_labels import APP_NAMES, FIELD_NAMES, MODEL_NAMES

register = template.Library()


@register.simple_tag
def breadcrumb(request: Any, title: Any, position: int) -> Any:
    view = getattr(request.resolver_match, 'func', None)
    model_admin = getattr(view, 'model_admin', None)
    if model_admin and position == 1:
        return APP_NAMES.get(model_admin.opts.app_label, title)
    if model_admin and position == 2:
        return MODEL_NAMES.get(model_admin.opts.label, title)
    return title


@register.inclusion_tag('admin/change_list_results.html', takes_context=True)
def korean_results(context: Any, cl: Any) -> dict[str, Any]:
    data: dict[str, Any] = result_list(context, cl)
    for field, header in zip(cl.list_display, data['result_headers']):
        if field == '__str__':
            header['text'] = cl.opts.verbose_name
        elif field in FIELD_NAMES and str(header['text']).isascii():
            header['text'] = FIELD_NAMES[field]
    return data


@register.filter
def filter_labels(choices: list[dict[str, Any]], spec: Any) -> list[dict[str, Any]]:
    from races.forms import SOURCE_CHOICES, SPORT_CHOICES
    from races.models import RacePendingChange

    field = getattr(spec, 'field_path', '')
    if field == 'bucket':
        from races.review_mail import _BUCKETS
        labels = _BUCKETS
    elif field == 'field_name':
        labels = RacePendingChange.FIELD_LABELS
    elif field == 'sport':
        labels = dict(SPORT_CHOICES)
    elif field == 'source':
        labels = dict(SOURCE_CHOICES)
    else:
        return choices
    for choice in choices:
        value, sep, count = str(choice['display']).partition(' (')
        if value in labels:
            choice['display'] = labels[value] + sep + count
    return choices
