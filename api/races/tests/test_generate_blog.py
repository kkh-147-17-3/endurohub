import base64
import json
from datetime import date
from io import BytesIO, StringIO
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx
import pytest
from bs4 import BeautifulSoup, Tag
from django.core.management import call_command
from django.core.management.base import CommandError
from django.template.loader import render_to_string
from PIL import Image

from races.models import Race
from races.management.commands.generate_blog import monthly_schedule
from races.services.monthly_cover import monthly_cover_prompt, render_monthly_cover


WordPressFixture = tuple[list[httpx.Request], list[tuple[int, Any]]]
APRIL_HOME_META = {
    '_eh_home_title': '4월 마라톤 가이드',
    '_eh_home_excerpt': '4월 10일, 서울에서 만나는 마라톤. 코스는 10km입니다.',
}
APRIL_DRAFT = {
    'id': 81, 'status': 'draft', 'featured_media': 32, 'meta': APRIL_HOME_META, 'eh_monthly_seo_ready': True,
}


def select_tag(page: BeautifulSoup, selector: str) -> Tag:
    tag = page.select_one(selector)
    assert tag is not None, selector
    return tag


def test_monthly_guide_shows_official_logo_on_dark_header() -> None:
    html = render_to_string('races/monthly_guide.html', {'blog_url': 'https://blog.example.test'})
    page = BeautifulSoup(html, 'html.parser')
    logo = page.select_one('.eh-bar .eh-logo img')
    assert logo and logo['src'] == 'https://www.endurohub.kr/brand/endurohub-logo-reverse.svg'
    assert logo['alt'] == 'EnduroHub'


def test_photo_guide_links_every_week_and_race(race: Race) -> None:
    pending = Race.objects.create(title='미확정', slug='pending', race_date=date(2027, 4, 17),
                                  sport='running', schedule_under_review=True)
    context = monthly_schedule(2027, 4, {'running': [race, pending]}, None, None)
    html = render_to_string('races/monthly_guide.html', {
        **context, 'banner': 'https://blog.endurohub.kr/cover.webp', 'byline': '엔듀로허브',
    })
    page = BeautifulSoup(html, 'html.parser')
    assert [a.get_text(strip=True) for a in page.select('.eh-index a')] == ['10일', '일정 확인 필요']
    for link, heading in zip(page.select('.eh-index a'), page.select('h2'), strict=True):
        assert link['href'] == '#' + str(heading['id'])
        # Kadence's smooth scrolling replaces the URL without setting :target.
        assert 'scroll-ignore' in link.get_attribute_list('class')
    rows = page.select('.eh-race')
    assert [a.get_text(strip=True) for a in page.select('.eh-race a')] == [race.title, pending.title]
    assert '10km' in rows[0].get_text() and '17' not in rows[1].get_text()
    assert page.select('.eh-all')[0]['href'] == context['search_url']


def test_weekly_wordpress_guide_separates_unconfirmed_dates(race: Race, tmp_path: Path) -> None:
    for day, slug, review in [(11, 'sunday', False), (17, 'next', False), (18, 'pending', True)]:
        Race.objects.create(title=slug, slug=slug, race_date=date(2027, 4, day),
                            sport='trail_running', schedule_under_review=review)
    path = tmp_path / 'schedule.html'
    call_command('generate_blog', 2027, 4, '--output', str(path))
    html = path.read_text(encoding='utf-8')
    page = BeautifulSoup(html, 'html.parser')
    assert [h.get_text(strip=True) for h in page.select('h1')] == ['2027년 4월 대회 일정']
    assert page.select_one('.eh-guide .eh-hero h1') is not None
    assert len(page.select('.eh-guide .eh-race')) == 4
    assert select_tag(page, '.eh-pending').get_text() == '확인 중'
    assert [h.get_text(strip=True) for h in page.select('h2')] == [
        '4월 10일–11일', '4월 17일', '일정 확인 필요',
    ]
    assert '4월 18일' not in page.get_text() and '04.18' not in page.get_text()
    assert [a.get_text(strip=True) for a in page.select('a[href*="/races/"]')] == [
        race.title, 'sunday', 'next', 'pending',
    ]
    assert '토요일' in page.get_text() and '일요일' in page.get_text()
    assert '<!-- wp:heading ' in html and '<!-- wp:paragraph ' in html
    assert '마라톤 1개' in page.get_text() and '트레일러닝 3개' in page.get_text()


def test_guide_highlights_a_busy_date_only_when_known(race: Race, tmp_path: Path) -> None:
    output = tmp_path / 'guide.html'
    other = Race.objects.create(title='산길', slug='trail', race_date=race.race_date,
                                sport='trail_running', schedule_under_review=True)
    call_command('generate_blog', 2027, 4, '--output', str(output))
    assert '4월 10일 토요일에만 2개' not in output.read_text(encoding='utf-8')
    other.schedule_under_review = False
    other.save()
    call_command('generate_blog', 2027, 4, '--output', str(output))
    assert '4월 10일 토요일에만 2개' in output.read_text(encoding='utf-8')


def test_home_copy_highlights_busy_days_without_counting_cancelled_races() -> None:
    races = [
        Race(title=name, race_date=date(2027, 2, day), sport='running', status=status)
        for name, day, status in [
            ('2027 초코런', 14, 'upcoming'), ('한강런', 14, 'upcoming'),
            ('2027 대구마라톤', 28, 'upcoming'), ('정읍동학마라톤', 28, 'upcoming'),
            ('취소된 대회', 28, 'cancelled'),
        ]
    ]
    schedule = monthly_schedule(2027, 2, {'running': races}, 'running', None)
    assert schedule['home_title'] == '겨울 끝자락, 2월 마라톤 4선'
    assert schedule['home_excerpt'] == '14일 초코런부터 28일 대구마라톤까지. 14일과 28일엔 각각 2개 대회가 겹쳐요.'


def test_home_copy_uses_real_races_in_date_order_and_skips_unconfirmed_dates() -> None:
    def event(name: str, day: int, sport: str = 'running', pending: bool = False) -> Race:
        return Race(title=name, slug='race', race_date=date(2027, 1, day), sport=sport,
                    schedule_under_review=pending)

    groups = {
        'running': [event('제21회 여수해양마라톤', 10), event('2027 제11회 새해일출런', 1)],
        'trail_running': [event('스노우 트레일 런 태백 2027', 24, 'trail_running'),
                          event('미확정 트레일', 31, 'trail_running', True)],
    }
    schedule = monthly_schedule(2027, 1, groups, None, None)
    assert schedule['home_title'] == '새해 첫 도전, 1월 대회 4선'
    assert schedule['home_excerpt'] == '1일 새해일출런부터 24일 스노우 트레일 런 태백까지, 날짜별로 코스를 비교해 보세요.'
    assert schedule['title'] == '2027년 1월 대회 일정'


@pytest.fixture
def race(db: None) -> Race:
    return Race.objects.create(
        title='봄 <마라톤>', slug='봄-마라톤', race_date=date(2027, 4, 10),
        location='한강공원', region='서울', sport='running', distances=[{'name': '10km'}],
    )


@pytest.fixture
def cover(tmp_path: Path) -> Path:
    path = tmp_path / 'cover.jpg'
    Image.new('RGB', (16, 9), 'green').save(path)
    return path


@pytest.fixture
def wordpress(settings: Any, monkeypatch: pytest.MonkeyPatch) -> WordPressFixture:
    settings.WORDPRESS_BLOG_URL = 'https://blog.example.test'
    settings.WORDPRESS_APP_USERNAME = 'author'
    settings.WORDPRESS_APP_PASSWORD = 'test-password'
    requests: list[httpx.Request] = []
    responses: list[tuple[int, Any]] = []
    client_class = httpx.Client

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        status, payload = responses.pop(0)
        return httpx.Response(status, json=payload)

    monkeypatch.setattr(httpx, 'Client', lambda **kwargs: client_class(
        transport=httpx.MockTransport(respond), **kwargs,
    ))
    return requests, responses


def test_creates_draft_with_cover_and_schedule_category(
    race: Race, cover: Path, wordpress: WordPressFixture,
) -> None:
    requests, responses = wordpress
    responses.extend([
        (200, []), (200, [{'id': 7}]), (200, []), (201, {'id': 32}),
        (201, APRIL_DRAFT),
    ])
    output = StringIO()
    call_command('generate_blog', 2027, 4, '--wordpress', '--cover', str(cover), stdout=output)

    assert [(r.method, r.url.path) for r in requests] == [
        ('GET', '/wp-json/wp/v2/posts'), ('GET', '/wp-json/wp/v2/categories'),
        ('GET', '/wp-json/wp/v2/media'), ('POST', '/wp-json/wp/v2/media'),
        ('POST', '/wp-json/wp/v2/posts'),
    ]
    assert requests[0].url.params['slug'] == 'endurohub-races-2027-04'
    assert requests[1].url.params['slug'] == 'race-schedule'
    assert requests[3].headers['content-type'].startswith('multipart/form-data;')
    assert b'image/jpeg' in requests[3].content
    assert cover.read_bytes() in requests[3].content
    post = json.loads(requests[-1].content)
    assert post['status'] == 'draft'
    assert post['featured_media'] == 32
    assert post['categories'] == [7]
    assert post['title'].startswith('2027년 4월')
    assert post['meta'] == APRIL_HOME_META
    guide = BeautifulSoup(post['content'], 'html.parser')
    assert select_tag(guide, '.eh-guide .eh-hero h1').get_text() == '2027년 4월 대회 일정'
    assert str(select_tag(guide, '.eh-hero img')['src']).startswith('https://')
    assert select_tag(guide, '.eh-bar .eh-logo')['href'] == 'https://blog.example.test/'
    assert select_tag(guide, '.eh-index a')['href'] == '#schedule-1'
    assert select_tag(guide, '.eh-weeks h2')['id'] == 'schedule-1'
    assert select_tag(guide, '.eh-race time')['datetime'] == '2027-04-10'
    assert select_tag(guide, '.eh-race time .eh-weekday').get_text() == '토'
    assert select_tag(guide, '.eh-race .eh-dist span').get_text() == '10km'
    assert 'month_from=2027-04' in select_tag(guide, '.eh-all')['href']
    assert '봄 &lt;마라톤&gt;' in post['content']
    assert '10km' in post['content']
    assert '/races/%EB%B4%84-%EB%A7%88%EB%9D%BC%ED%86%A4' in post['content']
    assert 'https://blog.example.test/wp-admin/post.php?post=81&action=edit' in output.getvalue()


def test_reports_if_wordpress_did_not_save_home_copy(race: Race, wordpress: WordPressFixture) -> None:
    requests, responses = wordpress
    responses.extend([
        (200, []), (200, [{'id': 7}]), (200, [{'id': 32}]),
        (201, {'id': 81, 'status': 'draft', 'featured_media': 32, 'meta': {}}),
    ])
    with pytest.raises(CommandError, match='81.*홈 문구'):
        call_command('generate_blog', 2027, 4, '--wordpress')
    assert len([r for r in requests if r.method == 'POST']) == 1


def test_reports_missing_monthly_seo_confirmation(race: Race, wordpress: WordPressFixture) -> None:
    requests, responses = wordpress
    responses.extend([
        (200, []), (200, [{'id': 7}]), (200, [{'id': 32}]),
        (201, {'id': 81, 'status': 'draft', 'featured_media': 32, 'meta': APRIL_HOME_META}),
    ])
    with pytest.raises(CommandError, match='81.*SEO.*post=81'):
        call_command('generate_blog', 2027, 4, '--wordpress')
    assert len([r for r in requests if r.method == 'POST']) == 1


def test_reuses_existing_draft_without_replacing_it(race: Race, wordpress: WordPressFixture) -> None:
    requests, responses = wordpress
    responses.append((200, [{'id': 81, 'status': 'draft'}]))
    output = StringIO()
    call_command('generate_blog', 2027, 4, '--wordpress', stdout=output)
    assert len(requests) == 1
    assert 'post=81' in output.getvalue()


def test_does_not_replace_published_post(race: Race, wordpress: WordPressFixture) -> None:
    requests, responses = wordpress
    responses.append((200, [{'id': 81, 'status': 'publish'}]))
    with pytest.raises(CommandError, match='draft'):
        call_command('generate_blog', 2027, 4, '--wordpress')
    assert len(requests) == 1


def test_cover_generation_and_retry(race: Race, cover: Path, wordpress: WordPressFixture) -> None:
    requests, responses = wordpress
    responses.extend([
        (200, []), (200, [{'id': 7}]), (200, []), (201, {'id': 32}),
        (503, {}),
        (200, []), (200, [{'id': 7}]), (200, [{'id': 32}]),
        (201, APRIL_DRAFT),
    ])
    with patch('races.management.commands.generate_blog.generate_wordpress_cover',
               return_value=cover) as generate:
        with pytest.raises(CommandError, match='503'):
            call_command('generate_blog', 2027, 4, '--wordpress')
        call_command('generate_blog', 2027, 4, '--wordpress')
        generate.assert_called_once_with(2027, 4, ['running'], 'endurohub-races-2027-04-cover')
    assert sum(r.method == 'POST' and r.url.path.endswith('/media') for r in requests) == 1


def test_dry_run_does_not_write_local_or_remote_files(
    race: Race, wordpress: WordPressFixture, tmp_path: Path,
) -> None:
    requests, _ = wordpress
    output = tmp_path / 'draft.html'
    call_command('generate_blog', 2027, 4, '--wordpress', '--dry-run', '--output', str(output))
    assert not output.exists()
    assert requests == []


def test_saves_local_markdown_without_wordpress(
    race: Race, tmp_path: Path, wordpress: WordPressFixture,
) -> None:
    requests, _ = wordpress
    output = tmp_path / 'blog.md'
    call_command('generate_blog', 2027, 4, '--format', 'markdown', '--output', str(output))
    assert output.read_text(encoding='utf-8').startswith('# 2027년 4월 대회 일정')
    assert requests == []


def test_does_not_create_draft_when_image_upload_fails(race: Race, cover: Path, wordpress: WordPressFixture) -> None:
    requests, responses = wordpress
    responses.extend([(200, []), (200, [{'id': 7}]), (200, []), (413, {})])
    with pytest.raises(CommandError, match='413'):
        call_command('generate_blog', 2027, 4, '--wordpress', '--cover', str(cover))
    assert [(r.method, r.url.path) for r in requests if r.method == 'POST'] == [('POST', '/wp-json/wp/v2/media')]


def test_missing_schedule_category_stops_before_upload(race: Race, cover: Path, wordpress: WordPressFixture) -> None:
    requests, responses = wordpress
    responses.extend([(200, []), (200, [])])
    with pytest.raises(CommandError, match='race-schedule'):
        call_command('generate_blog', 2027, 4, '--wordpress', '--cover', str(cover))
    assert [r.method for r in requests] == ['GET', 'GET']


def test_no_races_means_no_wordpress_requests(race: Race, wordpress: WordPressFixture) -> None:
    requests, _ = wordpress
    call_command('generate_blog', 2027, 5, '--wordpress')
    assert requests == []


def test_generates_cover_using_llm_key(
    race: Race, wordpress: WordPressFixture, settings: Any, tmp_path: Path,
) -> None:
    requests, responses = wordpress
    responses.extend([
        (200, []), (200, [{'id': 7}]), (200, []), (201, {'id': 32}),
        (201, APRIL_DRAFT),
    ])
    settings.BASE_DIR = tmp_path
    settings.LLM_PROVIDER = 'openai'
    settings.LLM_BASE_URL = 'https://llm.example.test/v1'
    settings.LLM_API_KEY = 'test-llm-key'
    settings.GEMINI_API_KEY = ''
    encoded = BytesIO()
    Image.new('RGB', (32, 18), 'green').save(encoded, 'WEBP')
    response = httpx.Response(
        200, json={'data': [{'b64_json': base64.b64encode(encoded.getvalue()).decode()}]},
        request=httpx.Request('POST', 'https://llm.example.test/v1/images/generations'),
    )
    with patch('httpx.post', return_value=response) as image_api:
        call_command('generate_blog', 2027, 4, '--wordpress')
    image_api.assert_called_once()
    assert image_api.call_args.args[0] == 'https://llm.example.test/v1/images/generations'
    assert image_api.call_args.kwargs['headers']['Authorization'] == 'Bearer test-llm-key'
    assert image_api.call_args.kwargs['json']['size'] == '1536x864'
    assert image_api.call_args.kwargs['json']['model'] == settings.WORDPRESS_IMAGE_MODEL
    cover = tmp_path / 'storage/blog-posts/endurohub-races-2027-04-cover.webp'
    assert cover.read_bytes() in requests[-2].content
    with Image.open(cover) as image:
        assert image.size == (1536, 864)
        assert image.format == 'WEBP'
        assert sum(image.convert('L').histogram()[241:]) > 1000
    assert json.loads(requests[-1].content)['featured_media'] == 32


def test_local_background_skips_image_api(
    race: Race, cover: Path, settings: Any, tmp_path: Path, wordpress: WordPressFixture,
) -> None:
    requests, _ = wordpress
    settings.BASE_DIR = tmp_path
    with patch('httpx.post') as api:
        call_command('generate_blog', 2027, 4, '--background', str(cover), '--image')
        api.assert_not_called()
    assert (tmp_path / 'storage/blog-posts/endurohub-races-2027-04-cover.webp').exists()
    assert requests == []


@pytest.mark.parametrize('year,month', [(2027, 4), (2028, 12)])
def test_cover_text_fits_center_crop(cover: Path, tmp_path: Path, year: int, month: int) -> None:
    output = tmp_path / 'cover.png'
    with patch('PIL.ImageDraw.ImageDraw.text', autospec=True) as draw:
        render_monthly_cover(cover.read_bytes(), year, month, output)
        assert [call.args[2] for call in draw.call_args_list] == [f'{year}년 {month}월', '개최 대회']
    render_monthly_cover(cover.read_bytes(), year, month, output)
    with Image.open(output) as image:
        text = image.convert('L').point(lambda p: 255 if p > 230 else 0)
        bbox = text.getbbox()
        assert bbox is not None
        left, top, right, bottom = bbox
        assert 336 < left < right < 1200
        assert 100 < top < bottom < 764
        # Check the actual white pixels, including the outline of each line.
        _, rows = text.getprojection()
        center = (top + bottom) // 2
        line_break = rows.index(0, center)
        subtitle_start = rows.index(1, line_break)
        assert 20 <= subtitle_start - line_break <= 24
        assert bottom - subtitle_start >= 80
        assert abs((top + bottom) / 2 - image.height / 2) <= 2


def test_monthly_cover_uses_only_one_scene() -> None:
    prompt = monthly_cover_prompt(4, ['cycling', 'running'])
    assert 'spring' in prompt and 'cyclist' in prompt and 'runner' not in prompt


@pytest.mark.parametrize('sport,scene', [
    ('trail_running', 'forest trail'), ('cycling', 'S-bend'),
    ('swimming', 'lap pool'), ('triathlon', 'swim exit'),
])
def test_monthly_cover_has_sport_specific_setting(sport: str, scene: str) -> None:
    prompt = monthly_cover_prompt(4, [sport])
    assert scene in prompt
    assert 'riverside' not in prompt
    if sport == 'triathlon':
        assert 'bike' not in prompt and 'bicycle' not in prompt


def test_image_api_error_does_not_upload_or_create_post(
    race: Race, wordpress: WordPressFixture, settings: Any,
) -> None:
    requests, responses = wordpress
    responses.extend([(200, []), (200, [{'id': 7}]), (200, [])])
    settings.LLM_PROVIDER = 'openai'
    settings.LLM_API_KEY = 'test-llm-key'
    response = httpx.Response(
        403, request=httpx.Request('POST', 'https://api.openai.com/v1/images/generations'),
    )
    with patch('httpx.post', return_value=response), pytest.raises(CommandError, match='403.*--cover'):
        call_command('generate_blog', 2027, 4, '--wordpress')
    assert all(r.method == 'GET' for r in requests)
