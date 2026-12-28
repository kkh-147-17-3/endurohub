"""Allow approved cancellations on PostgreSQL tables adopted with --fake-initial."""

from django.db import migrations


def allow_cancelled(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return

    with schema_editor.connection.cursor() as cursor:
        # Keep inspection and replacement atomic. Fresh Django databases
        # never had this legacy check and need no new restriction.
        cursor.execute('LOCK TABLE races IN ACCESS EXCLUSIVE MODE')
        cursor.execute(
            "SELECT pg_get_expr(c.conbin, c.conrelid), c.conkey = ARRAY[a.attnum], "
            "       c.connoinherit, c.convalidated "
            "FROM pg_constraint c JOIN pg_attribute a ON a.attrelid = c.conrelid "
            "WHERE c.conrelid = 'races'::regclass AND c.conname = 'races_status_check' "
            "AND c.contype = 'c' AND a.attname = 'status'"
        )
        check = cursor.fetchone()
        if not check:
            return
        predicate, status_only, no_inherit, validated = check
        if not status_only or no_inherit:
            raise RuntimeError('Unexpected PostgreSQL constraint races_status_check')

        # Use the existing server-rendered expression. Do not guess the
        # historical allowlist or change how it treats NULL or empty strings.
        cursor.execute(f"SELECT ({predicate}) FROM (VALUES ('cancelled'::varchar)) AS races(status)")
        if cursor.fetchone()[0] is not False:
            return
        cursor.execute(
            'ALTER TABLE races DROP CONSTRAINT races_status_check, '
            'ADD CONSTRAINT races_status_check '
            f"CHECK (({predicate}) OR status IS NOT DISTINCT FROM 'cancelled')"
            + ('' if validated else ' NOT VALID')
        )


class Migration(migrations.Migration):
    dependencies = [('races', '0029_indexnow_snapshot')]

    # An application rollback must not invalidate cancellations already saved.
    operations = [migrations.RunPython(allow_cancelled, migrations.RunPython.noop)]
