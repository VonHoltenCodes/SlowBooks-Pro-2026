# ============================================================================
# Custom fields on items (#2015).
#
# An item carries up to five plain-text values, custom1 to custom5, of up to
# 200 characters each: a warehouse bin, a shelf, a supplier's part number.
# The company names the fields it uses, up to 40 characters a name, in
# Settings; a field with no name is not in use and shows nowhere on screen.
# The keys never change with the name, so a program reads and writes
# custom1 whatever the company calls it, and reads the names beside the
# values (an item's custom_field_names).
#
# Printing is a choice that starts off: for each named field, and for the
# item's Code, one setting for purchase orders and one for bills. With none
# on, both documents print exactly what they printed before this existed.
# On, the value prints under the description of each line that has an item
# with a value there, the Code first and then the fields in order.
# ============================================================================

KEYS = ("custom1", "custom2", "custom3", "custom4", "custom5")
NAME_MAX = 40
VALUE_MAX = 200

# The documents a field can print on, as the setting keys name them.
DOCUMENTS = ("po", "bill")

CODE_LABEL = "Code"


def name_setting(key: str) -> str:
    """The setting that holds a field's name: item_custom1_name."""
    return f"item_{key}_name"


def print_setting(key: str, document: str) -> str:
    """The setting that prints a field (or "code") on a document:
    item_custom1_print_po, item_code_print_bill."""
    return f"item_{key}_print_{document}"


NAME_SETTINGS = {name_setting(key): key for key in KEYS}
PRINT_SETTINGS = tuple(
    print_setting(key, document) for key in ("code", *KEYS) for document in DOCUMENTS
)

# Every setting this feature keeps, with what it starts as: no field named,
# nothing printed.
SETTING_DEFAULTS = {
    **{name: "" for name in NAME_SETTINGS},
    **{name: "false" for name in PRINT_SETTINGS},
}


def field_number(key: str) -> int:
    return KEYS.index(key) + 1


def clean_name(setting: str, value) -> str:
    """A field's name as it is stored: trimmed, runs of spaces as one.
    ValueError, with the sentence to show, when it is too long."""
    text = " ".join(("" if value is None else str(value)).split())
    if len(text) > NAME_MAX:
        number = field_number(NAME_SETTINGS[setting])
        raise ValueError(
            f"The name of item custom field {number} is at most {NAME_MAX} "
            f"characters; this one is {len(text)}."
        )
    return text


def names(settings: dict) -> dict[str, str]:
    """{key: name} for the fields in use, in field order."""
    out = {}
    for key in KEYS:
        name = (settings.get(name_setting(key)) or "").strip()
        if name:
            out[key] = name
    return out


def names_from_db(db) -> dict[str, str]:
    """names() read from the five name settings alone, for a route that
    needs nothing else of the settings."""
    from app.models.settings import Settings

    rows = db.query(Settings.key, Settings.value).filter(
        Settings.key.in_(tuple(NAME_SETTINGS))
    )
    return names({key: value for key, value in rows})


def printed(settings: dict, document: str) -> list[tuple[str, str]]:
    """[(key, label)] for what prints on ``document`` ("po" or "bill"): the
    Code first when its box is ticked, then each named field whose box is.
    Empty when nothing is ticked, which is how every company starts."""
    out = []
    if settings.get(print_setting("code", document)) == "true":
        out.append(("code", CODE_LABEL))
    for key, name in names(settings).items():
        if settings.get(print_setting(key, document)) == "true":
            out.append((key, name))
    return out


def line_item_fields(settings: dict, document: str, lines) -> dict:
    """What prints under each line of a purchase order or bill, for the
    templates: {line id: [{"key", "label", "value"}, ...]}, holding only the
    lines that have an item with a value in a field that prints. An empty
    dict when nothing is ticked, and a template prints nothing extra."""
    fields = printed(settings, document)
    if not fields:
        return {}
    out = {}
    for line in lines or ():
        item = getattr(line, "item", None)
        if item is None:
            continue
        rows = []
        for key, label in fields:
            value = (getattr(item, key, None) or "").strip()
            if value:
                rows.append({"key": key, "label": label, "value": value})
        if rows:
            out[line.id] = rows
    return out


def csv_heading(key: str) -> str:
    """The column a field has in the items CSV: Custom 1 to Custom 5."""
    return f"Custom {field_number(key)}"


def value_problem(key: str, value: str) -> str | None:
    """The sentence that refuses a value too long for a field, or None."""
    if len(value) > VALUE_MAX:
        return (
            f"{csv_heading(key)} is at most {VALUE_MAX} characters; this one "
            f"is {len(value)}."
        )
    return None
