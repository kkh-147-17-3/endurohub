from datetime import date, timedelta
from typing import Any

from django.contrib.auth.models import Permission, User
from django.test import Client, TestCase
from django.urls import reverse

from races.models import InstagramRaceReview, Race


class InstagramReviewAdminTests(TestCase):
    def setUp(self) -> None:
        self.admin = User.objects.create_superuser(username='reviewer')
        self.client.force_login(self.admin)
        self.review = InstagramRaceReview.objects.create(
            fingerprint='a' * 64, bucket='review',
            payload={
                'title': '공식 대회 링크 확인 (example.org)', 'discipline': 'marathon',
                'reason': '일반 참가 자격 확인 <script>alert(1)</script>',
                'instagram_posts': ['https://www.instagram.com/reel/abc/?igsh=hidden'],
                'sources': ['https://example.org/race?token=private', 'javascript:alert(2)', 'http://127.0.0.1/'],
                'reporters': ['runclub'],
            },
        )
        self.url = reverse('admin:races_instagramracereview_change', args=[self.review.pk])
        self.data = {
            'action': 'approve', 'target': 'new', 'confirmed': 'on', 'note': '주최사 안내 확인',
            'title': '서울 마라톤', 'sport': 'running', 'race_date': '2027-05-02', 'region': '서울',
            'location': '한강공원', 'organizer': '달리기협회', 'official_url': 'https://example.org/race',
        }

    def _staff(self, *permissions: str) -> Client:
        staff = User.objects.create_user(username='user-' + str(User.objects.count()), is_staff=True)
        staff.user_permissions.set(Permission.objects.filter(content_type__app_label='races', codename__in=permissions))
        client = Client()
        client.force_login(staff)
        return client

    def _match(self) -> Race:
        race = Race.objects.create(
            title='서울 마라톤', slug='seoul-run', race_date=date(2027, 5, 2), sport='running',
            location='현재 등록 장소', region='서울', organizer='달리기협회', official_url='https://example.org/race',
        )
        self.review.payload.update({
            'matches': [{'id': race.pk, 'title': '수집 시점 이름'}],
            'event': {'title': '서울 마라톤', 'event_date': '2027-05-02', 'location': '새 장소',
                      'discipline': 'marathon', 'amateur_evidence': '일반인 누구나',
                      'registration_status': 'closed', 'distances': [{'name': '10K', 'fee': 20000}]},
            'changes': {'location': {'old': '수집 시점 장소', 'new': '새 장소'}},
            'registration_updates': [{'phase': 'additional', 'start': '2027-04-30'}],
        })
        self.review.save()
        return race

    def test_admin_navigation_and_detail_are_read_only_and_escape_untrusted_content(self) -> None:
        self.assertEqual(self.url, f'/dj-admin/races/instagramracereview/{self.review.pk}/change/')
        index = reverse('admin:races_instagramracereview_changelist')
        self.assertContains(self.client.get(reverse('admin:index')), index)
        self.assertContains(self.client.get(index), self.url)
        self.assertEqual(self.client.get(reverse('admin:races_instagramracereview_add')).status_code, 403)
        response = self.client.get(self.url + '?action=exclude')
        for value in ('@runclub', '일반 참가 자격 확인', '&lt;script&gt;', 'href="https://example.org/race"',
                      'href="https://www.instagram.com/reel/abc/"', 'name="title"', 'name="confirmed"'):
            self.assertContains(response, value)
        for value in ('<script>alert(1)', 'javascript:alert(2)', '127.0.0.1', 'token=private', 'igsh=hidden'):
            self.assertNotContains(response, value)
        self.review.refresh_from_db()
        self.assertEqual(self.review.status, 'pending')
        self.assertFalse(Race.objects.exists())

    def test_permissions_protect_both_buttons_and_direct_posts(self) -> None:
        self.assertEqual(Client().get(self.url).status_code, 302)
        self.assertEqual(self._staff().get(self.url).status_code, 403)
        viewer = self._staff('view_instagramracereview')
        response = viewer.get(self.url)
        self.assertContains(response, '@runclub')
        self.assertNotContains(response, 'name="action"')
        self.assertEqual(viewer.post(self.url, {'action': 'exclude'}).status_code, 403)
        reviewer = self._staff('change_instagramracereview')
        self.assertNotContains(reviewer.get(self.url), 'value="approve"')
        self.assertEqual(reviewer.post(self.url, self.data).status_code, 403)
        self.assertFalse(Race.objects.exists())

    def test_csrf_and_exclusion_do_not_depend_on_race_details(self) -> None:
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        client.get(self.url)
        data = {'action': 'exclude', 'note': '선수 전용', 'race_date': '미정'}
        self.assertEqual(client.post(self.url, data).status_code, 403)
        data['csrfmiddlewaretoken'] = client.cookies['csrftoken'].value
        self.assertRedirects(client.post(self.url, data), self.url)
        self.review.refresh_from_db()
        self.assertEqual((self.review.status, self.review.decision_note), ('excluded', '선수 전용'))
        self.assertNotContains(client.get(self.url), 'value="approve"')
        self.assertFalse(Race.objects.exists())

    def test_link_only_proposal_needs_confirmation_and_a_completed_form(self) -> None:
        self.assertContains(self.client.post(self.url, {**self.data, 'confirmed': ''}), '참가 자격을 확인')
        self.assertContains(self.client.post(self.url, {**self.data, 'title': ''}), '공식 주소')
        self.assertFalse(Race.objects.exists())
        self.assertRedirects(self.client.post(self.url, self.data), self.url)
        self.review.refresh_from_db()
        self.assertEqual(self.review.race, Race.objects.get())
        self.assertEqual(self.review.status, 'approved')
        self.assertEqual(self.client.post(self.url, self.data).status_code, 403)
        self.assertEqual(Race.objects.count(), 1)

    def test_additional_dates_not_prefilled_and_closure_requires_explicit_selection(self) -> None:
        self.review.payload['event'] = {
            'title': '서울 듀애슬론', 'discipline': 'duathlon', 'registration_phase': 'additional',
            'registration_start': '2027-04-07', 'registration_end': '2027-04-09', 'registration_status': 'closed',
        }
        self.review.save()
        response = self.client.get(self.url)
        self.assertContains(response, '추가 접수')
        self.assertContains(response, '2027-04-07 ~ 2027-04-09')
        self.assertNotContains(response, 'value="2027-04-07"')
        self.assertNotContains(response, 'value="2027-04-09"')
        self.assertContains(response, 'value="triathlon" selected')
        self.assertNotContains(response, 'value="registration_closed" selected')
        data = {**self.data, 'title': '서울 듀애슬론', 'sport': 'triathlon', 'status': 'registration_closed'}
        self.assertRedirects(self.client.post(self.url, data), self.url)
        self.assertEqual(Race.objects.get().status, 'registration_closed')

    def test_existing_race_uses_live_values_and_rejects_stale_or_unrelated_targets(self) -> None:
        race = self._match()
        response = self.client.get(self.url)
        version = race.updated_at.isoformat()
        for value in ('현재 등록 장소', '수집 시점 장소 → 새 장소', '일반인 누구나', '추가 접수', '10K 20,000원',
                      version, reverse('admin:races_race_change', args=[race.pk])):
            self.assertContains(response, value)
        self.assertNotContains(response, 'value="new"')
        self.assertNotContains(response, 'value="registration_closed" selected')
        data: dict[str, Any] = {'action': 'approve', 'confirmed': 'on', 'target': race.pk,
                                f'version_{race.pk}': version, 'location': '새 장소'}
        self.assertEqual(self.client.post(self.url, {**data, 'target': race.pk + 1}).status_code, 403)
        Race.objects.filter(pk=race.pk).update(updated_at=race.updated_at + timedelta(minutes=1))
        self.assertContains(self.client.post(self.url, data), '새로고침')
        race.refresh_from_db()
        self.assertEqual(race.location, '현재 등록 장소')
        data[f'version_{race.pk}'] = race.updated_at.isoformat()
        self.assertRedirects(self.client.post(self.url, data), self.url)
        race.refresh_from_db()
        self.assertEqual(race.location, '새 장소')
        self.assertFalse(race.status)
        self.assertEqual(Race.objects.count(), 1)

    def test_edit_fees_per_start_and_publish_only_selected_courses(self) -> None:
        race = self._match()
        first = {'name': '10km', 'distance_meter': 10050, 'fee': 30000, 'start_time': '08:00', 'cutoff': '02:30'}
        second = {**first, 'start_time': '09:00'}
        race.distances = [first, second, '5K']
        race.save()
        prefix = f'courses-{race.pk}'
        response = self.client.get(self.url)
        for value in ('코스별 참가비', '08:00', '09:00', 'data-fee="20000"', f'{prefix}-existing-1-fee'):
            self.assertContains(response, value)
        data = {'action': 'approve', 'confirmed': 'on', 'target': race.pk,
                f'version_{race.pk}': race.updated_at.isoformat(),
                f'{prefix}-existing-0-fee': '', f'{prefix}-existing-1-fee': '25000',
                f'{prefix}-existing-2-fee': '0', f'{prefix}-add-TOTAL_FORMS': '2',
                f'{prefix}-add-INITIAL_FORMS': '0', f'{prefix}-add-0-include': 'on',
                f'{prefix}-add-0-name': '키즈', f'{prefix}-add-0-fee': '', f'{prefix}-add-1-name': '미확인'}
        self.assertRedirects(self.client.post(self.url, data), self.url)
        race.refresh_from_db()
        self.assertEqual(race.distances, [
            first, {**second, 'fee': 25000}, {'name': '5K', 'fee': 0, 'distance_meter': 5000},
            {'name': '키즈', 'fee': None},
        ])
        self.assertTrue(race.is_field_locked('distances'))
        public = self.client.get(reverse('race-detail', kwargs={'slug': race.slug})).json()['race']
        self.assertEqual([row['fee'] for row in public['distances']], [30000, 25000, 0, None])
        self.assertEqual([row['fee'] for row in public['entryFee']], ['30000', '25000', '0'])
        self.assertContains(self.client.get(self.url), '10km 25,000원')

    def test_create_from_corrected_suggestion_and_retain_input_on_error(self) -> None:
        self.review.payload['distances'] = [{'name': '10K', 'fee': 30000}, {'name': '5K', 'fee': 15000}]
        self.review.save()
        self.assertContains(self.client.get(self.url), 'value="30000"')
        data = {**self.data, 'courses-new-add-TOTAL_FORMS': '3', 'courses-new-add-INITIAL_FORMS': '2',
                'courses-new-add-0-include': 'on', 'courses-new-add-0-name': '10K 일반',
                'courses-new-add-0-fee': '28000', 'courses-new-add-1-name': '5K', 'courses-new-add-1-fee': '15000'}
        response = self.client.post(self.url, {**data, 'official_url': ''})
        self.assertContains(response, 'value="28000"')
        self.assertFalse(Race.objects.exists())
        self.assertRedirects(self.client.post(self.url, data), self.url)
        self.assertEqual(Race.objects.get().distances, [{'name': '10K 일반', 'fee': 28000, 'distance_meter': 10000}])

    def test_invalid_or_stale_course_edit_and_exclusion_do_not_change_race(self) -> None:
        race = self._match()
        race.distances = [{'name': '10K', 'fee': 10000}]
        race.save()
        field = f'courses-{race.pk}-existing-0-fee'
        data = {'action': 'approve', 'target': race.pk, 'confirmed': 'on',
                f'version_{race.pk}': race.updated_at.isoformat(), 'location': '새 장소', field: '-1'}
        self.assertContains(self.client.post(self.url, data), '참가비를 확인')
        Race.objects.filter(pk=race.pk).update(updated_at=race.updated_at + timedelta(seconds=1))
        response = self.client.post(self.url, {**data, field: '35000'})
        self.assertContains(response, '새로고침')
        self.assertNotContains(response, 'value="35000"')
        self.review.refresh_from_db()
        self.assertEqual(self.review.status, 'pending')
        self.assertRedirects(self.client.post(self.url, {**data, 'action': 'exclude'}), self.url)
        race.refresh_from_db()
        self.assertEqual(race.location, '현재 등록 장소')
        self.assertEqual(race.distances[0]['fee'], 10000)

    def test_course_inputs_are_scoped_to_the_selected_match(self) -> None:
        first = self._match()
        first.distances = ['10K']
        first.save()
        second = Race.objects.create(
            title='다른 마라톤', slug='other-marathon', race_date=first.race_date, sport='running',
            location='한강공원', region='서울', organizer='협회', official_url='https://other.kr/race',
            distances=[{'name': '5K', 'fee': 12000}],
        )
        self.review.payload['matches'].append({'id': second.pk})
        self.review.save()
        response = self.client.get(self.url)
        self.assertContains(response, f'courses-{first.pk}-existing-0-fee')
        self.assertContains(response, f'courses-{second.pk}-existing-0-fee')
        data = {'action': 'approve', 'confirmed': 'on', 'target': second.pk,
                f'version_{second.pk}': second.updated_at.isoformat(),
                f'courses-{first.pk}-existing-0-fee': '99000',
                f'courses-{second.pk}-existing-0-fee': '13000'}
        self.assertRedirects(self.client.post(self.url, data), self.url)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.distances, ['10K'])
        self.assertEqual(second.distances, [{'name': '5K', 'distance_meter': 5000, 'fee': 13000}])

    def test_replace_existing_courses_only_on_approval(self) -> None:
        race = self._match()
        race.distances = ['JTR', '70']
        race.save()
        prefix = f'courses-{race.pk}'
        self.assertContains(self.client.get(self.url), f'name="{prefix}-existing-0-remove"')
        data: dict[str, Any] = {
            'action': 'approve', 'confirmed': 'on', 'target': race.pk, f'version_{race.pk}': race.updated_at.isoformat(),
            f'{prefix}-existing-0-remove': 'on', f'{prefix}-existing-1-remove': 'on',
            f'{prefix}-add-TOTAL_FORMS': '4', f'{prefix}-add-INITIAL_FORMS': '0',
        }
        expected = []
        for index, (name, fee) in enumerate([('JTR 70', 220000), ('JTR 38P', 150000), ('JTR 20', 120000), ('JTR 5', 60000)]):
            data.update({f'{prefix}-add-{index}-include': 'on', f'{prefix}-add-{index}-name': name,
                         f'{prefix}-add-{index}-fee': fee})
            expected.append({'name': name, 'fee': fee})
        for invalid in ({f'{prefix}-existing-0-fee': '100'}, {f'{prefix}-existing-0-remove': 'x'},
                        {f'{prefix}-add-1-fee': '-1'}, {'confirmed': ''}):
            response = self.client.post(self.url, {**data, **invalid})
            self.assertEqual(response.status_code, 200)
            race.refresh_from_db()
            self.assertEqual(race.distances, ['JTR', '70'])
        self.assertRedirects(self.client.post(self.url, data), self.url)
        race.refresh_from_db()
        self.assertEqual(race.distances, expected)
        self.assertTrue(race.is_field_locked('distances'))
        self.assertContains(self.client.get(self.url), 'JTR 70 220,000원')

    def test_exclusion_ignores_removal_checkboxes(self) -> None:
        race = self._match()
        race.distances = ['10K', '5K']
        race.save()
        data = {'action': 'exclude', 'target': race.pk, f'courses-{race.pk}-existing-0-remove': 'on',
                f'version_{race.pk}': race.updated_at.isoformat()}
        self.assertRedirects(self.client.post(self.url, data), self.url)
        race.refresh_from_db()
        self.assertEqual(race.distances, ['10K', '5K'])

    def test_updated_review_requires_refresh_before_decision(self) -> None:
        self.review.payload['revision'] = 'updated'
        self.review.save()
        self.assertContains(self.client.get(self.url), 'name="review_revision" value="updated"')
        for action in ('exclude', 'approve'):
            response = self.client.post(self.url, {**self.data, 'action': action, 'review_revision': 'old'})
            self.assertEqual(response.status_code, 409)
        self.review.refresh_from_db()
        self.assertEqual(self.review.status, self.review.STATUS_PENDING)
        self.assertFalse(Race.objects.exists())
