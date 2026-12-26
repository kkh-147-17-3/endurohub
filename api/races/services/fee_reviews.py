"""Compare the terms of an organizer's course fees without rewriting saved labels."""
import json
import re
from dataclasses import dataclass
from typing import Any

from .course_labels import course_key


_GENERAL = re.compile(r'(?:일반|기본)(?:\s*참가비?)?')


def single_general(options: Any) -> bool:
    if not isinstance(options, list) or len(options) != 1 or not isinstance(options[0], dict):
        return False
    opt = options[0]
    return (opt.get('general') is True and isinstance(opt.get('name'), str)
            and bool(_GENERAL.fullmatch(opt['name'].strip())))


def general_alias(old: Any, new: Any) -> bool:
    """Only interchangeable names of a single unrestricted choice are aliases."""
    return (single_general(old) and single_general(new)
            and {**new[0], 'name': old[0]['name']} == old[0])


def same_options(old: Any, new: Any) -> bool:
    """Keep the original display order when every named choice is unchanged."""
    if general_alias(old, new):
        return True
    if not isinstance(old, list) or not isinstance(new, list) or len(old) != len(new):
        return False
    if any(not isinstance(o, dict) or not isinstance(o.get('name'), str) for o in old + new):
        return False
    choices = {o['name']: o for o in old}
    return len(choices) == len(old) and choices == {o['name']: o for o in new}


def same_proposal(recorded: str | None, observed: list[dict[str, Any]]) -> bool:
    """An editor's decision also covers equivalent spellings of the exact same offer."""
    try:
        prior = json.loads(recorded or '')
    except (ValueError, TypeError):
        return False
    if not isinstance(prior, list) or len(prior) != len(observed):
        return False
    for old, new in zip(prior, observed):
        if old == new:
            continue
        if (not isinstance(old, dict) or not same_options(old.get('fee_options'), new.get('fee_options'))
                or old != {**new, 'fee_options': old['fee_options']}):
            return False
    return True


def _terms(row: dict[str, Any]) -> dict[str, bool] | None:
    """Only compare complete choices with a consistent, generally available price."""
    fee = row.get('fee')
    if type(fee) is not int or fee <= 0:
        return None
    if 'fee_options' not in row:
        return {'일반': True}
    options = row['fee_options']
    if not isinstance(options, list) or not options:
        return None
    terms: dict[str, bool] = {}
    public = []
    for option in options:
        if not isinstance(option, dict) or set(option) - {'name', 'price', 'general', 'giveaways'}:
            return None
        name, price, general = option.get('name'), option.get('price'), option.get('general')
        if (not isinstance(name, str) or not name.strip() or name in terms
                or type(price) is not int or price <= 0 or not isinstance(general, bool)):
            return None
        terms[name] = general
        if general:
            public.append(price)
    if not public or min(public) != fee:
        return None
    return {'일반': True} if single_general(options) else terms


def retain_published_fee(old: dict[str, Any], new: dict[str, Any]) -> bool:
    """Prices and gifts can await review while the existing choices remain applicable."""
    terms = _terms(old)
    return terms is not None and terms == _terms(new)


def reviewed_prices(pair: tuple[list[Any], list[Any]], *, approved: bool = False) -> dict[str, dict[str, Any]]:
    """Match both snapshots by unique course. Return price fields only, never unconfirmed times."""
    old, new = pair

    def by_course(rows: list[Any]) -> dict[str, list[dict[str, Any]]]:
        result: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            if isinstance(row, dict) and isinstance(row.get('name'), str):
                result.setdefault(course_key(row['name']), []).append(row)
        return result

    current, proposed = by_course(old), by_course(new)
    kept: dict[str, dict[str, Any]] = {}
    for key, records in current.items():
        updates = proposed.get(key, [])
        if len(records) != 1 or len(updates) != 1:
            continue
        existing, wanted = records[0], updates[0]
        published = wanted if approved else existing
        if retain_published_fee(published, wanted):
            kept[key] = {k: published[k] for k in ('fee', 'fee_options') if k in published}
    return kept


def alias_repair(proof: dict[str, Any], pair: tuple[list[Any], list[Any]]) -> dict[str, Any] | None:
    """Restore the exact name-only evidence produced by the legacy writer. Never repair part of a ticket."""
    old, new = pair
    if len(old) != len(new):
        return None
    seen = set()
    restore = {}
    for before, after in zip(old, new):
        if not isinstance(before, dict) or not isinstance(before.get('name'), str):
            return None
        key = course_key(before['name'])
        if not key or key in seen:
            return None
        seen.add(key)
        if before == after:
            continue
        if (not isinstance(after, dict) or not general_alias(before.get('fee_options'), after.get('fee_options'))
                or not retain_published_fee(before, after)
                or before != {**after, 'fee_options': before['fee_options']}):
            return None
        restore[key] = {'fee': before['fee'], 'fee_options': before['fee_options']}
    disputed = proof.get('disputed')
    if (not restore or not isinstance(disputed, list) or not all(isinstance(k, str) for k in disputed)
            or len(disputed) != len(restore) or set(restore) != {course_key(k) for k in disputed}
            or not isinstance(proof.get('courses'), list)):
        return None
    courses = []
    for row in proof['courses']:
        if not isinstance(row, dict) or not isinstance(row.get('name'), str):
            return None
        key = course_key(row['name'])
        if key not in seen or (key in restore and set(row) != {'name'}):
            return None
        seen.remove(key)
        courses.append({**row, **restore.pop(key, {})})
    if restore:
        return None
    repaired = {**proof, 'courses': courses}
    del repaired['disputed'], repaired['proposal']
    return repaired


@dataclass
class FeeVisibility:
    confirmed: dict[str, dict[str, Any]]
    hidden: set[str]

    def courses(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        result = []
        for row in rows:
            key = course_key(row['name'])
            if key in self.hidden:
                row = {k: v for k, v in row.items() if k not in ('fee', 'fee_options')}
            elif key in self.confirmed:
                row = {**row, **self.confirmed[key]}
            result.append(row)
        return result
