"""Price visibility and review history across repeated organizer observations."""
import json
from copy import deepcopy
from datetime import date
from io import StringIO
from typing import Any
from unittest.mock import patch

from django.core.management import call_command
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from races.listing_cache import invalidate_listings, listing_key
from races.models import Race, RacePendingChange
from races.services.enrichment import identity


def course(label: str = '일반', price: int = 50000, *, name: str = '5km') -> dict[str, Any]:
    option = {'name': label, 'price': price, 'general': True, 'giveaways': ['티셔츠', '메달']}
    return {'name': name, 'fee': price, 'fee_options': [option]}


@override_settings(ADMIN_SECRET='test')
class FeeReviewTests(TransactionTestCase):
    def setUp(self) -> None:
        # Page views are saved on a thread, which locks the SQLite table these tests write to.
        self.enterContext(patch('races.views.track'))
        invalidate_listings()
        self.addCleanup(invalidate_listings)
        self.race = Race.objects.create(
            slug='road', title='바닷길 달리기', source='crawl', sport='marathon', region='서울',
            race_date=date(2099, 3, 1), location='광장', official_url='https://run.example/',
            distances=[course()],
        )
        self.race.refresh_from_db()
        self.pending = self.race.pending_changes.filter(status='pending', field_name='distances')

    def submit(self, rows: list[dict[str, Any]], **kwargs: Any) -> Any:
        response = self.client.post('/api/v1/admin/races/road/enrichment/', {
            'identity': identity(self.race), 'detailUrl': 'https://run.example/guide',
            'distances': rows, **kwargs,
        }, content_type='application/json', HTTP_AUTHORIZATION='Bearer test')
        self.assertEqual(response.status_code, 200, response.content)
        self.race.refresh_from_db()
        return response.json()

    def detail(self) -> Any:
        return self.client.get('/api/v1/races/road/').json()['race']

    def legacy(self, **changes: Any) -> RacePendingChange:
        """Reproduce the previous writer, including its name-only confirmation."""
        guide = 'https://run.example/guide'
        self.race.schedule_under_review = True
        self.race.save()
        before = self.race.distances
        assert isinstance(before, list)
        after = deepcopy(before)
        for row in after:
            row['fee_options'][0]['name'] = '기본'
        after[-1].update(changes)
        review = self.race.pending_changes.create(
            source='organizer', field_name='distances', old_value=json.dumps(before, ensure_ascii=False),
            new_value=json.dumps(after, ensure_ascii=False),
            organizer_data={'identity': identity(self.race), 'url': guide},
        )
        self.race.official_evidence = {
            'identity': identity(self.race), 'url': guide, 'snapshot': before, 'proposal': review.pk,
            'disputed': [row['name'] for row in before], 'courses': [{'name': row['name']} for row in before],
            'corroborating_url': 'https://run.example/notice',
        }
        self.race.save(update_fields=['official_evidence'])
        return review

    def test_single_general_aliases_preserve_the_original_and_do_not_queue_a_review(self) -> None:
        before, stamp = self.race.distances, self.race.updated_at
        for label in ('기본', '일반 참가', '기본 참가', '일반 참가비', '기본 참가비', '일반'):
            with self.subTest(label=label):
                self.submit([course(label, name='5K')])
                self.assertFalse(self.pending.exists())
                self.assertEqual(self.race.distances, before)
                self.assertEqual(self.race.updated_at, stamp)
                self.assertEqual(self.detail()['entryFee'], [{'distance': '5km', 'fee': '50000'}])

    def test_changed_amounts_stay_pending_at_the_last_published_price(self) -> None:
        self.race.distances = [course(), course(name='10km')]
        self.race.schedule_under_review = True
        self.race.save()
        for _ in range(2):
            self.submit([course('기본', 55000), course(price=45000, name='10km')])
        change = self.pending.get()
        self.assertEqual([r['fee'] for r in json.loads(change.new_value or '')], [55000, 45000])
        detail = self.detail()
        for rows in (detail['distances'], detail['officialConfirmation']['courses']):
            self.assertEqual([r.get('fee') for r in rows], [50000, 50000])
            self.assertEqual([r['feeOptions'] for r in rows], [course()['fee_options']] * 2)
        self.assertEqual([r['fee'] for r in detail['entryFee']], ['50000', '50000'])

    def test_recheck_retires_only_the_old_alias_review_and_repairs_confirmation(self) -> None:
        review = self.legacy()
        saved = (review.old_value, review.new_value, review.organizer_data)
        before = self.race.distances
        untouched = self.race.pending_changes.create(field_name='title', source='roadrun', new_value='변경')
        self.assertEqual(self.detail()['officialConfirmation']['courses'][0]['fee'], 50000)
        for label in ('일반', '기본'):
            self.submit([course(label)], location=self.race.location, corroboratingUrl='https://run.example/notice')
            self.assertFalse(self.pending.exists())
            self.assertTrue(self.race.schedule_under_review)
            self.assertEqual(self.race.distances, before)
            self.assertNotIn('proposal', self.race.official_evidence or {})
            self.assertEqual(self.detail()['officialConfirmation']['courses'][0]['feeOptions'], course()['fee_options'])
        review.refresh_from_db()
        self.assertEqual((review.status, review.reviewed_by), ('superseded', 'system'))
        self.assertIsNotNone(review.reviewed_at)
        self.assertEqual((review.old_value, review.new_value, review.organizer_data), saved)
        self.assertFalse(review.approve('late'))
        self.assertEqual(self.race.pending_changes.get(status='pending'), untouched)

    def test_mixed_review_survives_rechecks_with_either_label_and_keeps_old_prices(self) -> None:
        self.race.distances = [course(name='21.0975km'), course()]
        change = self.legacy(**{k: v for k, v in course('기본', 55000).items() if k != 'name'})
        old_proof = deepcopy(self.race.official_evidence)
        assert isinstance(old_proof, dict)
        for price in (55000, 50000):
            self.submit([course(name='Half'), course(price=price)], location=self.race.location,
                        corroboratingUrl=old_proof['corroborating_url'])
            self.assertEqual(self.pending.get().new_value, change.new_value)
            self.assertEqual(self.race.official_evidence, old_proof)
            detail = self.detail()
            self.assertEqual([c.get('fee') for c in detail['officialConfirmation']['courses']], [50000, 50000])
            self.assertEqual([c['fee'] for c in detail['entryFee']], ['50000', '50000'])

    def test_alias_with_different_gifts_remains_reviewable_at_the_stored_price(self) -> None:
        wanted = course('기본')
        wanted['fee_options'][0]['giveaways'] = ['기능성 티셔츠', '메달']
        self.race.schedule_under_review = True
        self.race.save()
        self.submit([wanted])
        change = self.pending.get()
        self.assertEqual(json.loads(change.new_value or '')[0]['fee_options'], wanted['fee_options'])
        self.submit([course()])
        self.assertEqual(self.pending.get(), change)
        public = self.detail()
        self.assertEqual(public['entryFee'], [{'distance': '5km', 'fee': '50000'}])
        self.assertEqual(public['officialConfirmation']['courses'][0]['feeOptions'], course()['fee_options'])

    def test_conflicting_official_sources_still_hide_only_the_affected_course_on_recheck(self) -> None:
        self.race.distances = [course(name='10km'), course()]
        self.race.schedule_under_review = True
        self.race.save()
        self.submit([course(name='10km'), course(price=55000)])
        review = self.pending.get()
        self.submit([course(name='10km'), course()], feeConflicts=['5km'],
                    reviewNotices=['5km 50000원 / 55000원'], sources=['https://run.example/guide'])
        for _ in range(2):
            public = self.detail()
            self.assertEqual(self.pending.get(), review)
            self.assertEqual(public['entryFee'], [{'distance': '10km', 'fee': '50000'}])
            for rows in (public['distances'], public['officialConfirmation']['courses']):
                self.assertEqual([r.get('fee') for r in rows], [50000, None])
                self.assertNotIn('feeOptions', rows[-1])
            self.submit([course(name='10km'), course(price=55000)])

    def test_official_venue_detail_cannot_release_disputed_products_or_hide_price_only_changes(self) -> None:
        self.race.distances = [
            {'name': '21.0975km', 'fee': 40000}, {'name': '10km', 'fee': 50000},
            {'name': '5km', 'fee': 65000},
        ]
        self.race.save()
        offer = course(price=40000)
        offer['fee_options'].append({'name': '마니아', 'general': False, 'price': 30000})
        self.submit([{'name': '21.0975km', 'fee': 60000}, {'name': '10km', 'fee': 50000}, offer])
        change = self.pending.get()
        original = (change.old_value, change.new_value, change.organizer_data)
        for venue in ('광장', '광장 (2번 출구에서 600m)', '한강공원 광장 쪽'):
            # A follow-up may supply only a location or a different partial reading.
            self.submit([{'name': '10km', 'fee': 50000}], location=venue)
            self.assertEqual(self.race.location, venue)
            change = self.pending.get()
            self.assertEqual((change.old_value, change.new_value, change.organizer_data), original)
            public = self.detail()
            self.assertEqual([r.get('fee') for r in public['distances']], [40000, 50000, None])
            self.assertEqual([r['distance'] for r in public['entryFee']], ['21.0975km', '10km'])
            self.assertNotIn('feeOptions', public['distances'][2])
            assert isinstance(self.race.distances, list)
            self.assertEqual(self.race.distances[2]['fee'], 65000)

    def test_existing_venue_edit_masks_old_unsupported_offers_on_all_surfaces_without_writes(self) -> None:
        self.race.distances = [
            {'name': '21.0975km', 'fee': 40000}, {'name': '10km', 'fee': 50000},
            {'name': '5km', 'fee': 65000},
        ]
        self.race.save()
        rows = [course(name=name, price=fee) for name, fee in
                [('21.0975km', 60000), ('10km', 50000), ('5km', 40000)]]
        for i in (0, 2):
            rows[i]['fee_options'].append({'name': '마니아', 'general': False, 'price': rows[i]['fee'] - 10000})
        self.submit(rows)
        prior = self.race.official_evidence
        review = self.pending.get()
        self.submit([{'name': '10km'}], location='광장 (2번 출구)')
        # The previous worker updated the venue, leaving the old proof on the race.
        Race.objects.filter(pk=self.race.pk).update(official_evidence=prior)
        invalidate_listings()
        listing, = self.client.get('/api/v1/races/', {'name': self.race.title}).json()['results']
        year, = self.client.get('/api/v1/races/year/2099/').json()['races']['3']
        for row in [self.detail(), listing, year]:
            self.assertEqual(row['entryFee'], [{'distance': '10km', 'fee': '50000'}])
            self.assertEqual([r.get('fee') for r in row['distances']], [None, 50000, None])
        self.race.refresh_from_db()
        self.assertEqual(self.race.official_evidence, prior)
        self.assertEqual(self.pending.get(), review)
        self.assertNotIn('officialConfirmation', self.detail())
        call_command('repair_fee_reviews', '--apply', stdout=StringIO())
        self.assertEqual(self.pending.get().organizer_data, review.organizer_data)

    def test_schedule_confirmation_after_venue_edit_does_not_publish_conflicting_prices(self) -> None:
        self.race.schedule_under_review = True
        self.race.distances = [course(name='10km'), course()]
        self.race.save()
        rows = [course(name='10km'), course()]
        self.submit(rows, feeConflicts=['5km'], reviewNotices=['5km 50000원 / 55000원'],
                    sources=['https://run.example/guide'])
        notice = self.race.pending_changes.get(field_name='organizer_notices')
        for location in ('광장', '광장 (2번 출구)'):
            self.submit(rows, location=location)
            info = self.detail()
            self.assertEqual(info['entryFee'], [{'distance': '10km', 'fee': '50000'}])
            for group in (info['distances'], info['officialConfirmation']['courses']):
                self.assertEqual([r.get('fee') for r in group], [50000, None])
                self.assertNotIn('feeOptions', group[1])
        self.assertEqual(self.race.pending_changes.get(field_name='organizer_notices', status='pending'), notice)

    def test_venue_history_never_authorizes_old_approvals_or_evidence_from_another_date(self) -> None:
        self.submit([course('기념품 미지급', 40000)])
        ticket = self.pending.get()
        old = self.race.official_evidence
        self.submit([{'name': '5km'}], location='광장 1번 출구')
        Race.objects.filter(pk=self.race.pk).update(official_evidence=old)
        self.assertFalse(self.detail()['entryFee'])
        Race.objects.filter(pk=self.race.pk).update(race_date=date(2099, 3, 2))
        self.assertEqual(self.detail()['entryFee'], [{'distance': '5km', 'fee': '50000'}])
        Race.objects.filter(pk=self.race.pk).update(race_date=self.race.race_date)
        self.assertFalse(ticket.approve('late'))
        self.race.refresh_from_db()
        assert isinstance(self.race.distances, list)
        self.assertEqual(self.race.distances[0]['fee'], 50000)

    def test_venue_history_preserves_the_review_without_confirming_an_unseen_course(self) -> None:
        self.race.schedule_under_review = True
        self.race.distances = [course(name='10km'), course()]
        self.race.save()
        offer = course('기념품 미지급', 40000)
        self.submit([course(name='10km'), offer])
        before = self.pending.get()
        self.submit([course(name='10km')], location='공원 입구')
        public = self.detail()
        self.assertEqual([r.get('fee') for r in public['distances']], [50000, None])
        self.assertEqual(self.pending.get(), before)
        self.assertEqual([(c['name'], c.get('fee')) for c in public['officialConfirmation']['courses']],
                         [('10km', 50000)])
        self.assertEqual((self.race.official_evidence or {})['proposal'], before.pk)

    def test_repair_is_dry_by_default_and_only_changes_eligible_history_once(self) -> None:
        change = self.legacy()
        old = self.race.official_evidence
        stored = self.race.distances
        key = listing_key('fees')
        output = StringIO()
        call_command('repair_fee_reviews', stdout=output)
        self.assertIn(f'race={self.race.pk} review={change.pk}', output.getvalue())
        self.assertEqual(self.pending.get(), change)
        self.race.refresh_from_db()
        self.assertEqual(self.race.official_evidence, old)
        self.assertEqual(key, listing_key('fees'))
        call_command('repair_fee_reviews', '--apply', '--id', str(self.race.pk), stdout=output)
        self.assertNotEqual(key, listing_key('fees'))
        self.race.refresh_from_db()
        self.assertEqual(self.race.distances, stored)
        assert isinstance(old, dict) and isinstance(self.race.official_evidence, dict)
        self.assertEqual(self.race.official_evidence['corroborating_url'], old['corroborating_url'])
        self.assertNotIn('proposal', self.race.official_evidence or {})
        self.assertEqual(self.detail()['officialConfirmation']['courses'][0]['fee'], 50000)
        assert isinstance(self.race.field_sources, dict)
        self.assertEqual(self.race.field_sources['distances']['source'], 'official')
        change.refresh_from_db()
        self.assertEqual((change.status, change.reviewed_by), ('superseded', 'system'))
        stamp = self.race.updated_at
        call_command('repair_fee_reviews', '--apply', stdout=output)
        self.race.refresh_from_db()
        self.assertEqual(self.race.updated_at, stamp)

    def test_approval_changes_only_the_published_fee_not_the_schedule_confirmation(self) -> None:
        self.race.schedule_under_review = True
        self.race.save()
        self.submit([course(price=55000)], location=self.race.location,
                    corroboratingUrl='https://run.example/notice')
        change = self.pending.get()
        self.assertEqual(self.detail()['officialConfirmation']['courses'][0]['fee'], 50000)
        self.assertTrue(change.approve('editor'))
        info = self.detail()
        self.assertTrue(info['scheduleUnderReview'])
        self.assertEqual(info['entryFee'], [{'distance': '5km', 'fee': '55000'}])
        confirmation = info['officialConfirmation']
        self.assertEqual(confirmation['corroboratingUrl'], 'https://run.example/notice')
        self.assertEqual(confirmation['courses'][0]['fee'], 55000)
        self.assertEqual(confirmation['courses'][0]['feeOptions'], course(price=55000)['fee_options'])

    def test_rejection_keeps_old_confirmation_without_auto_approving_a_gift_change(self) -> None:
        change = self.legacy(fee_options=[dict(course('기본')['fee_options'][0], giveaways=['기능성 티셔츠'])])
        self.assertTrue(change.reject('editor'))
        self.race.refresh_from_db()
        assert isinstance(self.race.distances, list)
        self.assertEqual(self.race.distances[0]['fee_options'], course()['fee_options'])
        self.assertEqual(self.detail()['officialConfirmation']['courses'][0]['feeOptions'], course()['fee_options'])
        change.refresh_from_db()
        self.assertEqual((change.reviewed_by, change.status), ('editor', 'rejected'))

    def test_repeating_a_rejected_amount_with_an_alias_does_not_reopen_or_hide_it(self) -> None:
        self.race.schedule_under_review = True
        self.race.save()
        self.submit([course(price=55000)])
        self.assertTrue(self.pending.get().reject('editor'))
        for label in ('일반', '기본'):
            with self.subTest(label=label):
                self.submit([course(label, 55000)])
                self.assertFalse(self.pending.exists())
                info = self.detail()
                self.assertEqual(info['officialConfirmation']['courses'][0]['fee'], 50000)
                self.assertEqual(info['entryFee'], [{'distance': '5km', 'fee': '50000'}])
        self.submit([course('기본', 56000)])
        self.assertEqual(json.loads(self.pending.get().new_value or '')[0]['fee'], 56000)

    def test_rejecting_an_eligibility_change_invalidates_cached_lists(self) -> None:
        self.submit([course('군민')])
        self.assertIsNone(self.detail().get('entryFee'))
        previous = listing_key('fees')
        self.assertTrue(self.pending.get().reject('admin'))
        self.assertNotEqual(previous, listing_key('fees'))
        self.assertEqual(self.detail()['entryFee'], [{'distance': '5km', 'fee': '50000'}])

    def test_reordered_choices_keep_their_labels_but_a_renamed_product_is_not_an_alias(self) -> None:
        choices = [
            {'name': '일반', 'price': 50000, 'general': True},
            {'name': '운동화', 'price': 99000, 'general': True},
        ]
        self.race.distances = [{'name': '5km', 'fee': 50000, 'fee_options': choices}]
        self.race.save()
        self.submit([{'name': '5km', 'feeOptions': choices[::-1]}])
        self.assertFalse(self.pending.exists())
        self.assertEqual(self.detail()['distances'][0]['feeOptions'], choices)
        self.submit([{'name': '5km', 'feeOptions': [dict(choices[0], name='기본'), choices[1]]}])
        self.assertTrue(self.pending.exists())
        self.assertIsNone(self.detail().get('entryFee'))

    def test_repair_leaves_locks_and_stale_or_uncertain_evidence_untouched(self) -> None:
        change = self.legacy()
        proof = self.race.official_evidence
        assert isinstance(proof, dict)
        updates: list[dict[str, Any]] = [
            {'locked_fields': ['distances']}, {'auto_update_enabled': False}, {'source': 'manual'},
            {'field_sources': {'distances': {'source': 'admin'}}}, {'verified_at': timezone.now()},
            {'official_evidence': {**proof, 'snapshot': []}},
            {'official_evidence': {**proof, 'identity': 'stale'}},
            {'official_evidence': {**proof, 'proposal': change.pk + 1}},
            {'official_evidence': {**proof, 'fee_review': {'proposal': 100, 'disputed': ['5km']}}},
            {'official_evidence': {**proof, 'venue_conflict': True}},
            {'official_evidence': {**proof, 'provisional_date': True}},
            {'official_evidence': {**proof, 'courses': []}},
            {'official_evidence': {**proof, 'courses': [{'name': '5K'}, {'name': '5km'}]}},
            {'distances': [course(price=55000)]},
        ]
        for update in updates:
            with self.subTest(update=update):
                qs = Race.objects.filter(pk=self.race.pk)
                qs.update(**update)
                before = qs.values().get()
                call_command('repair_fee_reviews', '--apply', stdout=StringIO())
                self.assertEqual(qs.values().get(), before)
                self.assertEqual(self.pending.get(), change)
                qs.update(**{field: getattr(self.race, field) for field in update})

    def test_repair_requires_the_same_validated_public_price_and_no_other_difference(self) -> None:
        review = self.legacy()
        new = json.loads(review.new_value or '')[0]
        opt, = new['fee_options']
        differences: list[dict[str, Any]] = [
            {'fee': 55000, 'fee_options': [dict(opt, price=55000)]}, {'fee': 42000},
            {'fee_options': [dict(opt, giveaways=['다른 티셔츠'])]},
            {'fee_options': [dict(opt, general=False)]}, {'fee_options': [dict(opt, name='마니아')]},
            {'fee_options': [opt, opt]}, {'fee_options': []}, {'start_time': '09:00'}, {'name': '5K'},
        ]
        for delta in differences:
            with self.subTest(delta=delta):
                self.pending.update(new_value=json.dumps([{**new, **delta}]))
                call_command('repair_fee_reviews', '--apply', stdout=StringIO())
                self.assertEqual(self.pending.get(), review)

    def test_only_a_price_changed_between_an_unlabelled_fee_and_a_single_general_choice(self) -> None:
        self.race.schedule_under_review = True
        self.race.distances = [
            course(), {'name': '10km', 'fee': 50000}, {'name': '21.0975km', 'fee': 50000},
        ]
        self.race.save()
        self.submit([{'name': '5km', 'fee': 55000}, course('기본', 45000, name='10km'),
                     course('신발 패키지', 45000, name='Half')])
        info = self.detail()
        for rows in (info['distances'], info['officialConfirmation']['courses']):
            self.assertEqual([r.get('fee') for r in rows], [50000, 50000, None])
            self.assertNotIn('feeOptions', rows[1])
        proposal = json.loads(self.pending.get().new_value or '')
        self.assertEqual(proposal[0]['fee_options'], course(price=55000)['fee_options'])

    def test_an_old_label_only_review_cannot_swallow_a_new_real_price_change(self) -> None:
        label_change = self.legacy()
        self.submit([course(price=55000)])
        label_change.refresh_from_db()
        self.assertEqual(label_change.status, 'superseded')
        change = self.pending.get()
        self.assertNotEqual(label_change.pk, change.pk)
        self.assertEqual(json.loads(change.new_value or '')[0]['fee'], 55000)
        self.assertEqual(self.detail()['officialConfirmation']['courses'][0]['fee'], 50000)

    def test_restricted_only_proposal_cannot_inherit_the_old_general_fee_on_approval(self) -> None:
        self.race.distances = [course(), course(name='10km')]
        self.race.save()
        resident = {'name': '군민', 'price': 15000, 'general': False}
        self.submit([{'name': '5km', 'feeOptions': [resident]}, course(name='10km')])
        pending = self.pending.get()
        self.assertEqual(self.detail()['entryFee'], [{'distance': '10km', 'fee': '50000'}])
        self.assertNotIn('fee', json.loads(pending.new_value or '')[0])
        self.assertTrue(pending.approve('reviewer'))
        data = self.detail()
        self.assertEqual(data['entryFee'], [{'distance': '10km', 'fee': '50000'}])
        self.assertEqual(data['distances'][0]['feeOptions'], [resident])
        self.assertNotIn('fee', data['distances'][0])

    def test_new_conflicts_are_not_lost_behind_a_different_open_notice(self) -> None:
        self.race.distances = [course(), course(name='10km'), course(name='21.0975km')]
        self.race.schedule_under_review = True
        self.race.save()
        rows = [course(), course(name='10km'), course(name='Half')]
        self.submit(rows, reviewNotices=['단체 참가 공지'])
        notice = self.race.pending_changes.get(status='pending', field_name='organizer_notices')
        for name in ('5km', '10km'):
            self.submit(rows, reviewNotices=[f'{name} 공식 요금 충돌'], feeConflicts=[name])
        self.submit(rows)
        self.assertEqual(self.race.pending_changes.get(status='pending').new_value, notice.new_value)
        public = self.detail()
        self.assertEqual(public['entryFee'], [{'distance': '21.0975km', 'fee': '50000'}])
        for courses in (public['distances'], public['officialConfirmation']['courses']):
            self.assertEqual([row.get('fee') for row in courses], [None, None, 50000])
        self.assertEqual(self.race.source_conflicts.filter(field_name='organizer_notices').count(), 2)
