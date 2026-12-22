"""Every class picker, class column and class filter goes through the
shared helpers (#1648, discussion #1647).

A class <select>, a Class column's heading or cell, a class filter and a
record view's "Class:" line are drawn by ClassPick in utils.js (and the
helpers built on it there: classFormGroupHtml, Nonprofit's line cells,
PaymentClass), so what a class picker offers and when a class shows are
said in one place. This scans app/static/js for one drawn by hand: a
<select> named for a class, a label naming Class, a Class heading, a listViewHtml
column or a view line naming Class, a report's item picker given the
classes, or <option>s built from a class list. The helpers' own block in
utils.js is the one place they may be written. What the helpers draw, page
by page, is tests/js/class_pickers_shared_1648.test.cjs.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "app" / "static" / "js"

START = "// Class pickers, class columns and class filters (#1648"
END = "// ---- end of the class pickers ----"

# An attribute value naming a class or a fund: "deposit-class",
# "rv-class-${t.id}", "class_id", "source_class_id", "${cls}-fund". A
# union classification (union_payroll.js: "emp-union-class") is a wage
# class of union payroll, not a class of the books.
CLASS_ATTR = re.compile(
    r"""\b(?:id|name|class)\s*=\s*["'`](?:[^"'`]*?[-_$}{])?(?:class|fund)(?:[-_"'`$]|$)"""
)
SELECT = re.compile(r"<select\b[^>]*>")
LABEL_FOR = re.compile(r"""<label\b[^>]*>\s*\$\{T\(['"]Class['"]\)\}""")
HEADING = re.compile(
    r"<th\b[^>]*>\s*(?:\$\{T\(['\"]Class(?:es)?['\"]\)\}|Class(?:es)?)\s*</th>"
)
COLUMN = re.compile(
    r"""(?:label:\s*T\(['"]Class['"]\)|columns:\s*\[[^\]]*\bT\(['"]Class['"]\))"""
)
VIEW_LINE = re.compile(r"<strong>\$\{T\(['\"]Class['\"]\)\}:</strong>")
ITEM_PICKER = re.compile(r"""_itemPicker\([^)]*\bT\(['"]Class['"]\)""")
# <option>s mapped from a class list: the list's name, then .map( to an
# option, within one statement
OPTIONS = re.compile(
    r"""(?:\b(?:classes|_classes|_funds|funds|_classList|lists\.classes)\b|\b_classes_\(\))"""
    r"""\s*(?:\.filter\((?:[^()]|\([^()]*\))*\)\s*)?\.map\(\s*\(?\w+\)?\s*=>\s*`<option\b"""
)
# A work classification (union_payroll.js, certified_payroll.js: "Union
# classification", "Work classification for …") is a wage class of union
# payroll, not a class of the books.
NOT_BOOKS = re.compile(r"union|classification", re.IGNORECASE)


def _sources():
    for path in sorted(JS.glob("*.js")):
        text = path.read_text(encoding="utf-8")
        if path.name == "utils.js":
            start, end = text.index(START), text.index(END)
            # the helpers' own block, blanked line for line so the
            # line numbers of what is left stay right
            block = text[start:end]
            text = text[:start] + re.sub(r"[^\n]", " ", block) + text[end:]
        yield path.name, text


def _line(text, at):
    return text.count("\n", 0, at) + 1


def _hand_built():
    found = []
    for name, text in _sources():
        for m in SELECT.finditer(text):
            tag = m.group(0)
            if CLASS_ATTR.search(tag) and not NOT_BOOKS.search(tag):
                found.append(f"{name}:{_line(text, m.start())}: a class <select>")
        for rule, what in (
            (LABEL_FOR, "a class field's label"),
            (HEADING, "a Class heading"),
            (COLUMN, "a Class list column"),
            (VIEW_LINE, 'a view\'s "Class:" line'),
            (ITEM_PICKER, "a report's class picker"),
            (OPTIONS, "options built from a class list"),
        ):
            for m in rule.finditer(text):
                line = text[
                    text.rfind("\n", 0, m.start()) + 1 : text.find("\n", m.end())
                ]
                if NOT_BOOKS.search(line):
                    continue
                found.append(f"{name}:{_line(text, m.start())}: {what}")
    return found


def test_no_class_picker_column_or_filter_is_drawn_by_hand():
    assert _hand_built() == [], "Draw these through ClassPick (utils.js): " + "; ".join(
        _hand_built()
    )


def test_the_scan_finds_a_hand_drawn_one():
    # the rules catch what the pages drew before they went through ClassPick
    samples = [
        '<select id="deposit-class">${classOpts}</select>',
        '<td><select class="dep-other-class" aria-label="x">${o}</select></td>',
        '<select id="rv-class-${t.id}" class="review-class" data-write>',
        '<select name="source_class_id">${classOpts}</select>',
        '<label for="gl-class" style="font-size:11px;">${T(\'Class\')}</label>',
        "<div class=\"form-group\"><label>${T('Class')} *</label>",
        "<th scope=\"col\">${T('Class')}</th>",
        "...(withClass ? [{ label: T('Class'), key: 'class_name' }] : []),",
        "columns: ['#', 'Date', T('Class'), 'Period'],",
        "${p.class_name ? `<strong>${T('Class')}:</strong> ${x}<br>` : ''}",
        "ReportsPage._itemPicker('sbi-class', T('Class'), classes, p.class_id, 'class_id')",
        'const o = classes.filter(c => !c.is_archived).map(c => `<option value="${c.id}">`)',
        'const o = BankingPage._classes_().filter(c => !c.is_archived)\n  .map(c => `<option value="${c.id}">`)',
    ]
    for sample in samples:
        hits = [
            rule
            for rule in (
                LABEL_FOR,
                HEADING,
                COLUMN,
                VIEW_LINE,
                ITEM_PICKER,
                OPTIONS,
            )
            if rule.search(sample)
        ]
        selects = [m for m in SELECT.finditer(sample) if CLASS_ATTR.search(m.group(0))]
        assert hits or selects, sample
    # and leave alone what is not a class of the books
    for sample in (
        '<select id="emp-union-class" name="union_classification_id">',
        '<select id="classes-show" data-no-search>',
        '<select class="line-job">',
        '<select class="review-cost-type">',
    ):
        selects = [
            m
            for m in SELECT.finditer(sample)
            if CLASS_ATTR.search(m.group(0)) and not NOT_BOOKS.search(m.group(0))
        ]
        assert not selects, sample


def test_the_helpers_block_is_where_the_scan_says():
    utils = (JS / "utils.js").read_text(encoding="utf-8")
    assert utils.index(START) < utils.index("const ClassPick = {") < utils.index(END)
