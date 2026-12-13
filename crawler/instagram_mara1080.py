"""Public KMA event metadata for Instagram links. Never fetch a URL from a response."""

from datetime import datetime
import json
import re

import requests

from .official_source import OfficialPage


_EVENT = re.compile(r"https://mara1080\.com/event/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})")
_API = "https://user-api.mara1080.com/api/v1/public/event/"
# The public guide displays images only. Pin reviewed artwork to its own event, never a CDN wildcard.
_POSTERS = {
    "3dfc6737-6633-40a0-bffb-0d07c69d638a": (
        "https://cdn.mara1080.com/IMAGE/EVENT/58692cb1-01e5-4113-845d-66614406c1fd_"
        "%EB%8C%80%ED%9A%8C%EC%9A%94%EA%B0%95.jpg"
    ),
}
_LIMIT = 256 * 1024


def is_official_poster(url: str) -> bool:
    return url in _POSTERS.values()


def _read_json(session: requests.Session, endpoint: str) -> object:
    with session.get(endpoint, stream=True, timeout=(5, 15), allow_redirects=False) as response:
        mime = response.headers.get("Content-Type", "").split(";")[0].strip().lower()
        if response.status_code != 200 or mime != "application/json":
            raise ValueError("전국마라톤협회 대회 정보 응답 오류")
        data = bytearray()
        for chunk in response.iter_content(32768):
            if len(data) + len(chunk) > _LIMIT:
                raise ValueError("전국마라톤협회 대회 정보 크기 초과")
            data.extend(chunk)
        return json.loads(data.decode("utf-8"))


def _day(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}", value):
        raise ValueError("전국마라톤협회 날짜 형식 오류")
    return datetime.fromisoformat(value).date().isoformat()


def _label(value: object) -> bool:
    return (isinstance(value, str) and 0 < len(value.strip()) <= 150 and value.isprintable()
            and not re.search(r"[:<>]|https?://|www\.", value, re.I))


def read_event(url: str, session: requests.Session) -> OfficialPage | None:
    """Read the same public metadata as the event page. Eligibility requires separate evidence."""
    match = _EVENT.fullmatch(url)
    if not match:
        return None
    identifier = match[1]
    endpoint = _API + identifier
    try:
        result = _read_json(session, endpoint)
        info = result.get("eventInfo") if isinstance(result, dict) else None
        if (not isinstance(info, dict) or info.get("id") != identifier or info.get("eventsPageUrl") != url
                or info.get("eventType") != "KMA" or info.get("visibleStatus") != "OPEN"):
            return None
        title, location = info.get("nameKr"), info.get("region")
        if not _label(title) or not _label(location) or "마라톤" not in title:
            return None
        event_date = _day(info.get("startDate"))
        deadline = _day(info["registDeadline"]) if info.get("registDeadline") is not None else None
        if deadline and deadline > event_date:
            return None
        images = ()
        evidence = [endpoint]
        if poster := _POSTERS.get(identifier):
            outline = _read_json(session, endpoint + "/event-outline-images")
            if (not isinstance(outline, list) or len(outline) != 1 or not isinstance(outline[0], dict)
                    or outline[0].get("mediaType") != "IMAGE" or outline[0].get("imageUrl") != poster):
                return None
            images = (poster,)
            evidence.append(url + "/guide/overview")
    except (ValueError, RecursionError, requests.RequestException):
        return None

    lines = [f"대회명 {title}", f"대회일시 {event_date}", f"장소 {location}"]
    if deadline:
        lines.append(f"접수 마감일 {deadline}")
    distances = result.get("distances")
    if isinstance(distances, list) and 0 < len(distances) <= 25 and all(map(_label, distances)):
        lines.append("종목 " + ", ".join(distances))
    # Payment deadlines and package prices do not establish a registration window or course fee.
    return OfficialPage(
        discipline="marathon", organizer="전국마라톤협회", url=url, title=title, text="\n".join(lines),
        event_date=event_date, location=location, registration_end=deadline,
        status="open" if info.get("eventStatus") == "OPEN" else "unknown",
        evidence_urls=tuple(evidence), image_urls=images,
    )
