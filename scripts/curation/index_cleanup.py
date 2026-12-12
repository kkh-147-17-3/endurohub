"""One reviewed batch for the 2026-12-12 index audit. Run with the reviewed production workflow.

Preview locks and reads only. The production runner backs up the database,
then applies only the previewed fingerprint inside a single transaction.
"""
from datetime import date
import hashlib
import json
import os

if __name__ == '__main__':
    import django
    django.setup()

from django.core.serializers.json import DjangoJSONEncoder
from django.db import IntegrityError, transaction
from races.models import Race, RaceAlias
from races.services.merge_races import merge_races

# The source and target must represent the same race on the same date.
PAIRS = ((219, 206), (186, 226), (280, 287))
IDENTITIES = {
    219: ('제9회-산불조심-한국서울마라톤-2', '제9회 산불조심 한국서울마라톤', '02-22'),
    206: ('제9회-산불조심-한국서울마라톤', '제9회 산불조심 한국서울마라톤', '02-22'),
    186: ('제2회-한강-벚꽃-마라톤-2', '제2회 한강 벚꽃 마라톤', '03-29'),
    226: ('제2회-한강-벚꽃-마라톤', '제2회 한강 벚꽃 마라톤', '03-29'),
    280: ('2026-솔로런', '2026 솔로런', '05-09'),
    287: ('2026-솔로런-2', '2026 나는 솔로런', '05-09'),
    422: ('무주-베리-로드-트레일-덕유산', '0', '02-27'),
    196: ('제11회-김대중-평화-마라톤', '당일 서울시 행사가 있어 변경합니다', '06-14'),
    399: ('제11회-김대중-평화-마라톤-2', '제11회 김대중 평화 마라톤 대회', '09-06'),
}


def corrections(rows):
    # https://rocknrun.kr/program/?idx=248 (event dates and course)
    # https://runtalk.kr/race/228660/ (entry window)
    # https://solorun.kr/marathon/code/8045/sub01-01.php (07:30 start on 287)
    # https://marathongo.co.kr/raceDetail/domestic/11th-kim-dae-jung-peace-marathon-2026
    # Keep the superseded June listing separate from the September event.
    updates = {
        422: dict(title='2026 무주 베리 로드 트레일 (덕유산)', sport='trail_running',
                  race_date=date(2026, 6, 27), race_end_date=date(2026, 6, 28),
                  registration_start=date(2026, 6, 1), registration_end=date(2026, 6, 19),
                  official_url='https://rocknrun.kr/program/?idx=248',
                  description='덕유산국립공원 다목적광장에서 출발하는 19km 비경쟁 트레일 행사입니다. '
                              '당일 참가와 1박 2일 프로그램으로 운영됐습니다.',
                  ai_summary=None, weather_forecast=None),
        # The existing cancellation notice parser recognizes the June date.
        # Do not override raw status on older production schemas.
        196: dict(title='제11회 김대중 평화 마라톤 6월 일정 취소 안내',
                  description='6월 14일 상암 월드컵공원 일정은 진행되지 않았습니다. '
                              '변경된 대회는 9월 6일 뚝섬 한강공원 수변무대에서 열렸습니다.',
                  official_url=None,
                  organizer=rows[399].organizer, organizer_contact=rows[399].organizer_contact,
                  registration_start=None, registration_end=None,
                  ai_summary=None, weather_forecast=None),
    }
    # Keep original media and venue coordinates that the canonical rows lack.
    for src, dst, fields in [
        (186, 226, ('image_path', 'giveaways', 'giveaway_image_uploads')),
        (219, 206, ('latitude', 'longitude')),
    ]:
        updates[dst] = {f: getattr(rows[src], f) for f in fields
                        if not getattr(rows[dst], f) and getattr(rows[src], f)}
    return updates


@transaction.atomic
def run(*, apply=False, expected=None):
    rows = {race.id: race for race in Race.objects.select_for_update()
            .filter(pk__in=IDENTITIES).order_by('id')}
    for pk, (slug, title, day) in IDENTITIES.items():
        race = rows.get(pk)
        if (not race or race.slug != slug or race.title != title or race.sport != 'running'
                or race.race_date != date.fromisoformat('2026-' + day) or race.race_end_date):
            raise ValueError(f'Identity changed for {pk}. Review the batch again.')
    if (rows[422].registration_start, rows[422].registration_end) != (date(2026, 11, 1), date(2026, 11, 10)):
        raise ValueError('Registration dates changed.')
    updates = corrections(rows)
    relations = {}
    for src, dst in PAIRS:
        rel = merge_races(src, dst)['relations']
        if any(counts['source'] for key, counts in rel.items() if key != 'races.racependingchange'):
            raise ValueError(f'New links or member activity on {src}. Manual review required.')
        relations[src] = rel

    # Never log the row contents. Reads can increment view counts while waiting.
    state = [{f.name: getattr(r, f.attname) for f in Race._meta.concrete_fields
              if f.name != 'view_count'} for r in rows.values()]
    payload = json.dumps([state, relations, updates, PAIRS], sort_keys=True, cls=DjangoJSONEncoder)
    fingerprint = hashlib.sha256(payload.encode()).hexdigest()
    result = {'applied': apply, 'fingerprint': fingerprint, 'pairs': PAIRS,
              'lock_on_targets': ['title', 'start_time', 'registration_start', 'registration_end', 'official_url'],
              'changes': {pk: sorted(fields) for pk, fields in updates.items()},
              'pending': {pk: counts['races.racependingchange']['source']
                          for pk, counts in relations.items()}}
    if not apply:
        return result
    if expected != fingerprint:
        raise ValueError('Preview does not match the locked rows. No changes were made.')

    # The project service writes the merge audit snapshot and moves dependencies,
    # both old identifiers, pending changes and aggregate views before retiring a row.
    for src, dst in PAIRS:
        merge_races(src, dst, apply=True)
        if RaceAlias.objects.filter(race_id=dst, alias__in=[str(src), rows[src].slug]).count() != 2:
            raise ValueError('Alias verification failed.')
        updates.setdefault(dst, {})
        # Protect curated canonical fields against the source crawler.
        rows[dst].lock_fields_for_edit(['title', 'start_time', 'registration_start',
                                       'registration_end', 'official_url'])
    for pk, fields in updates.items():
        race = rows[pk]
        for field, value in fields.items():
            setattr(race, field, value)
        race.lock_fields_for_edit(list(fields))
        race.save(update_fields=[*fields, 'updated_at', 'locked_fields'])
    return result


if __name__ == '__main__':
    preview_hash = os.environ['EXPECTED_PREVIEW']
    try:
        receipt = run(apply=bool(preview_hash), expected=preview_hash)
    except IntegrityError as exc:
        constraint = getattr(getattr(exc.__cause__, 'diag', None), 'constraint_name', None)
        raise SystemExit(f'Rolled back. Database constraint: {constraint}') from None
    print('INDEX_CLEANUP', json.dumps(receipt))
