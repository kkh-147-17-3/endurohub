from hashlib import sha256
from pathlib import Path


def compatible(operation):
    kind = type(operation).__name__
    if kind in ('CreateModel', 'AlterModelOptions', 'AlterModelManagers'):
        return True
    if kind == 'RunPython':
        # Both slots already understand cancelled. This reviewed expansion
        # preserves every existing status and does not rewrite any race.
        code = getattr(operation, 'code', None)
        if (getattr(code, '__module__', None) != 'races.migrations.0030_allow_cancelled_race_status'
                or code.__name__ != 'allow_cancelled'):
            return False
        # Pin the entire file (including helpers), normalizing checkout line endings.
        source = Path(code.__code__.co_filename).read_text(encoding='utf-8')
        return sha256(source.encode()).hexdigest() == '947356d1860dc7c612c62538485ac33add65df7344e8bb6e76aff585cabf515b'
    if kind != 'AddField':
        return False
    field = operation.field
    return (field.null and not field.unique and not field.db_index and not field.is_relation
            and not field.has_default() and not field.has_db_default()
            and not getattr(field, 'generated', False))


if __name__ == '__main__':
    import django
    django.setup()
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    executor = MigrationExecutor(connection)
    plan = executor.migration_plan(executor.loader.graph.leaf_nodes())
    for migration, backwards in plan:
        if backwards or not all(compatible(op) for op in migration.operations):
            raise SystemExit(f'Expand/contract review required before {migration}')
    print('PENDING_MIGRATIONS', len(plan))
