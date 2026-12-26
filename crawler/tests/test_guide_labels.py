"""An unlabelled price is distinct from a named package or a restricted fee."""
from crawler.guides import Entry, Guide, prices


def test_blank_general_label_is_filled_only_for_display_and_real_labels_survive():
    entries = [
        Entry(distance="5km", option=label, price=price, general=True, gifts=[], cutoff=None)
        for label, price in [("  ", 50000), ("", 50000), (" 마라톤화 ", 99000), ("군민", 15000)]
    ]
    guide = Guide(title=None, date=None, venue=None, gathering=None, start=None, entries=entries)
    row, = prices(guide)
    assert row["fee"] == 50000
    assert row["feeOptions"] == [
        {"name": "일반", "price": 50000, "general": True},
        {"name": "마라톤화", "price": 99000, "general": True},
        {"name": "군민", "price": 15000, "general": False},
    ]
    assert [entry.option for entry in guide.entries] == ["  ", "", " 마라톤화 ", "군민"]
