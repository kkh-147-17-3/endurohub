def compatible(operation):
    kind = type(operation).__name__
    if kind in ('CreateModel', 'AlterModelOptions', 'AlterModelManagers'):
        return True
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
