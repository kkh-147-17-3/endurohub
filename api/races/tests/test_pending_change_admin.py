import json
from datetime import date, datetime

from bs4 import BeautifulSoup, Tag
from django.contrib import admin
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from races.admin import RacePendingChangeAdmin
from races.models import Race, RacePendingChange


class PendingChangeAdminTests(TestCase):
    def setUp(self) -> None:
        self.client.force_login(User.objects.create_superuser(username='admin'))
        self.race = Race.objects.create(
            title='봄 달리기', slug='spring', sport='running', race_date=date(2027, 3, 1),
            location='서울', region='서울', organizer='주최사', source='manual',
        )

    def test_registered_at_converts_legacy_database_time_to_seoul(self) -> None:
        change = RacePendingChange.from_db('default', ['created_at'], [datetime(2026, 12, 24, 15, 5)])
        model_admin = RacePendingChangeAdmin(RacePendingChange, admin.site)
        with timezone.override('Asia/Seoul'):
            self.assertEqual(model_admin.registered_at(change), '2026-12-25 00:05')

    def comparisons(self, change: RacePendingChange) -> list[Tag]:
        cells = []
        for url, selector in (
            (reverse('admin:races_racependingchange_changelist'), '.field-value_comparison'),
            (reverse('admin:races_racependingchange_change', args=[change.pk]), '#racependingchange_form'),
        ):
            page = BeautifulSoup(self.client.get(url).content, 'html.parser')
            cell = page.select_one(selector)
            assert cell is not None, selector
            cells.append(cell)
        return cells

    def test_only_reordered_courses_show_no_changes_instead_of_an_empty_table(self) -> None:
        courses = [{'name': '10km', 'distance_meter': 10000}, {'name': '5km', 'fee': 0}]
        change = self.race.pending_changes.create(
            field_name='distances', old_value=json.dumps(courses), new_value=json.dumps(courses[::-1]),
        )
        for cell in self.comparisons(change):
            self.assertIsNone(cell.select_one('.pending-table'))
            self.assertIn('변경된 종목 없음', cell.get_text())

    @override_settings(STORAGE_URL='/storage/')
    def test_course_replacement_shows_old_and_new_maps_with_their_official_source(self) -> None:
        change = self.race.pending_changes.create(
            field_name='course_image_uploads', source='organizer',
            old_value=json.dumps(['races/course/old.png']),
            new_value=json.dumps(['races/course/long.png', 'races/course/short.png']),
            organizer_data={'course_snapshot': 'gallery', 'url': 'https://club.example/guide',
                            'previous_links': ['https://club.example/other.png']},
        )
        for cell in self.comparisons(change):
            table = cell.select_one('table[aria-label="코스도 전체 교체"]')
            assert table is not None
            self.assertEqual([a.get('href') for a in table.select('a')], [
                'https://club.example/other.png', '/storage/races/course/old.png',
                '/storage/races/course/long.png', '/storage/races/course/short.png',
            ])
            self.assertEqual(len(table.select('img[alt]')), 3)
            self.assertIsNotNone(cell.select_one('a[href="https://club.example/guide"]'))

    def test_reordered_waves_show_only_the_start_with_a_changed_fee(self) -> None:
        course = {'name': '10km', 'distance_meter': 10000}
        early = {**course, 'start_time': '09:00', 'fee': 40000}
        late = {**course, 'start_time': '09:30', 'fee': 35000, 'cutoff': '2시간'}
        change = self.race.pending_changes.create(
            field_name='distances',
            old_value=json.dumps([early, late]),
            new_value=json.dumps([late, {**early, 'fee': 45000}]),
        )
        for cell in self.comparisons(change):
            rows = cell.select('.pending-table tbody tr')
            self.assertEqual([row.get_text(' ', strip=True) for row in rows], [
                '10km 10,000m 40,000원 45,000원 09:00',
            ])
            self.assertNotIn('제한 시간', cell.get_text())

    def test_same_course_displays_only_the_changed_fee_as_a_diff(self) -> None:
        course = {'name': '20km', 'distance_meter': 20000, 'start_time': '09:00'}
        change = self.race.pending_changes.create(
            field_name='distances',
            old_value=json.dumps([{**course, 'fee': 40000}]),
            new_value=json.dumps([{**course, 'fee': 60000}]),
        )
        for cell in self.comparisons(change):
            rows = cell.select('.pending-table tbody tr')
            self.assertEqual(len(rows), 1)
            columns = rows[0].select('td')
            self.assertEqual([td.get_text(strip=True) for td in (columns[0], columns[1], columns[3])],
                             ['20km', '20,000m', '09:00'])
            self.assertEqual([el.get_text() for el in rows[0].select('del')], ['40,000원'])
            self.assertEqual([el.get_text() for el in rows[0].select('ins')], ['60,000원'])

    def test_malformed_value_does_not_hide_the_valid_array(self) -> None:
        change = self.race.pending_changes.create(
            field_name='distances', old_value='[<bad>', new_value='[{"name": "10km", "fee": 30000}]',
        )
        for cell in self.comparisons(change):
            self.assertIn('[<bad>', cell.get_text())
            self.assertIsNone(cell.select_one('bad'))
            self.assertIn('30,000원', [value.get_text() for value in cell.select('table ins')])

    def test_race_and_review_links_have_separate_click_targets(self) -> None:
        change = self.race.pending_changes.create(field_name='region', old_value='서울', new_value='광주')
        page = BeautifulSoup(self.client.get(reverse('admin:races_racependingchange_changelist')).content, 'html.parser')
        for column, view, pk in (
            ('race_link', 'races_race_change', self.race.pk),
            ('field_label_display', 'races_racependingchange_change', change.pk),
        ):
            links = page.select(f'.field-{column} a')
            self.assertEqual([link['href'] for link in links], [reverse('admin:' + view, args=[pk])])
            self.assertTrue(links[0].get_text(strip=True))

    def test_long_text_keeps_the_changed_ending_without_interpreting_markup(self) -> None:
        prefix = '서울의 진산 관악산을 일주하는 코스입니다. ' * 3
        change = self.race.pending_changes.create(
            field_name='description', old_value=prefix + '오전 9시', new_value=prefix + '<b>오전 10시</b>',
        )
        for cell in self.comparisons(change):
            self.assertIn(prefix + '오전 9시', cell.get_text())
            self.assertIn(prefix + '<b>오전 10시</b>', cell.get_text())
            self.assertIsNone(cell.select_one('b'))

    def test_nested_fee_options_are_readable_with_new_fields(self) -> None:
        change = self.race.pending_changes.create(
            field_name='distances', old_value='[]',
            new_value=json.dumps([{'name': '5km', 'fee_options': [
                {'name': '일반', 'price': 35000, 'general': True, 'giveaways': ['모자', '티셔츠']},
            ], 'wave': 'A'}]),
        )
        for cell in self.comparisons(change):
            text = cell.get_text(' ', strip=True)
            self.assertIn('참가비 옵션', text)
            self.assertIn('일반', text)
            self.assertIn('35,000원', text)
            self.assertIn('모자, 티셔츠', text)
            self.assertIn('wave', text)
            self.assertNotIn('fee_options', text)

    def test_notice_array_shows_each_line_and_escapes_external_text(self) -> None:
        change = self.race.pending_changes.create(
            field_name='organizer_notices', old_value='null',
            new_value=json.dumps(['대회 요강\n출발 시간', '<img src=x>']),
        )
        for cell in self.comparisons(change):
            self.assertEqual([row.get_text(' ', strip=True) for row in cell.select('table > tbody > tr')], [
                '없음', '대회 요강\n출발 시간', '<img src=x>',
            ])
            self.assertIsNone(cell.select_one('table img'))

    def test_course_table_keeps_duplicate_starts_and_columns_from_both_values(self) -> None:
        change = self.race.pending_changes.create(
            field_name='distances',
            old_value=json.dumps([{'name': '10km', 'distance_meter': 10000, 'fee': 40000}]),
            new_value=json.dumps([{'name': '10km', 'fee': 60000, 'start_time': '09:00'},
                                  {'name': '10km', 'fee': 0, 'start_time': '09:30'}]),
        )
        for cell in self.comparisons(change):
            self.assertEqual([th.get_text(strip=True) for th in cell.select('table thead th')],
                             ['종목', '거리', '참가비', '출발 시간'])
            self.assertEqual([el.get_text() for el in cell.select('table del')], ['10km', '10,000m', '40,000원', '—'])
            self.assertEqual([el.get_text() for el in cell.select('table ins')], [
                '10km', '—', '60,000원', '09:00', '10km', '—', '0원', '09:30',
            ])
            self.assertEqual([row.get_text(' ', strip=True) for row in cell.select('table > tbody > tr')], [
                '10km 10,000m 40,000원 —',
                '10km — 60,000원 09:00',
                '10km — 0원 09:30',
            ])
