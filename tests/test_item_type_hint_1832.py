"""The item form says what each Type is (#1832).

Service and Labor, Product and Material read alike, and nothing on the form
said what choosing one changes. The Type label carries the form's usual hint:
what each of the four is, which can track inventory and which can be a
discount item, as the form itself decides them.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "app" / "static" / "js" / "items.js").read_text(encoding="utf-8")


def _type_hint() -> str:
    found = re.search(r"<label>Type \* \$\{hint\(\"(.+?)\", 'Type'\)\}</label>", JS)
    assert found, "the Type label has no hint"
    return found.group(1)


def test_the_type_label_has_a_hint_naming_all_four_types():
    text = _type_hint()
    for name in ("Service", "Labor", "Product", "Material"):
        assert f"<strong>{name}</strong>" in text
    # every type the form offers is one the hint explains
    offered = re.search(r"\$\{\[('service'[^\]]+)\]\.map\(t =>", JS).group(1)
    assert sorted(t.strip("' ") for t in offered.split(",")) == [
        "labor",
        "material",
        "product",
        "service",
    ]


def test_the_hint_says_what_the_form_does_with_the_type():
    text = _type_hint()
    # the two things the type switches on this form, as the form decides them
    assert "['product','material'].includes(typeSel.value)" in JS
    assert "A product or a material can track inventory" in text
    assert "['product','service'].includes(typeSel.value)" in JS
    assert "a product or a service can be a discount item" in text
