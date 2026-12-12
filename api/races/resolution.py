"""Resolve public race URLs, including aliases retained after a merge."""

from .models import Race, RaceAlias


def resolve_race(identifier: str) -> Race:
    """Return the final canonical race or raise ``Race.DoesNotExist``.

    Live identifiers take precedence. A merge repoints all earlier aliases in
    the same transaction, so A -> B -> C never requires a redirect chain.
    """
    if identifier.isascii() and identifier.isdigit():
        numeric_id = int(identifier)
        race = Race.objects.filter(pk=numeric_id).first() if numeric_id <= 2**63 - 1 else None
    else:
        race = Race.objects.filter(slug=identifier).first()
    if race is not None:
        return race
    alias = RaceAlias.objects.select_related('race').filter(alias=identifier).first()
    if alias is None:
        raise Race.DoesNotExist
    return alias.race


def resolve_race_ids(ids: list[int], *, for_update: bool = False) -> dict[int, Race]:
    """Map original IDs to live races in input order, omitting missing IDs."""
    aliases = {
        int(alias): pk for alias, pk in RaceAlias.objects.filter(
            alias__in=[str(pk) for pk in ids],
        ).values_list('alias', 'race_id')
    }
    races = Race.objects.filter(pk__in=[*ids, *aliases.values()]).order_by('pk')
    if for_update:
        # Imports and admin merges lock races in the same order.
        races = races.only('pk').select_for_update()
    live = {race.pk: race for race in races}
    return {
        pk: race for pk in ids
        if (race := live.get(pk) or live.get(aliases.get(pk, pk))) is not None
    }
