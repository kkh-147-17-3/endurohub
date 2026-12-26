"""Run from api/ with python -m pytest -c pytest.ini ../scripts/test_enrichment_report.py."""
from datetime import timedelta
import json
from pathlib import Path
import runpy

import pytest
from django.utils import timezone

from races.models import Race, RacePendingChange


@pytest.mark.django_db
def test_fee_audit_confirms_retained_history_without_printing_review_values(monkeypatch, capsys):
    now = timezone.now()
    race = Race.objects.create(slug='fee-check', title='PRIVATE', sport='running', race_date=now.date())
    row = race.pending_changes.create(field_name='distances', source='organizer', status='superseded',
                                      reviewed_by='system', reviewed_at=now,
                                      old_value='PRIVATE_OLD', new_value='PRIVATE_NEW')
    race.pending_changes.create(field_name='title', source='roadrun', status='pending', new_value='PRIVATE')
    monkeypatch.setenv('COHORT', str(race.pk))
    monkeypatch.setenv('SINCE', (now - timedelta(minutes=1)).isoformat())
    monkeypatch.setenv('FEE_REVIEWS', str(row.pk))
    runpy.run_path(str(Path(__file__).with_name('report-enrichment.py')), run_name='__main__')
    line = capsys.readouterr().out
    assert 'PRIVATE' not in line
    result = json.loads(line.removeprefix('REPORT cohort '))
    assert result['fee_history'] == [[row.pk, 'superseded', True, True]]
    assert result['pending'] == ['roadrun.title']


@pytest.mark.django_db
def test_only_completed_official_visits_after_maintenance_prevent_a_second_pass(monkeypatch, capsys):
    now = timezone.now().replace(microsecond=0)
    for pk, stamp, fields in [
        (122, now, {'distances': 'PENDING_REVIEW'}),
        (123, now - timedelta(seconds=1), {'distances': 'SAVED'}),
        (124, now, {'error': 'TimeoutError'}),
        (125, now, {'schedule': 'IDENTITY_INSUFFICIENT'}),
        (126, now, {}),
    ]:
        Race.objects.create(pk=pk, slug=f'race-{pk}', title='PRIVATE', race_date=now.date(),
                            sport='running', collection_report={'checked': stamp.isoformat(), 'fields': fields})
    monkeypatch.setenv('COHORT', '122 123 124 125 126')
    monkeypatch.setenv('COMPLETED_IDS', '1')
    monkeypatch.setenv('SINCE', now.isoformat())
    runpy.run_path(str(Path(__file__).with_name('report-enrichment.py')), run_name='__main__')
    assert capsys.readouterr().out.strip() == '122 125'


@pytest.mark.django_db
def test_report_distinguishes_current_review_evidence_from_old_pending_values(monkeypatch, capsys):
    now = timezone.now()
    old = now - timedelta(days=2)
    report = {
        'checked': now.isoformat(),
        'fields': {'giveaways': 'KIT_SCOPE', 'course_images': 'IMAGE_MODEL_FAILED',
                   'giveaway_images': 'NOT_ANNOUNCED', 'schedule': 'SEASON_MISMATCH',
                   'PRIVATE_FIELD': 'SAVED'},
        'trace': [{'reason': 'VENUE_CONFLICT', 'evidence': 'PRIVATE', 'status': 403},
                  {'reason': 'VENUE_CONFLICT', 'status': 200}, {'reason': 'VENUE_CONFLICT', 'status': 'PRIVATE'}],
        'checks': [{'code': 'OPTION_CONFLICT', 'summary': 'PRIVATE'},
                   {'code': 'STALE_REGISTRATION'}, {'code': 'PRIVATE_CODE'}],
    }
    for pk, checked in [(123, now), (124, old)]:
        race = Race.objects.create(
            pk=pk, slug=f'race-{pk}', title='PRIVATE', sport='running',
            location='PRIVATE', region='서울', race_date=now.date() + timedelta(days=7),
            collection_report={**report, 'checked': checked.isoformat()},
        )
        proposal = race.pending_changes.create(
            field_name='title', status='pending', source='roadrun', new_value='PRIVATE')
        RacePendingChange.objects.filter(pk=proposal.pk).update(created_at=old)
        race.pending_changes.create(
            field_name='distances', status='pending', source='organizer', new_value='PRIVATE')
    monkeypatch.setenv('COHORT', '123 124 125')
    monkeypatch.setenv('SINCE', (now - timedelta(minutes=1)).isoformat())
    runpy.run_path(str(Path(__file__).with_name('report-enrichment.py')), run_name='__main__')
    output = capsys.readouterr().out
    assert 'PRIVATE' not in output
    current, stale, missing = [json.loads(line.removeprefix('REPORT cohort ')) for line in output.splitlines()
                               if line.startswith('REPORT cohort ')]
    assert current['fields'] == {k: v for k, v in report['fields'].items() if k != 'PRIVATE_FIELD'}
    assert current['reasons'] == ['VENUE_CONFLICT']
    assert current['http'] == [403, 200] and stale['http'] == []
    assert current['checks'] == ['OPTION_CONFLICT', 'STALE_REGISTRATION', 'OTHER']
    assert current['pending'] == ['organizer.distances', 'roadrun.title']
    assert current['new_pending'] == ['organizer.distances']
    assert not stale['fresh'] and not stale['fields'] and not stale['checks']
    assert missing == {'id': 125, 'missing': True}
    assert Race.objects.get(pk=123).collection_report == report
    assert RacePendingChange.objects.filter(status='pending').count() == 4


@pytest.mark.django_db
def test_existing_verification_holds_are_reported_without_leaking_free_text(monkeypatch, capsys):
    now = timezone.now()
    race = Race.objects.create(
        slug='held', title='PRIVATE', sport='running', region='대전', location='PRIVATE',
        race_date=now.date() + timedelta(days=5),
    )
    for field, source in [('location', 'official_verification'), ('registration_end', 'reg_status'),
                          ('description', 'PRIVATE')]:
        race.pending_changes.create(field_name=field, source=source, status='pending', new_value='PRIVATE')
    race.pending_changes.update(created_at=now - timedelta(days=1))
    monkeypatch.setenv('COHORT', str(race.pk))
    monkeypatch.setenv('SINCE', now.isoformat())
    runpy.run_path(str(Path(__file__).with_name('report-enrichment.py')), run_name='__main__')
    output = capsys.readouterr().out
    assert 'PRIVATE' not in output
    result = json.loads(output.removeprefix('REPORT cohort '))
    assert result['pending'] == ['official_verification.location', 'reg_status.registration_end']
    assert result['new_pending'] == []


@pytest.mark.django_db
def test_driver_returning_naive_legacy_timestamps_preserves_the_database_cutoff(monkeypatch, capsys):
    now = timezone.now().replace(microsecond=0)
    race = Race.objects.create(slug='legacy', title='legacy', sport='running', race_date=now.date())
    for field, delta in [('location', -1), ('distances', 0)]:
        p = race.pending_changes.create(field_name=field, status='pending', source='organizer')
        race.pending_changes.filter(pk=p.pk).update(created_at=now + timedelta(seconds=delta))
    from_db = RacePendingChange.from_db

    def legacy_timestamp(cls, db, field_names, values):
        obj = from_db(db, field_names, values)
        if 'created_at' in field_names:
            obj.created_at = obj.created_at.replace(tzinfo=None)
        return obj

    monkeypatch.setattr(RacePendingChange, 'from_db', classmethod(legacy_timestamp))
    monkeypatch.setenv('COHORT', str(race.pk))
    monkeypatch.setenv('SINCE', now.isoformat())
    runpy.run_path(str(Path(__file__).with_name('report-enrichment.py')), run_name='__main__')
    result = json.loads(capsys.readouterr().out.removeprefix('REPORT cohort '))
    assert result['pending'] == ['organizer.distances', 'organizer.location']
    assert result['new_pending'] == ['organizer.distances']


@pytest.mark.django_db
def test_recovery_requires_a_recent_successful_report_for_every_selected_id(monkeypatch):
    now = timezone.now()
    race = Race.objects.create(slug='receipt', title='receipt', sport='running', race_date=now.date())
    monkeypatch.setenv('COHORT', str(race.pk))
    monkeypatch.setenv('SINCE', now.isoformat())
    monkeypatch.setenv('REQUIRE_FRESH', '1')
    target = str(Path(__file__).with_name('report-enrichment.py'))
    for checked, fields in [((now - timedelta(seconds=1)).isoformat(), {}), (now.isoformat(), {'error': 'Error'})]:
        race.collection_report = {'checked': checked, 'fields': fields}
        race.save(update_fields=['collection_report'])
        with pytest.raises(RuntimeError, match='Incomplete collection'):
            runpy.run_path(target, run_name='__main__')
    race.collection_report = {'checked': now.isoformat(), 'fields': {'schedule': 'PREVIOUS_EDITION'}}
    race.save(update_fields=['collection_report'])
    runpy.run_path(target, run_name='__main__')
    monkeypatch.setenv('COHORT', f'{race.pk} {race.pk + 1}')
    with pytest.raises(RuntimeError, match='Incomplete collection'):
        runpy.run_path(target, run_name='__main__')
