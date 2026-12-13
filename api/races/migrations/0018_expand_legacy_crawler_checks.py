"""Align the legacy PostgreSQL checks with race import and review values.

The original deployment adopted existing tables with --fake-initial. The
legacy CHECKs are therefore absent from Django's initial migration state.
"""

import re

from django.db import migrations


# Freeze the expected values here, independently of future model changes.
_CHECKS = (
    ('races', 'source', ('crawl', 'manual'), ('official_organizer', 'triathlon')),
    ('race_pending_changes', 'status', ('pending', 'approved', 'rejected'), ('superseded',)),
)


def _allowed_values(column, expression):
    # pg_get_expr pretty-prints IN (...) as = ANY (ARRAY[...]) with text
    # or varchar casts. Reject extra predicates and unexpected check shapes.
    normalized = re.sub(r'::(?:text|character varying)(?:\[\])?', '', expression)
    match = re.fullmatch(rf"{column} = ANY \(ARRAY\[('[a-z_]+'(?:, '[a-z_]+')*)\]\)", normalized)
    if not match:
        raise RuntimeError(f'Unexpected PostgreSQL check expression for {column}')
    return set(re.findall(r"'([a-z_]+)'", match[1]))


def expand_checks(apps, schema_editor):
    connection = schema_editor.connection
    if connection.vendor != 'postgresql':
        return

    # Keep inspection and replacement in the same transaction. An invalid
    # existing row or unexpected constraint rolls back both table changes.
    with connection.cursor() as cursor:
        for table, column, original, added in _CHECKS:
            name = f'{table}_{column}_check'
            values = original + added
            cursor.execute(f'LOCK TABLE "{table}" IN ACCESS EXCLUSIVE MODE')
            cursor.execute(
                'SELECT pg_get_expr(conbin, conrelid, true), convalidated, connoinherit '
                'FROM pg_constraint WHERE conrelid = %s::regclass AND conname = %s AND contype = %s',
                [table, name, 'c'],
            )
            check = cursor.fetchone()
            if check:
                expression, validated, no_inherit = check
                allowed = _allowed_values(column, expression)
                if no_inherit or allowed not in (set(original), set(values)):
                    raise RuntimeError(f'Unexpected PostgreSQL constraint {name}')
                if allowed == set(values):
                    if not validated:
                        cursor.execute(f'ALTER TABLE "{table}" VALIDATE CONSTRAINT "{name}"')
                    continue

            # Fresh PostgreSQL installations lack these legacy constraints.
            # ADD CHECK validates existing rows as well as future writes.
            drop = f'DROP CONSTRAINT "{name}", ' if check else ''
            cursor.execute(
                f'ALTER TABLE "{table}" {drop}ADD CONSTRAINT "{name}" '
                f'CHECK ("{column}" IN {values})'
            )


class Migration(migrations.Migration):
    dependencies = [('races', '0017_alter_raceparticipation_status')]

    # A code rollback must not invalidate new sources or erase review history.
    # The widened checks accept every value supported by the previous version.
    operations = [migrations.RunPython(expand_checks, migrations.RunPython.noop)]
