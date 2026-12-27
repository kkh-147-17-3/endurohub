import base64
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from django.conf import settings

from races.services.monthly_cover import monthly_cover_prompt, render_monthly_cover


class WordPressCoverError(Exception):
    pass


def generate_wordpress_cover(year: int, month: int, sports: list[str], slug: str) -> Path:
    key = settings.LLM_API_KEY.strip()
    if settings.LLM_PROVIDER != 'openai' or not key:
        raise WordPressCoverError('대표 이미지 자동 생성에는 OpenAI LLM_API_KEY가 필요합니다. --cover로 파일을 지정할 수 있습니다.')

    base_url = settings.LLM_BASE_URL.rstrip('/')
    try:
        parsed = urlsplit(base_url)
        if parsed.scheme != 'https' or not parsed.hostname or any(
            (parsed.username, parsed.password, parsed.query, parsed.fragment)
        ):
            raise ValueError
    except ValueError:
        raise WordPressCoverError('이미지 생성에는 HTTPS LLM_BASE_URL을 사용하거나 --cover로 파일을 지정하세요.') from None

    try:
        response = httpx.post(
            f'{base_url}/images/generations',
            headers={'Authorization': f'Bearer {key}'},
            json={
                'model': settings.WORDPRESS_IMAGE_MODEL,
                'prompt': monthly_cover_prompt(month, sports),
                'size': '1536x864',
                'output_format': 'webp',
            },
            timeout=180,
            follow_redirects=False,
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise WordPressCoverError(
            f'OpenAI 대표 이미지 생성 실패 (HTTP {exc.response.status_code}). '
            '키의 이미지 생성 권한과 모델을 확인하거나 --cover로 파일을 지정하세요.'
        ) from None
    except httpx.RequestError:
        raise WordPressCoverError('OpenAI 이미지 API 연결에 실패했습니다. 잠시 후 다시 실행하거나 --cover를 사용하세요.') from None

    try:
        image = base64.b64decode(response.json()['data'][0]['b64_json'], validate=True)
        if not image:
            raise ValueError
    except (KeyError, IndexError, TypeError, ValueError):
        raise WordPressCoverError('이미지 API 응답에 사용할 수 있는 이미지가 없습니다. --cover로 파일을 지정할 수 있습니다.') from None

    folder = Path(settings.BASE_DIR) / 'storage' / 'blog-posts'
    cover = folder / f'{slug}.webp'
    try:
        render_monthly_cover(image, year, month, cover)
    except ValueError as exc:
        raise WordPressCoverError(str(exc)) from exc
    return cover
