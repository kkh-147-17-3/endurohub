import re
from collections import Counter
from datetime import date
from hashlib import sha256
from itertools import groupby
from pathlib import Path
from typing import Any, TypedDict
from urllib.parse import quote, urlencode

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.template.loader import render_to_string
from django.utils.html import escape, strip_tags
from django.utils.timezone import localdate

from races.edition_guides import public_distances
from races.models import Race, missing_race_text
from races.publication import public_races
from races.services.monthly_cover import render_monthly_cover
from races.services.wordpress_blog import WordPressBlog, WordPressBlogError
from races.services.wordpress_cover import WordPressCoverError, generate_wordpress_cover


SPORT_LABELS = {
    'running': '마라톤', 'trail_running': '트레일러닝',
    'triathlon': '철인3종', 'cycling': '사이클', 'swimming': '수영',
}
SITE_URL = 'https://www.endurohub.kr'
# The guide overlays a real heading on a text-free photo. Covers already contain dates.
GUIDE_BANNER = 'https://blog.endurohub.kr/wp-content/uploads/2026/12/endurohub-february-2027-lake-banner.webp'
MONTH_HOOKS = (
    '새해 첫 도전', '겨울 끝자락', '봄을 여는 레이스', '봄나들이 대신', '초록빛 주말', '초여름의 도전',
    '한여름의 출발선', '여름의 마지막 레이스', '가을의 시작', '가을 한가운데', '늦가을의 도전', '올해 마지막 도전',
)


class RaceEntry(TypedDict):
    title: str
    date: str
    day: date | None
    sport: str
    region: str
    location: str
    distances: str
    courses: list[str]
    url: str
    notice: str


class Week(TypedDict):
    heading: str
    races: list[RaceEntry]


def weekly_guide(entries: list[RaceEntry]) -> list[Week]:
    dated = sorted((r for r in entries if r['day']), key=lambda r: r['day'] or date.max)
    weeks: list[Week] = []
    for _, group in groupby(dated, key=lambda r: r['day'].isocalendar()[:2] if r['day'] else None):
        items = list(group)
        first, last = items[0]['day'], items[-1]['day']
        assert first and last
        heading = f'{first.month}월 {first.day}일'
        if first != last:
            heading += f'–{last.day}일'
        weeks.append({'heading': heading, 'races': items})
    pending = [r for r in entries if not r['day']]
    if pending:
        weeks.append({'heading': '일정 확인 필요', 'races': pending})
    return weeks


class MonthlySchedule(TypedDict):
    title: str
    home_title: str
    home_excerpt: str
    count: int
    sections: list[tuple[str, list[RaceEntry]]]
    weeks: list[Week]
    month: int
    busiest: tuple[date, int] | None
    search_url: str


def home_highlights(dated: list[RaceEntry]) -> str:
    # Keep whole event names on a small card. Omit year and edition labels only.
    highlights: list[tuple[int, str]] = []
    dates: Counter[int] = Counter()
    for event in dated:
        day = event['day']
        assert day is not None
        dates[day.day] += 1
        name = ' '.join(strip_tags(event['title']).split())
        name = re.sub(r'^(?:\d{4}년? |제\d+회 )+| \d{4}$', '', name)
        if name and len(name) <= 12:
            highlights.append((day.day, name))
    if not highlights:
        return ''
    first_day, first_name = highlights[0]
    later = [(d, n) for d, n in highlights if d != first_day and n != first_name]
    if not later:
        return ''
    last_day, last_name = max(later, key=lambda item: (item[0], -len(item[1])))
    lead = f'{first_day}일 {first_name}부터 {last_day}일 {last_name}까지'
    peak = max(dates.values())
    busy = [d for d, count in dates.items() if count == peak]
    if peak > 1 and len(busy) == 2:
        return f'{lead}. {busy[0]}일과 {busy[1]}일엔 각각 {peak}개 대회가 겹쳐요.'
    if peak > 1 and len(busy) == 1:
        return f'{lead}. {busy[0]}일에만 {peak}개 대회가 열려요.'
    return f'{lead}, 날짜별로 코스를 비교해 보세요.'


def monthly_home_copy(month: int, entries: list[RaceEntry], region: str | None) -> tuple[str, str]:
    entries = [entry for entry in entries if entry['notice'] != '대회 취소']
    sports = list(dict.fromkeys(entry['sport'] for entry in entries))
    label = sports[0] if len(sports) == 1 else '대회'
    where = f'{region} ' if region else ''
    subject = f'{month}월 {where}{label}'
    title = f'{subject} 가이드'
    dated = sorted((e for e in entries if e['day'] and not e['notice']), key=lambda e: e['day'] or date.max)
    if not dated:
        return title, '참가 전 각 대회의 일정과 주최 측 공지를 확인해 주세요.'
    if len(entries) > 1:
        title = f'{MONTH_HOOKS[month - 1]}, {subject} {len(entries)}선'
        excerpt = home_highlights(dated)
        if excerpt:
            return title, excerpt
    item = dated[0]
    day = item['day']
    assert day is not None
    place = f"{item['region']}에서 만나는 " if item['region'] else ''
    excerpt = f'{month}월 {day.day}일, {place}{label}.'
    courses = item['distances']
    if courses and len(courses) <= 30:
        excerpt += f' 코스는 {courses}입니다.'
    return title, strip_tags(excerpt)


def monthly_schedule(
    year: int, month: int, groups: dict[str, list[Race]], sport: str | None, region: str | None,
) -> MonthlySchedule:
    title = f'{year}년 {month}월 대회 일정'
    scope = ' · '.join(value for value in (SPORT_LABELS.get(sport or '', sport or ''), region) if value)
    if scope:
        title = f'{title} | {scope}'
    month_key = f'{year:04d}-{month:02d}'
    filters = {'month_from': month_key, 'month_to': month_key}
    filters.update({key: value for key, value in [('sport', sport), ('region', region)] if value})
    sections = [
        (SPORT_LABELS.get(key, key), [race_entry(race) for race in races])
        for key, races in groups.items()
    ]
    entries = [entry for _, items in sections for entry in items]
    dates = Counter(r['day'] for r in entries if r['day'] and not r['notice'])
    busiest = dates.most_common(1)
    home_title, home_excerpt = monthly_home_copy(month, entries, region)
    return {
        'title': title,
        'home_title': home_title,
        'home_excerpt': home_excerpt,
        'month': month,
        'busiest': busiest[0] if busiest and busiest[0][1] > 1 else None,
        'count': len(entries),
        'sections': sections,
        'weeks': weekly_guide(entries),
        'search_url': f'{SITE_URL}/races?{urlencode(filters)}',
    }


def race_entry(race: Race) -> RaceEntry:
    courses = public_distances(race)
    names = []
    for course in courses if isinstance(courses, list) else []:
        name = course.get('name') if isinstance(course, dict) else course
        if isinstance(name, str) and name.strip():
            names.append(name.strip())
    notice = ''
    if race.computed_status == 'cancelled':
        notice = '대회 취소'
    elif race.schedule_under_review:
        notice = '일정 확인 필요'
    return {
        'title': race.title,
        'date': '' if race.schedule_under_review else race.race_date.strftime('%m.%d'),
        'day': None if race.schedule_under_review else race.race_date,
        'sport': SPORT_LABELS.get(race.sport, race.sport),
        'region': race.region,
        'location': race.location,
        'distances': ', '.join(names),
        'courses': names,
        'url': f'{SITE_URL}/races/{quote(race.slug, safe="")}',
        'notice': notice,
    }


def render_guide(context: MonthlySchedule) -> str:
    return render_to_string('races/monthly_guide.html', {
        **context,
        'blog_url': settings.WORDPRESS_BLOG_URL.strip().rstrip('/'),
        'banner': GUIDE_BANNER,
        'byline': f'엔듀로허브　{localdate():%Y.%m.%d}',
    }).strip()


class Command(BaseCommand):
    help = '월별 대회 일정 파일을 생성하거나 WordPress 초안을 저장합니다'

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            'year', type=int,
            help='대상 연도 (예: 2026)',
        )
        parser.add_argument(
            'month', type=int,
            help='대상 월 (예: 2)',
        )
        parser.add_argument(
            '--sport', type=str, default=None,
            help='특정 종목만 (running, triathlon 등)',
        )
        parser.add_argument(
            '--region', type=str, default=None,
            help='특정 지역만',
        )
        parser.add_argument(
            '--format', type=str, default='html', choices=['html', 'markdown'],
            help='출력 형식 (html 또는 markdown)',
        )
        parser.add_argument(
            '--tweet', action='store_true',
            help='트윗용 요약 텍스트 생성',
        )
        parser.add_argument(
            '--image', action='store_true',
            help='블로그 대표 이미지 생성 (16:9)',
        )
        parser.add_argument(
            '--instagram', action='store_true',
            help='인스타그램 이미지 생성 (1:1)',
        )
        parser.add_argument(
            '--dry-run', action='store_true',
            help='대회 집계만 확인 (파일 저장과 WordPress 요청 없음)',
        )
        parser.add_argument(
            '--output', type=str, default=None,
            help='출력 파일 경로',
        )
        parser.add_argument('--wordpress', action='store_true', help='대표 이미지와 함께 WordPress에 초안 저장')
        images = parser.add_mutually_exclusive_group()
        images.add_argument('--cover', type=Path, help='WordPress 대표 이미지로 사용할 완성된 PNG, JPEG 또는 WebP')
        images.add_argument('--background', type=Path, help='연월과 개최 대회 문구를 넣을 로컬 배경 이미지')

    def handle(self, *args: Any, **options: Any) -> None:
        year = options['year']
        month = options['month']
        try:
            date(year, month, 1)
        except ValueError:
            raise CommandError('유효한 연도와 월(1~12)을 입력하세요.') from None
        if options['cover'] and not options['wordpress']:
            raise CommandError('--cover는 --wordpress와 함께 사용하세요.')

        self.stdout.write('블로그 포스트 생성을 시작합니다...')
        self.stdout.write(f'대상: {year}년 {month}월')

        qs = public_races().filter(
            race_date__year=year,
            race_date__month=month,
        )

        if options['sport']:
            qs = qs.filter(sport=options['sport'])
            self.stdout.write(f'종목 필터: {options["sport"]}')

        if options['region']:
            qs = qs.filter(region=options['region'])
            self.stdout.write(f'지역 필터: {options["region"]}')

        qs = qs.order_by('race_date', 'title', 'id')
        races = [race for race in qs if not missing_race_text(race.title) and race.slug.strip()]

        if not races:
            self.stdout.write('해당 조건의 대회가 없습니다.')
            return None

        grouped: dict[str, list[Race]] = {sport: [] for sport in SPORT_LABELS}
        for race in races:
            grouped.setdefault(race.sport, []).append(race)
        grouped = {sport: items for sport, items in grouped.items() if items}

        self.stdout.write(f'\n{year}년 {month}월 대회: {len(races)}개')
        self.stdout.write('-' * 40)
        for sport, items in grouped.items():
            label = SPORT_LABELS.get(sport, sport)
            self.stdout.write(f'  {label}: {len(items)}개')

        if options['dry_run']:
            self.stdout.write(self.style.WARNING(
                '\n--dry-run 모드: 파일 저장과 WordPress 요청을 건너뜁니다.'
            ))
            return None

        context = monthly_schedule(year, month, grouped, options['sport'], options['region'])
        html = render_guide(context)
        slug = f'endurohub-races-{year:04d}-{month:02d}'
        if options['sport'] or options['region']:
            scope = f'{options["sport"] or ""}\n{options["region"] or ""}'
            slug += '-' + sha256(scope.encode()).hexdigest()[:12]

        if options['output'] or not options['wordpress']:
            self.save_local(slug, context, html, options)

        cover = options['cover']
        if options['background']:
            cover = Path(settings.BASE_DIR) / 'storage' / 'blog-posts' / f'{slug}-cover.webp'
            try:
                render_monthly_cover(options['background'].read_bytes(), year, month, cover)
            except (OSError, ValueError) as exc:
                raise CommandError(f'대표 이미지 생성 실패: {exc}') from exc
            self.stdout.write(f'대표 이미지: {cover}')

        if options['wordpress']:
            self.save_wordpress(slug, context, html, year, month, list(grouped), cover)

        generate_local_image = options['image'] and not options['wordpress'] and not options['background']
        if generate_local_image or options['instagram']:
            try:
                from races.services.gemini_image import GeminiImageService
                service = GeminiImageService()
                if generate_local_image:
                    path = service.generate_blog_image(year, month, list(grouped), 'monthly')
                    if path:
                        self.stdout.write(f'대표 이미지: {path}')

                if options['instagram']:
                    path = service.generate_instagram_image(year, month, list(grouped), 'monthly')
                    if path:
                        self.stdout.write(f'인스타그램 이미지: {path}')
            except Exception as e:
                self.stderr.write(f'이미지 생성 실패: {e}')

        if options['tweet']:
            self.stdout.write(f'{context["title"]} {len(races)}개 대회\n{context["search_url"]}')
        self.stdout.write(self.style.SUCCESS('완료.'))

    def save_local(self, slug: str, context: MonthlySchedule, html: str, options: dict[str, Any]) -> None:
        markdown = options['format'] == 'markdown'
        path = Path(options['output']) if options['output'] else (
            Path(settings.BASE_DIR) / 'storage' / 'blog-posts' / f'{slug}.{"md" if markdown else "html"}'
        )
        content = (
            '<!doctype html><html lang="ko"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{escape(context["title"])}</title></head><body>\n{html}\n</body></html>'
        )
        if markdown:
            content = render_to_string('races/monthly_blog.md', dict(context)).strip()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content + '\n', encoding='utf-8')
        except OSError as exc:
            raise CommandError(f'글 파일 저장 실패: {exc}') from exc
        self.stdout.write(f'월별 대회 일정 파일: {path}')

    def save_wordpress(
        self, slug: str, context: MonthlySchedule, html: str, year: int, month: int,
        sports: list[str], cover: Path | None,
    ) -> None:
        try:
            blog = WordPressBlog(
                settings.WORDPRESS_BLOG_URL, settings.WORDPRESS_APP_USERNAME, settings.WORDPRESS_APP_PASSWORD,
            )
            with blog.client:
                post_id = blog.existing_draft(slug)
                if post_id is not None:
                    self.stdout.write(f'기존 WordPress 초안: {blog.edit_url(post_id)}')
                    return
                category = blog.schedule_category()
                cover_slug = f'{slug}-cover'
                media = blog.find_cover(cover_slug)
                if media is None:
                    if cover is None:
                        cover = generate_wordpress_cover(year, month, sports, cover_slug)
                    media = blog.upload_cover(cover, cover_slug, context['title'])
                post_id = blog.create_draft(
                    slug=slug, title=context['title'], content=html, category=category, media=media,
                    home_title=context['home_title'], home_excerpt=context['home_excerpt'],
                )
                self.stdout.write(self.style.SUCCESS(f'WordPress 초안 저장: {blog.edit_url(post_id)}'))
        except (WordPressBlogError, WordPressCoverError, OSError) as exc:
            raise CommandError(str(exc)) from exc
