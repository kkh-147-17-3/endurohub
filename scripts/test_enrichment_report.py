"""Run from api/ with python -m pytest -c pytest.ini ../scripts/test_enrichment_report.py."""
from datetime import timedelta
import json
from pathlib import Path
import runpy

import pytest
from django.utils import timezone

from races.models import Race, RacePendingChange


@pytest.mark.django_db
def test_report_distinguishes_current_review_evidence_from_old_pending_values(monkeypatch, capsys):
    now = timezone.now()
    old = now - timedelta(days=2)
    report = {
        'checked': now.isoformat(),
        'fields': {'giveaways': 'KIT_SCOPE', 'course_images': 'IMAGE_MODEL_FAILED',
                   'giveaway_images': 'NOT_ANNOUNCED', 'schedule': 'SEASON_MISMATCH',
                   'PRIVATE_FIELD': 'SAVED'},
        'trace': [{'reason': 'VENUE_CONFLICT', 'evidence': 'PRIVATE'}],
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
    assert current['checks'] == ['OPTION_CONFLICT', 'STALE_REGISTRATION', 'OTHER']
    assert current['pending'] == ['organizer.distances', 'roadrun.title']
    assert current['new_pending'] == ['organizer.distances']
    assert not stale['fresh'] and not stale['fields'] and not stale['checks']
    assert missing == {'id': 125, 'missing': True}
    assert Race.objects.get(pk=123).collection_report == report
    assert RacePendingChange.objects.filter(status='pending').count() == 4
