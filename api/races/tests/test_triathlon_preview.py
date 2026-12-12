from datetime import date
from io import StringIO
import json
from typing import Any, cast
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from races.models import Race, RaceAlias, RaceMergeLog, RacePendingChange
from races.services.triathlon_source import CollectionResult, TriathlonEvent


class TriathlonPreviewTests(TestCase):
    race_day = date(2027, 5, 22)
    association_overview = 'https://forms.triathlon.or.kr/events/tour/overview/'
    collector = 'races.management.commands.preview_triathlon.collect_events'

    def event(self, external_id: str, title: str, **overrides: Any) -> TriathlonEvent:
        source_url = f'{self.association_overview}?mode=overview&tourcd={external_id}'
        return TriathlonEvent(**{
            'external_id': external_id,
            'title': title,
            'race_date': self.race_day,
            'race_end_date': None,
            'location': '부산 테스트 행사장',
            'source_url': source_url,
            'evidence_url': source_url,
            'evidence': '협회 대회 요강',
            **overrides,
        })

    def race_for(self, event: TriathlonEvent, slug: str, **overrides: Any) -> Race:
        return Race.objects.create(**{
            'slug': slug,
            'title': event.title,
            'sport': 'triathlon',
            'race_date': event.race_date,
            'race_end_date': event.race_end_date,
            'location': event.location,
            'region': '부산',
            **overrides,
        })

    def preview(self, *events: TriathlonEvent, years: tuple[int, ...] = (2027,)) -> dict[str, Any]:
        output = StringIO()
        arguments = [arg for year in years for arg in ('--year', str(year))]
        with patch(self.collector, return_value=CollectionResult(events=list(events), issues=[])):
            call_command('preview_triathlon', *arguments, '--format', 'json', stdout=output)
        return cast(dict[str, Any], json.loads(output.getvalue()))

    def test_json_preview_classifies_events_without_writing_any_race_changes(self) -> None:
        new = self.event('101', '부산 철인3종 대회')
        changed = self.event('102', '해운대 트라이애슬론')
        duplicate = self.event('103', '송도 트라이애슬론')
        unchanged = self.event('104', '광안리 트라이애슬론')
        changed_race = self.race_for(
            changed,
            'haeundae',
            source_url=f'{self.association_overview}?tourcd=102&mode=overview',
            race_date=date(2027, 5, 20),
        )
        duplicate_race = self.race_for(duplicate, 'songdo', title='송도  트라이애슬론')
        unchanged_race = self.race_for(
            unchanged,
            'gwangalli',
            source_url=unchanged.source_url,
            auto_update_enabled=False,
            locked_fields=['location'],
            verified_at=timezone.now(),
        )
        before = list(Race.objects.order_by('pk').values())

        report = self.preview(new, changed, duplicate, unchanged, years=(2027, 2028))

        self.assertEqual(report['years'], [2027, 2028])
        self.assertEqual(report['issues'], [])
        for bucket, event, match in (
            ('new', new, None),
            ('changes', changed, changed_race),
            ('duplicates', duplicate, duplicate_race),
            ('unchanged', unchanged, unchanged_race),
        ):
            with self.subTest(bucket=bucket):
                self.assertEqual(report['counts'][bucket], 1)
                [entry] = report[bucket]
                self.assertEqual(entry['event']['external_id'], event.external_id)
                self.assertEqual(entry['event']['race_date'], self.race_day.isoformat())
                self.assertEqual([row['id'] for row in entry['matches']], [match.pk] if match else [])
                if match:
                    self.assertEqual(entry['matches'][0]['slug'], match.slug)
                    self.assertEqual(entry['matches'][0]['title'], match.title)
        self.assertEqual(report['changes'][0]['changes']['race_date'], {
            'old': '2027-05-20', 'new': '2027-05-22',
        })
        self.assertEqual(list(Race.objects.order_by('pk').values()), before)
        self.assertFalse(RacePendingChange.objects.exists())
        self.assertFalse(RaceAlias.objects.exists())
        self.assertFalse(RaceMergeLog.objects.exists())

    def test_multiple_races_with_same_source_are_candidates_for_manual_review(self) -> None:
        event = self.event('105', '강변 트라이애슬론')
        first = self.race_for(event, 'riverside-one', source_url=event.source_url)
        second = self.race_for(
            event, 'riverside-two', source_url=event.source_url, race_date=date(2027, 5, 20),
        )

        report = self.preview(event)

        self.assertEqual(report['changes'], [])
        [entry] = report['duplicates']
        self.assertCountEqual([row['id'] for row in entry['matches']], [first.pk, second.pk])

    def test_association_source_alias_matches_existing_canonical_race(self) -> None:
        event = self.event('106', '오륙도 트라이애슬론')
        race = self.race_for(event, 'oryukdo-current', race_date=date(2027, 5, 20))
        alias = RaceAlias.objects.create(
            race=race,
            alias='oryukdo-merged',
            source_race_id=2000,
            source_slug='oryukdo-merged',
            source='crawl',
            source_url=event.source_url,
            external_id=event.external_id,
        )

        report = self.preview(event)

        self.assertEqual(report['new'], [])
        [entry] = report['changes']
        self.assertEqual([row['id'] for row in entry['matches']], [race.pk])
        self.assertEqual(entry['changes']['race_date'], {'old': '2027-05-20', 'new': '2027-05-22'})
        alias.refresh_from_db()
        self.assertEqual(alias.race_id, race.pk)

    def test_conflicting_association_urls_are_candidates_for_review(self) -> None:
        event = self.event('109', '남쪽 해변 트라이애슬론')
        other = self.event('110', '북쪽 해변 트라이애슬론')
        race = self.race_for(event, 'ambiguous', source_url=event.source_url, official_url=other.source_url)

        report = self.preview(event, other)

        self.assertEqual(report['changes'], [])
        self.assertEqual(report['unchanged'], [])
        self.assertEqual(report['counts']['duplicates'], 2)
        self.assertTrue(all(entry['matches'][0]['id'] == race.pk for entry in report['duplicates']))

    def test_foreign_source_identifier_other_sport_and_prior_edition_do_not_match(self) -> None:
        event = self.event('107', '한강 트라이애슬론')
        self.race_for(
            event,
            'unrelated-source',
            title='지방 철인3종 대회',
            source_url='https://example.org/calendar?tourcd=107',
            external_id='107',
        )
        self.race_for(event, 'han-river-running', sport='running')
        self.race_for(event, 'han-river-triathlon-2026', race_date=date(2026, 5, 22))

        report = self.preview(event)

        [entry] = report['new']
        self.assertEqual(entry['matches'], [])
        self.assertEqual(report['duplicates'], [])
        self.assertEqual(report['changes'], [])

    def test_goseong_event_period_matches_existing_race_day_as_duplicate(self) -> None:
        event = self.event(
            '2036', '2026 고성 아이언맨 70.3 대회',
            race_date=date(2026, 6, 12), race_end_date=date(2026, 6, 14),
        )
        existing = self.race_for(
            event, 'goseong-2026', title='2026 고성 아이언맨 70.3',
            race_date=date(2026, 6, 14), race_end_date=None,
        )
        before = list(Race.objects.values())

        report = self.preview(event, years=(2026, 2027))

        self.assertEqual(report['new'], [])
        self.assertEqual(report['changes'], [])
        [entry] = report['duplicates']
        self.assertEqual(entry['event']['external_id'], '2036')
        self.assertEqual([row['id'] for row in entry['matches']], [existing.pk])
        self.assertEqual(entry['changes'], {})
        self.assertEqual(list(Race.objects.values()), before)
        self.assertFalse(RacePendingChange.objects.exists())
        self.assertFalse(RaceAlias.objects.exists())

    def test_small_title_variation_within_the_period_is_a_duplicate_candidate(self) -> None:
        event = self.event(
            '113', '제24회 제주 국제 철인3종 챔피언십 대회 (접수마감)',
            race_end_date=date(2027, 5, 24),
        )
        existing = self.race_for(
            event, 'jeju-championship', title='제24회 제주 국제 철인3종 챔피언쉽',
            race_date=date(2027, 5, 23), race_end_date=None,
        )

        report = self.preview(event)

        [entry] = report['duplicates']
        self.assertEqual([row['id'] for row in entry['matches']], [existing.pk])
        self.assertEqual(report['changes'], [])

    def test_similar_titles_need_the_same_edition_course_and_an_in_range_race_day(self) -> None:
        event = self.event(
            '114', '제12회 부산 오션 파크 아이언맨 70.3 대회',
            race_end_date=date(2027, 5, 24),
        )
        for slug, title, day, end in (
            ('prior-edition', '제11회 부산 오션 파크 아이언맨 70.3 대회', date(2027, 5, 23), None),
            ('other-course', '제12회 부산 오션 파크 아이언맨 140.6 대회', date(2027, 5, 23), None),
            ('earlier-race', event.title, date(2027, 5, 21), date(2027, 5, 24)),
            ('later-race', event.title, date(2027, 5, 25), None),
        ):
            self.race_for(event, slug, title=title, race_date=day, race_end_date=end)

        report = self.preview(event)

        [entry] = report['new']
        self.assertEqual(entry['matches'], [])
        self.assertEqual(report['duplicates'], [])

    def test_default_human_format_includes_the_event(self) -> None:
        event = self.event('108', '해변 트라이애슬론')
        output = StringIO()
        with patch(self.collector, return_value=CollectionResult(events=[event], issues=[])):
            call_command('preview_triathlon', '--year', '2027', stdout=output)

        self.assertIn(event.title, output.getvalue())
        self.assertFalse(Race.objects.exists())

    def test_expanded_disciplines_are_reported_and_match_existing_triathlon_rows(self) -> None:
        duathlon = self.event('111', '올림픽 공원 봄 대회', discipline='duathlon')
        aquathlon = self.event('112', '호수 여름 대회', discipline='aquathlon')
        race = self.race_for(duathlon, 'park-race', source_url=duathlon.source_url, location='기존 장소')
        before = list(Race.objects.values())

        report = self.preview(duathlon, aquathlon)

        self.assertEqual(report['discipline_counts'], {'triathlon': 0, 'duathlon': 1, 'aquathlon': 1})
        self.assertEqual(report['changes'][0]['event']['discipline'], 'duathlon')
        self.assertEqual(report['changes'][0]['matches'][0]['id'], race.pk)
        self.assertEqual(report['new'][0]['event']['discipline'], 'aquathlon')
        self.assertEqual(list(Race.objects.values()), before)

        output = StringIO()
        collection = CollectionResult(events=[duathlon, aquathlon], issues=[])
        with patch(self.collector, return_value=collection):
            call_command('preview_triathlon', '--year', '2027', stdout=output)
        self.assertIn(f'[듀애슬론] {self.race_day} | {duathlon.title}', output.getvalue())
        self.assertIn(f'[아쿠아슬론] {self.race_day} | {aquathlon.title}', output.getvalue())
