"""Regression checks for the reviewed search-index race cleanup."""

from datetime import date
import importlib.util
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import connection
from django.test.utils import CaptureQueriesContext

from races.models import Race, RaceAlias, RaceFavorite, RaceMergeLog, Review
from races.resolution import resolve_race


_SCRIPT = Path(__file__).with_name('index_cleanup.py')
_SPEC = importlib.util.spec_from_file_location('index_cleanup', _SCRIPT)
cleanup = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(cleanup)

pytestmark = pytest.mark.django_db(transaction=True)
CONFLICT = (ValueError, ValidationError)
MERGES = {219: 206, 186: 226, 280: 287}


@pytest.fixture
def races():
    rows = [
        (219, '제9회-산불조심-한국서울마라톤-2', '제9회 산불조심 한국서울마라톤', '02-22'),
        (206, '제9회-산불조심-한국서울마라톤', '제9회 산불조심 한국서울마라톤', '02-22'),
        (186, '제2회-한강-벚꽃-마라톤-2', '제2회 한강 벚꽃 마라톤', '03-29'),
        (226, '제2회-한강-벚꽃-마라톤', '제2회 한강 벚꽃 마라톤', '03-29'),
        (280, '2026-솔로런', '2026 솔로런', '05-09'),
        (287, '2026-솔로런-2', '2026 나는 솔로런', '05-09'),
        (422, '무주-베리-로드-트레일-덕유산', '0', '02-27'),
        (196, '제11회-김대중-평화-마라톤', '당일 서울시 행사가 있어 변경합니다', '06-14'),
        (399, '제11회-김대중-평화-마라톤-2', '제11회 김대중 평화 마라톤 대회', '09-06'),
    ]
    return {
        pk: Race.objects.create(
            id=pk, title=title, slug=slug, sport='running', race_date=date.fromisoformat(f'2026-{day}'),
            location='덕유산국립공원다목적광장' if pk == 422 else '서울',
            region='전북' if pk == 422 else '서울', source='crawl',
            registration_start=date(2026, 11, 1) if pk == 422 else None,
            registration_end=date(2026, 11, 10) if pk == 422 else None,
            image_path='races/cherry.png' if pk == 186 else None,
            locked_fields=['organizer'], view_count=pk,
        )
        for pk, slug, title, day in rows
    }


def snapshot():
    return {
        model: list(model.objects.order_by('pk').values())
        for model in (Race, RaceAlias, RaceMergeLog, Review, RaceFavorite)
    }


def test_preview_is_read_only_and_reproducible(races):
    before = snapshot()
    with CaptureQueriesContext(connection) as queries:
        first = cleanup.run()
    assert not any(q['sql'].lstrip().upper().startswith(('INSERT', 'UPDATE', 'DELETE')) for q in queries)
    assert first['applied'] is False
    assert isinstance(first['fingerprint'], str) and first['fingerprint']
    assert cleanup.run()['fingerprint'] == first['fingerprint']
    assert snapshot() == before


@pytest.mark.parametrize('expected', [None, '0' * 64])
def test_apply_requires_the_reviewed_fingerprint(races, expected):
    before = snapshot()
    with pytest.raises(CONFLICT):
        cleanup.run(apply=True, expected=expected)
    assert snapshot() == before


@pytest.mark.parametrize('change', [
    {'slug': 'different-race'}, {'title': '다른 대회'},
    {'race_date': date(2027, 5, 9)}, {'sport': 'cycling'},
])
def test_preview_rejects_a_different_event_at_the_reviewed_id(races, change):
    Race.objects.filter(pk=280).update(**change)
    before = snapshot()
    with pytest.raises(CONFLICT):
        cleanup.run()
    assert snapshot() == before


def test_concurrent_metadata_change_aborts_entire_batch(races):
    preview = cleanup.run()
    Race.objects.filter(pk=186).update(image_path='races/replaced.png')
    before = snapshot()
    with pytest.raises(CONFLICT):
        cleanup.run(apply=True, expected=preview['fingerprint'])
    assert snapshot() == before


@pytest.mark.parametrize('relation', ['review', 'favorite'])
def test_new_member_content_on_source_aborts_entire_batch(races, relation):
    preview = cleanup.run()
    user = get_user_model().objects.create_user(username='runner')
    if relation == 'review':
        Review.objects.create(user=user, race=races[280], rating=5, comment='Keep me', ip_hash='a' * 64)
    else:
        RaceFavorite.objects.create(user=user, race=races[280])
    before = snapshot()
    with pytest.raises(CONFLICT):
        cleanup.run(apply=True, expected=preview['fingerprint'])
    assert snapshot() == before


def test_apply_preserves_public_urls_and_corrects_only_reviewed_races(races):
    result = cleanup.run(apply=True, expected=cleanup.run()['fingerprint'])
    assert result['applied'] is True
    assert set(Race.objects.values_list('pk', flat=True)) == set(races) - set(MERGES)
    assert dict(RaceMergeLog.objects.values_list('source_race_id', 'target_race_id')) == MERGES
    for old, new in MERGES.items():
        target = Race.objects.get(pk=new)
        assert target.slug == races[new].slug
        assert target.title == races[new].title
        assert target.race_date == races[new].race_date
        assert target.view_count == races[old].view_count + races[new].view_count
        for identifier in (str(old), races[old].slug):
            assert resolve_race(identifier) == target
    assert Race.objects.get(pk=226).image_path == races[186].image_path
    for pk in (196, 399):
        assert resolve_race(races[pk].slug).pk == pk
        assert Race.objects.get(pk=pk).race_date == races[pk].race_date

    notice = Race.objects.get(pk=196)
    assert notice.status == races[196].status
    assert notice.computed_status == 'cancelled'
    assert Race.objects.get(pk=399).computed_status != 'cancelled'
    muju = Race.objects.get(pk=422)
    assert muju.slug == races[422].slug
    assert muju.title and muju.title != '0'
    assert muju.sport == 'trail_running'
    assert (muju.race_date, muju.race_end_date) == (date(2026, 6, 27), date(2026, 6, 28))
    assert (muju.registration_start, muju.registration_end) == (date(2026, 6, 1), date(2026, 6, 19))
    assert {'organizer', 'title', 'race_date', 'registration_end'} <= set(muju.locked_fields)


def test_failure_after_one_merge_rolls_back_aliases_and_all_writes(races, monkeypatch):
    expected = cleanup.run()['fingerprint']
    before = snapshot()
    original = Race.delete

    def fail_after_first(self, *args, **kwargs):
        if RaceMergeLog.objects.count() == 2:
            raise RuntimeError('injected merge failure')
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Race, 'delete', fail_after_first)
    with pytest.raises(RuntimeError, match='injected merge failure'):
        cleanup.run(apply=True, expected=expected)
    assert snapshot() == before
