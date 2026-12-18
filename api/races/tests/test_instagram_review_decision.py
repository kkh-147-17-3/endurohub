from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from threading import Barrier
from typing import Any
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth.models import AnonymousUser, Permission, User
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, connections
from django.test import TestCase, TransactionTestCase

from accounts.models import RaceEmailChange, RaceRecord
from races.models import InstagramRaceReview, Race, RaceAlias, RaceParticipation
from races.services.instagram_review_decision import approve_review, exclude_review


_DETAILS: dict[str, Any] = {
    'title': '금산 마라톤 페스타', 'sport': 'running', 'race_date': date(2027, 4, 10),
    'region': '충남', 'location': '금산 인삼 엑스포 광장', 'organizer': '전국마라톤협회',
    'official_url': 'https://mara1080.com/event/abc', 'registration_end': '2027-03-31',
}


def _review(*matches: int) -> InstagramRaceReview:
    return InstagramRaceReview.objects.create(
        fingerprint=f'{InstagramRaceReview.objects.count() + 1:064d}',
        bucket='duplicates' if matches else 'review',
        payload={'matches': [{'id': pk} for pk in matches], 'source_url': 'https://www.instagram.com/p/abc/'},
    )


class ReviewDecisionTests(TestCase):
    def setUp(self) -> None:
        self.actor = User.objects.create_superuser(username='reviewer')

    def approve(self, review: InstagramRaceReview, details: dict[str, Any],
                target: Race | None = None) -> Race:
        return approve_review(
            review.pk, actor=self.actor, details=details, target_id=target.pk if target else None,
            target_version=target.updated_at.isoformat() if target else None, note='  참가 자격 확인  ',
        )

    def test_manual_race_and_audit_saved_once(self) -> None:
        review = _review()
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            race = self.approve(review, _DETAILS)
        self.assertTrue(callbacks)
        race.refresh_from_db()
        review.refresh_from_db()
        self.assertEqual((race.source, race.source_url), ('manual', _DETAILS['official_url']))
        self.assertEqual(race.registration_end, date(2027, 3, 31))
        self.assertTrue(race.slug)
        self.assertTrue(race.is_verified)
        self.assertEqual(race.verified_by, self.actor.get_username())
        self.assertIsNone(race.status)
        self.assertEqual((review.status, review.race, review.decided_by), ('approved', race, self.actor))
        self.assertIsNotNone(review.decided_at)
        self.assertEqual(review.decision_note, '참가 자격 확인')
        with self.assertRaises(ValidationError):
            self.approve(review, _DETAILS)
        with self.assertRaises(ValidationError):
            exclude_review(review.pk, actor=self.actor)
        self.assertEqual(Race.objects.count(), 1)

    def test_exclusion_is_final_and_never_writes_a_race(self) -> None:
        review = _review()
        exclude_review(review.pk, actor=self.actor, note='프로 전용')
        review.refresh_from_db()
        self.assertEqual((review.status, review.race, review.decided_by), ('excluded', None, self.actor))
        self.assertEqual(review.decision_note, '프로 전용')
        with self.assertRaises(ValidationError):
            self.approve(review, _DETAILS)
        self.assertFalse(Race.objects.exists())

    def test_permissions_are_enforced_even_without_admin_forms(self) -> None:
        review = _review()
        with self.assertRaises(PermissionDenied):
            exclude_review(review.pk, actor=AnonymousUser())
        user = User.objects.create_user(username='staff', is_staff=True)
        with self.assertRaises(PermissionDenied):
            exclude_review(review.pk, actor=user)
        perms = Permission.objects.filter(content_type__app_label='races')
        user.user_permissions.add(perms.get(codename='change_instagramracereview'))
        self.actor = User.objects.get(pk=user.pk)
        with self.assertRaises(PermissionDenied):
            self.approve(review, _DETAILS)
        user.user_permissions.add(perms.get(codename='add_race'))
        self.actor = User.objects.get(pk=user.pk)
        race = self.approve(review, _DETAILS)
        update = _review(race.pk)
        with self.assertRaises(PermissionDenied):
            self.approve(update, {'location': '변경 장소'}, race)
        user.is_staff = False
        with self.assertRaises(PermissionDenied):
            exclude_review(update.pk, actor=user)

    def test_update_preserves_blanks_and_identity_locks_edited_fields_and_records_change(self) -> None:
        race = self.approve(_review(), _DETAILS)
        Race.objects.filter(pk=race.pk).update(source='crawl', external_id='source-id', locked_fields=['title'])
        race.refresh_from_db()
        slug = race.slug
        self.approve(_review(race.pk), {'title': '  ', 'registration_end': None, 'location': '인삼시장 입구'}, race)
        race.refresh_from_db()
        self.assertEqual((race.source, race.external_id, race.slug), ('crawl', 'source-id', slug))
        self.assertEqual((race.title, race.location), (_DETAILS['title'], '인삼시장 입구'))
        self.assertEqual(race.registration_end, date(2027, 3, 31))
        self.assertCountEqual(race.locked_fields or [], ['title', 'location'])
        self.assertEqual(RaceEmailChange.objects.get().race_id, race.pk)

    def test_explicit_status_only_and_blank_preserves_an_override(self) -> None:
        race = self.approve(_review(), {**_DETAILS, 'status': 'registration_open'})
        self.assertEqual(race.status, 'registration_open')
        Race.objects.filter(pk=race.pk).update(schedule_under_review=True)
        self.approve(_review(race.pk), {'status': 'registration_closed'}, race)
        race.refresh_from_db()
        self.assertTrue(race.is_verified)
        self.assertFalse(race.schedule_under_review)
        self.assertEqual(race.status, 'registration_closed')
        self.approve(_review(race.pk), {'status': ''}, race)
        race.refresh_from_db()
        self.assertEqual(race.status, 'registration_closed')
        Race.objects.filter(pk=race.pk).update(status='cancelled')
        with self.assertRaises(ValidationError):
            self.approve(_review(race.pk), {'status': 'registration_open'}, race)

    def test_cannot_replace_a_locked_field_or_save_a_stale_target(self) -> None:
        race = self.approve(_review(), _DETAILS)
        review = _review(race.pk)
        Race.objects.filter(pk=race.pk).update(locked_fields=['location'])
        with self.assertRaisesMessage(ValidationError, '잠긴 항목'):
            self.approve(review, {'location': '다른 장소'}, race)
        Race.objects.filter(pk=race.pk).update(updated_at=race.updated_at + timedelta(seconds=1))
        with self.assertRaisesMessage(ValidationError, '새로고침'):
            self.approve(review, {'title': '수정'}, race)
        with self.assertRaises(ValidationError):
            approve_review(review.pk, actor=self.actor, details=_DETAILS, target_id=race.pk, target_version=None)
        review.refresh_from_db()
        self.assertEqual(review.status, 'pending')
        self.assertFalse(RaceEmailChange.objects.exists())

    def test_only_recorded_matches_can_be_changed_and_never_created_again(self) -> None:
        race = self.approve(_review(), _DETAILS)
        for review in (_review(), _review(race.pk + 1)):
            with self.assertRaisesMessage(ValidationError, '연결된 기존 대회'):
                self.approve(review, {'title': '변경'}, race)
        with self.assertRaisesMessage(ValidationError, '후보 중'):
            self.approve(_review(race.pk), _DETAILS)
        race.refresh_from_db()
        self.assertEqual(race.title, _DETAILS['title'])

    def test_catches_new_collision_by_url_title_period_or_merged_alias(self) -> None:
        review = _review()
        race = self.approve(_review(), _DETAILS)
        for details in [
            {'title': '새 제목', 'official_url': 'https://www.mara1080.com/event/abc/?utm_source=social'},
            {'official_url': 'https://other.kr/guide', 'title': '금산 마라톤 페스타 대회',
             'race_date': '2027-04-08', 'race_end_date': '2027-04-11'},
        ]:
            with self.assertRaisesMessage(ValidationError, '중복'):
                self.approve(review, {**_DETAILS, **details})
        RaceAlias.objects.create(
            alias='old', race=race, source_race_id=42, source_slug='old', source_url='http://www.other.kr/merged/',
        )
        with self.assertRaisesMessage(ValidationError, '병합'):
            self.approve(review, {**_DETAILS, 'title': '다른 대회', 'official_url': 'https://other.kr/merged'})
        self.assertEqual(Race.objects.count(), 1)

    def test_invalid_dates_fields_or_private_urls_remain_pending(self) -> None:
        review = _review()
        invalid: list[dict[str, Any]] = [
            {'sport': 'marathon'}, {'region': '잘못된 지역'}, {'organizer': ' '}, {'title': 'a' * 201},
            {'race_date': '2027-02-30'}, {'race_date': '20270410'}, {'race_end_date': '2027-04-09'},
            {'registration_end': '2027-04-11'}, {'registration_start': '2027-04-01'},
            {'status': 'open'}, {'status': 'cancelled'}, {'locked_fields': []}, {'source': 'crawl'}, {'slug': 'rewrite'},
        ]
        invalid += [{'official_url': value} for value in (
            '', 'http://example.com/', 'https://localhost/', 'https://127.0.0.1/', 'https://[::1]/',
            'https://user@public.kr/', 'https://public.kr:8181/', 'https://www.instagram.com/p/xyz/',
            'https://example.org/?access_token=private', 'https://example.internal/',
        )]
        for overrides in invalid:
            with self.subTest(overrides=overrides), self.assertRaises(ValidationError):
                self.approve(review, {**_DETAILS, **overrides})
        self.assertFalse(Race.objects.exists())
        review.refresh_from_db()
        self.assertEqual(review.status, 'pending')

    def test_course_edits_cannot_replace_metadata_duplicate_or_bypass_locks(self) -> None:
        race = self.approve(_review(), {**_DETAILS, 'distances': [{'name': '10K', 'fee': 30000}]})
        review = _review(race.pk)
        invalid = [
            {'index': 0, 'fee': fee} for fee in (-1, True, 1.5, '20000', 10000001, None)
        ] + [
            {'name': '10 km', 'fee': 10000}, {'name': ' ', 'fee': 1},
            {'index': 1, 'fee': 0}, {'index': -1, 'fee': 0},
            {'index': 0, 'fee': 1, 'distance_meter': 1}, {'name': '5K', 'fee': 1, 'start_time': '12:00'},
        ]
        for edit in invalid:
            with self.subTest(edit=edit), self.assertRaises(ValidationError):
                self.approve(review, {'distances': [edit]}, race)
        Race.objects.filter(pk=race.pk).update(locked_fields=['distances'])
        with self.assertRaisesMessage(ValidationError, '잠긴 항목'):
            self.approve(review, {'distances': [{'index': 0, 'fee': 40000}]}, race)
        race.refresh_from_db()
        review.refresh_from_db()
        self.assertEqual(race.distances, [{'name': '10K', 'fee': 30000, 'distance_meter': 10000}])
        self.assertEqual(review.status, 'pending')

    def test_delete_part_of_existing_courses_and_edit_other_start_by_original_index(self) -> None:
        race = self.approve(_review(), _DETAILS)
        keep = {'name': '10K', 'start_time': '08:30', 'distance_meter': 10100, 'fee': 50000}
        race.distances = [{**keep, 'start_time': '08:00'}, '5K', keep]
        race.save()
        review = _review(race.pk)
        self.approve(review, {'distances': [
            {'index': 0, 'remove': True}, {'index': 2, 'fee': 0},
        ]}, race)
        race.refresh_from_db()
        self.assertEqual(race.distances, ['5K', {**keep, 'fee': 0}])

    def test_removal_respects_race_version_field_lock_and_referenced_courses(self) -> None:
        race = self.approve(_review(), _DETAILS)
        race.distances = ['10K', '5K', '3K']
        race.save()
        review = _review(race.pk)
        RaceRecord.objects.create(race=race, user=self.actor, course_code='10K', distance='10K',
                                  sport='running', duration_seconds=3600)
        RaceParticipation.objects.create(race=race, user=self.actor, planned_codes=['5K'])
        removal = {'index': 2, 'remove': True}
        for edits in ([{'index': 0, 'remove': True}], [{'index': 1, 'remove': True}],
                      [{'index': -1, 'remove': True}], [{'index': 2, 'remove': 1}],
                      [removal, removal], [removal, {'index': 2, 'fee': 0}]):
            with self.subTest(edits=edits), self.assertRaises(ValidationError):
                self.approve(review, {'distances': edits}, race)
        Race.objects.filter(pk=race.pk).update(locked_fields=['distances'])
        with self.assertRaisesMessage(ValidationError, '잠긴 항목'):
            self.approve(review, {'distances': [removal]}, race)
        Race.objects.filter(pk=race.pk).update(locked_fields=[], updated_at=race.updated_at + timedelta(seconds=1))
        with self.assertRaisesMessage(ValidationError, '새로고침'):
            self.approve(review, {'distances': [removal]}, race)
        race.refresh_from_db()
        review.refresh_from_db()
        self.assertEqual(race.distances, ['10K', '5K', '3K'])
        self.assertEqual(review.status, 'pending')
        self.approve(review, {'distances': [removal]}, race)
        race.refresh_from_db()
        self.assertEqual(race.distances, ['10K', '5K'])

    def test_decision_failure_rolls_back_race_and_reviewed_change_together(self) -> None:
        review = _review()
        with patch.object(InstagramRaceReview, 'save', side_effect=RuntimeError), self.assertRaises(RuntimeError):
            self.approve(review, _DETAILS)
        self.assertFalse(Race.objects.exists())
        race = self.approve(review, _DETAILS)
        update = _review(race.pk)
        with patch.object(InstagramRaceReview, 'save', side_effect=RuntimeError), self.assertRaises(RuntimeError):
            self.approve(update, {'location': '새 장소'}, race)
        race.refresh_from_db()
        self.assertEqual(race.location, _DETAILS['location'])
        self.assertFalse(RaceEmailChange.objects.exists())


@skipUnless(connection.vendor == 'postgresql', 'PostgreSQL row locks required')
class ConcurrentReviewTests(TransactionTestCase):
    def test_only_one_of_approve_and_exclude_can_commit(self) -> None:
        actor = User.objects.create_superuser(username='admin')
        review = _review()
        barrier = Barrier(2)

        def decide(approve: bool) -> bool:
            try:
                barrier.wait(timeout=10)
                if approve:
                    approve_review(review.pk, actor=actor, details=_DETAILS, target_id=None, target_version=None)
                else:
                    exclude_review(review.pk, actor=actor)
                return True
            except ValidationError:
                return False
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(decide, [True, False]), [True, False])
        review.refresh_from_db()
        self.assertIn(review.status, ['approved', 'excluded'])
        self.assertEqual(Race.objects.count(), int(review.status == 'approved'))
