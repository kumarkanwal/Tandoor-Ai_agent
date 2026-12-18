def test_menu_metadata_and_specific_descriptions():
    from app.models import MenuItem
    from scripts.menu_descriptions import DESCRIPTIONS
    from scripts.seed_menu_attributes import defaults
    from scripts.sync_menu_catalog import DEFAULT_CATALOG, read_catalog

    catalog = read_catalog(DEFAULT_CATALOG)
    assert len({DESCRIPTIONS[i.name] for i in catalog}) == 118
    courses = {
        i.name: defaults(MenuItem(name=i.name, category=i.category))["course"]
        for i in catalog
    }
    assert courses["Chocolate Brownie"] == "dessert"
    assert courses["Grilled Chicken Steak"] == "main"
    assert courses["Mineral Water"] == "drink"
