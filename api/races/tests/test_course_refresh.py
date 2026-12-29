import hashlib
import json
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image

from races.models import Race


def png(color: str) -> bytes:
    data = BytesIO()
    Image.new('RGB', (140, 200), color).save(data, 'PNG')
    return data.getvalue()


@override_settings(ADMIN_SECRET='test')
class CourseRefreshTests(TestCase):
    def setUp(self) -> None:
        self.client.defaults['HTTP_AUTHORIZATION'] = 'Bearer test'
        storage = TemporaryDirectory()
        self.addCleanup(storage.cleanup)
        self.root = Path(storage.name)
        self.enterContext(self.settings(MEDIA_ROOT=self.root))
        self.old = 'races/course/old.png'
        (self.root / self.old).parent.mkdir(parents=True)
        (self.root / self.old).write_bytes(png('red'))
        self.race = Race.objects.create(
            slug='jtr', title='장수트레일레이스 Spring 노스페이스', sport='trail_running',
            race_date=timezone.localdate() + timedelta(days=90), location='장수종합경기장',
            source='crawl', official_url='https://rocknrun.kr/JTR', course_image_uploads=[self.old],
        )
        self.target = self.get_target()

    def get_target(self) -> dict[str, Any]:
        target, = self.client.get('/api/v1/admin/races/enrich-targets/?version=2').json()['targets']
        assert isinstance(target, dict)
        return target

    def submit(self, *photos: bytes, **params: Any) -> Any:
        return self.client.post('/api/v1/admin/races/jtr/course-refresh/', {
            'token': self.target['courseRefresh'], 'identity': self.target['identity'],
            'detailUrl': 'https://rocknrun.kr/JTR',
            'images': [SimpleUploadedFile('map.webp', photo, 'image/webp') if photo.startswith(b'RIFF')
                       else SimpleUploadedFile('map.png', photo, 'image/png') for photo in photos],
            **params,
        })

    def test_updated_map_is_one_reviewable_replacement_and_keeps_original(self) -> None:
        response = self.submit(png('blue'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['review'])
        change = self.race.pending_changes.get(status='pending')
        self.assertEqual(change.field_name, 'course_image_uploads')
        self.assertEqual(json.loads(change.old_value or 'null'), [self.old])
        new, = json.loads(change.new_value or 'null')
        self.assertEqual((self.root / new).read_bytes(), png('blue'))
        self.race.refresh_from_db()
        self.assertEqual(self.race.course_image_uploads, [self.old])
        self.assertNotIn('courseAudit', self.get_target())
        self.assertTrue(change.approve('editor'))
        self.race.refresh_from_db()
        self.assertEqual(self.race.course_image_uploads, [new])
        self.assertEqual((self.root / self.old).read_bytes(), png('red'))

    def test_one_approval_replaces_all_links_and_uploads_with_the_full_official_set(self) -> None:
        links = ['https://rocknrun.kr/old-short.png']
        Race.objects.filter(pk=self.race.pk).update(course_images=links)
        self.target = self.get_target()
        photos = [png('green'), png('blue')]
        self.assertTrue(self.submit(*photos).json()['review'])
        proposal = self.race.pending_changes.get()
        self.race.refresh_from_db()
        self.assertEqual((self.race.course_images, self.race.course_image_uploads), (links, [self.old]))
        self.assertEqual((proposal.organizer_data or {})['previous_links'], links)
        self.assertTrue(proposal.approve('editor'))
        self.race.refresh_from_db()
        self.assertFalse(self.race.course_images)
        self.assertEqual([(self.root / p).read_bytes() for p in self.race.course_image_uploads or []], photos)
        self.assertEqual((self.root / self.old).read_bytes(), png('red'))

    def test_approved_webp_original_is_not_recompressed_into_a_false_change(self) -> None:
        data = BytesIO()
        Image.new('RGB', (140, 200), 'blue').save(data, 'WEBP', lossless=True)
        photo = data.getvalue()
        self.assertTrue(self.submit(photo).json()['review'])
        self.assertTrue(self.race.pending_changes.get().approve('editor'))
        self.race.refresh_from_db()
        path, = self.race.course_image_uploads or []
        self.assertEqual((self.root / path).read_bytes(), photo)
        self.assertTrue((self.root / 'races/course/thumbs' / Path(path).name).exists())
        self.target = self.get_target()
        self.assertFalse(self.submit(photo).json()['review'])
        self.assertEqual(self.race.pending_changes.count(), 1)

    def test_same_content_in_another_order_or_repeated_never_stages_files_or_removal(self) -> None:
        other = 'races/course/short.png'
        (self.root / other).write_bytes(png('blue'))
        Race.objects.filter(pk=self.race.pk).update(course_image_uploads=[self.old, other])
        self.target = self.get_target()
        before = set(self.root.rglob('*'))
        response = self.submit(png('blue'), png('red'), png('blue'))
        self.assertFalse(response.json()['review'])
        self.assertFalse(self.race.pending_changes.exists())
        self.assertEqual(set(self.root.rglob('*')), before)
        self.assertNotIn('courseAudit', self.get_target())
        self.race.refresh_from_db()
        self.assertEqual(self.race.course_image_uploads, [self.old, other])

    def test_same_linked_and_uploaded_content_is_not_a_change(self) -> None:
        links = ['https://rocknrun.kr/short.png']
        Race.objects.filter(pk=self.race.pk).update(course_images=links)
        self.target = self.get_target()
        self.assertEqual(self.target['courseLinks'], links)
        before = set(self.root.rglob('*'))
        response = self.submit(png('blue'), png('red'), linkDigests=[hashlib.sha256(png('blue')).hexdigest()])
        self.assertFalse(response.json()['review'])
        self.assertFalse(self.race.pending_changes.exists())
        self.assertEqual(set(self.root.rglob('*')), before)
        self.race.refresh_from_db()
        self.assertEqual(self.race.course_images, links)

    def test_repeat_or_rejected_set_does_not_create_another_review_or_file(self) -> None:
        self.assertTrue(self.submit(png('blue'), png('red')).json()['review'])
        first = self.race.pending_changes.get()
        self.assertEqual(json.loads(first.new_value or 'null')[1], self.old)
        staged = set(self.root.rglob('*'))
        self.assertTrue(self.submit(png('red'), png('blue')).json()['review'])
        self.assertEqual(self.race.pending_changes.count(), 1)
        self.assertTrue(first.reject('editor'))
        self.assertFalse(self.submit(png('blue'), png('red')).json()['review'])
        self.assertEqual(self.race.pending_changes.count(), 1)
        self.assertEqual(set(self.root.rglob('*')), staged)
        self.assertTrue(self.submit(png('green')).json()['review'])
        self.assertEqual(self.race.pending_changes.filter(status='pending').count(), 1)

    def test_new_official_set_retires_obsolete_exclusions_and_older_replacements(self) -> None:
        audit = self.target['courseAudit']
        self.client.post('/api/v1/admin/races/jtr/course-audit/', {
            'token': audit['token'], 'exclude': [0],
        }, content_type='application/json')
        removal = self.race.pending_changes.get(status='pending')
        unrelated = self.race.pending_changes.create(field_name='location', source='crawler', new_value='광장')
        self.assertTrue(self.submit(png('blue')).json()['review'])
        self.assertFalse(removal.approve('editor'))
        removal.refresh_from_db()
        self.assertEqual(removal.status, 'superseded')
        older = self.race.pending_changes.get(field_name='course_image_uploads', status='pending')
        self.assertTrue(self.submit(png('green')).json()['review'])
        self.assertFalse(older.approve('editor'))
        latest = self.race.pending_changes.get(field_name='course_image_uploads', status='pending')
        self.assertNotEqual(latest.pk, older.pk)
        self.assertFalse(self.submit(png('red')).json()['review'])
        self.assertFalse(latest.approve('editor'))
        self.assertEqual(self.race.pending_changes.get(status='pending').pk, unrelated.pk)
        self.race.refresh_from_db()
        self.assertEqual(self.race.course_image_uploads, [self.old])

    def test_invalid_incomplete_or_stale_uploads_do_not_stage_files(self) -> None:
        initial = set(self.root.rglob('*'))
        for params in ({'token': 'stale'}, {'identity': 'stale'}, {'detailUrl': 'https://other.example/run'}):
            self.assertEqual(self.submit(png('green'), **params).status_code, 409)
        for photos in ([], [png('blue'), b'broken'], [png('blue')] * 21):
            self.assertEqual(self.submit(*photos).status_code, 400)
        for attrs in ({'locked_fields': ['course_images']}, {'locked_fields': ['course_image_uploads']},
                      {'auto_update_enabled': False}, {'course_images': ['https://rocknrun.kr/added.png']},
                      {'course_image_uploads': ['races/course/edited.png']}):
            Race.objects.filter(pk=self.race.pk).update(**attrs)
            self.assertEqual(self.submit(png('green')).status_code, 409)
            Race.objects.filter(pk=self.race.pk).update(**{k: getattr(self.race, k) for k in attrs})
        self.assertEqual(set(self.root.rglob('*')), initial)
        self.assertFalse(self.race.pending_changes.exists())
        self.assertIn('courseAudit', self.get_target())

    def test_venue_correction_renews_only_the_unchanged_gallery(self) -> None:
        def correct(location: str) -> dict[str, Any]:
            reply = self.client.post('/api/v1/admin/races/jtr/enrichment/', {
                'identity': self.target['identity'], 'detailUrl': self.race.official_url,
                'courseRefresh': self.target['courseRefresh'], 'location': location,
            }, content_type='application/json')
            self.assertEqual(reply.status_code, 200)
            result = reply.json()
            assert isinstance(result, dict)
            return result

        result = correct('장수종합경기장 동문')
        self.assertIn('location', result['changed'])
        self.assertEqual(result['courseRefresh'], self.get_target()['courseRefresh'])
        self.assertNotEqual(result['courseRefresh'], self.target['courseRefresh'])
        self.target = self.get_target()
        Race.objects.filter(pk=self.race.pk).update(course_image_uploads=['races/course/edited.png'])
        self.assertNotIn('courseRefresh', correct('장수종합경기장 서문'))

    def test_approval_rechecks_external_links_locks_and_pending_cancellation(self) -> None:
        for attrs in ({'course_images': ['https://rocknrun.kr/added.png']},
                      {'locked_fields': ['course_images']}, {'locked_fields': ['course_image_uploads']}, {}):
            self.assertTrue(self.submit(png('green')).json()['review'])
            change = self.race.pending_changes.get(status='pending')
            if attrs:
                Race.objects.filter(pk=self.race.pk).update(**attrs)
            else:
                self.race.pending_changes.create(source='organizer', field_name='status', new_value='cancelled')
                self.assertEqual(self.submit(png('yellow')).status_code, 409)
            self.assertFalse(change.approve('editor'))
            self.race.refresh_from_db()
            self.assertEqual(self.race.course_image_uploads, [self.old])
            self.assertEqual(self.race.course_images or [], attrs.get('course_images', []))
            Race.objects.filter(pk=self.race.pk).update(course_images=None, locked_fields=[])

    def test_blocked_edition_cannot_fall_back_to_an_exclusion_only_audit(self) -> None:
        for blocker in ('event', 'cancellation'):
            if blocker == 'event':
                Race.objects.filter(pk=self.race.pk).update(organizer_review={'race_date': 1})
            else:
                Race.objects.filter(pk=self.race.pk).update(organizer_review=None)
                self.race.pending_changes.create(source='organizer', field_name='status', new_value='cancelled')
            target = self.get_target()
            self.assertNotIn('courseRefresh', target)
            self.assertNotIn('courseAudit', target)
            response = self.client.post('/api/v1/admin/races/jtr/course-audit/', {
                'token': self.target['courseAudit']['token'], 'exclude': [0],
            }, content_type='application/json')
            self.assertEqual(response.status_code, 409)
            self.assertFalse(self.race.pending_changes.filter(field_name='course_image_uploads').exists())
