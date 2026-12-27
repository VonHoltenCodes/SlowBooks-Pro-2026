// #1647 (Grid UI tweaks): a row's less-used actions under one More button,
// so a row with many buttons stays on one line. rowMore() and rowMenuItem()
// in utils.js draw the WAI-ARIA menu button; each item is the action
// rowAction draws on the row, under the same read-only, bookkeeper and
// administrator rules. The menu's keys and placing are driven in the
// browser (tests/test_browser_row_more_menu_1647.py).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const UTILS = fs.readFileSync(path.join(__dirname, '../../app/static/js/utils.js'), 'utf8');
const ESCAPE = UTILS.slice(UTILS.indexOf('function escapeHtml('), UTILS.indexOf('\n}\n', UTILS.indexOf('function escapeHtml(')) + 3);
const MORE = UTILS.slice(UTILS.indexOf('let _rowMoreSeq = 0;'), UTILS.indexOf("if (typeof window !== 'undefined') window.RowMore = RowMore;"));

function context(app) {
    const ctx = { console };
    if (app) ctx.App = app;
    vm.createContext(ctx);
    vm.runInContext(ESCAPE + MORE + '\nthis.rowMore = rowMore; this.rowMenuItem = rowMenuItem; this.RowMore = RowMore;', ctx);
    return ctx;
}

const ADMIN = { isLocked: () => false, isAdmin: () => true };
const READ_ONLY = { isLocked: () => true, isAdmin: () => false };
const BOOKKEEPER = { isLocked: () => false, isAdmin: () => false };

test('More is a menu button, its items menu items, the live one the call it makes', () => {
    const { rowMore, rowMenuItem } = context(ADMIN);
    const html = rowMore([
        rowMenuItem('Withdraw', 'JobsPage.coWithdraw(4)', { attrs: 'data-write title="Take it back"' }),
        rowMenuItem('Void', 'JobsPage.coVoid(4)', { cls: 'btn-danger', attrs: 'data-destructive' }),
    ]);
    const btn = /<button[^>]*class="[^"]*row-more-btn[^"]*"[^>]*>([^<]*)<\/button>/.exec(html);
    assert.ok(btn, html);
    assert.equal(btn[1], 'More');
    assert.match(btn[0], /type="button"/);
    assert.match(btn[0], /class="btn btn-sm btn-secondary row-more-btn"/);
    assert.match(btn[0], /aria-haspopup="menu"/);
    assert.match(btn[0], /aria-expanded="false"/);
    const menuId = /aria-controls="([^"]+)"/.exec(btn[0])[1];
    const btnId = /id="([^"]+)"/.exec(btn[0])[1];
    // the menu: named by its button, closed, every child a menu item
    const menu = new RegExp(`<span class="row-more-menu" role="menu" id="${menuId}" aria-labelledby="${btnId}" hidden>(.*)</span></span>$`).exec(html);
    assert.ok(menu, html);
    assert.equal(menu[1],
        '<button type="button" role="menuitem" tabindex="-1" class="row-more-item" data-write title="Take it back" onclick="JobsPage.coWithdraw(4)">Withdraw</button>'
        + '<button type="button" role="menuitem" tabindex="-1" class="row-more-item row-more-item--danger" data-destructive onclick="JobsPage.coVoid(4)">Void</button>');
    // the button is drawn before its menu, in a box of their own
    assert.match(html, /^<span class="row-more" data-row-more><button /);
});

test('an unavailable item is listed, grayed, says why, and keeps its call', () => {
    const { rowMore, rowMenuItem } = context(ADMIN);
    const item = rowMenuItem('Void', 'JobsPage.coVoid(4)', {
        cls: 'btn-danger', attrs: 'data-destructive title="Void it"', off: "Only an approved change order <can> be voided",
    });
    assert.match(item, /^<button type="button" role="menuitem" tabindex="-1" class="row-more-item row-more-item--danger" data-destructive onclick="JobsPage\.coVoid\(4\)" aria-disabled="true" data-unavailable/);
    // not `disabled`: the arrows still reach it and it says why
    assert.doesNotMatch(item, /\sdisabled[\s>]/);
    // the reason replaces the live title, escaped
    assert.doesNotMatch(item, /title="Void it"/);
    const why = 'Only an approved change order &lt;can&gt; be voided';
    assert.match(item, new RegExp(`title="${why}"`));
    // named by its words, described by its reason, both written in it
    const named = /aria-labelledby="([^"]+)"/.exec(item)[1];
    const described = /aria-describedby="([^"]+)"/.exec(item)[1];
    assert.match(item, new RegExp(`<span id="${named}">Void</span><span class="row-more-why" id="${described}">${why}</span></button>$`));
    // each has its own
    const again = rowMenuItem('Void', 'JobsPage.coVoid(5)', { off: 'x' });
    assert.notEqual(/aria-describedby="([^"]+)"/.exec(again)[1], described);
    // a menu of unavailable items is still drawn: it says why for each
    assert.match(rowMore([item]), /role="menu"/);
});

test('a locked sign-in is offered no write through the menu', () => {
    const { rowMore, rowMenuItem } = context(READ_ONLY);
    // an unavailable write is never drawn for it
    assert.equal(rowMenuItem('Promote', 'JobsPage.coPromote(4)', { attrs: 'data-write', off: 'Only a potential change order can be promoted' }), '');
    // a live one is drawn with its marks, and the read-only rules hide it
    // (App.hideWriteControls) as they hide a row's button
    assert.match(rowMenuItem('Withdraw', 'JobsPage.coWithdraw(4)', { attrs: 'data-write' }), /data-write onclick="JobsPage\.coWithdraw\(4\)"/);
    // a read stays, grayed, saying why
    assert.match(rowMenuItem('History', 'ItemsPage.showMovements(2)', { off: 'No count', read: true }), /aria-disabled="true"/);
    // every item left out: no More at all
    assert.equal(rowMore([
        rowMenuItem('Promote', 'JobsPage.coPromote(4)', { attrs: 'data-write', off: 'x' }),
        rowMenuItem('Void', 'JobsPage.coVoid(4)', { attrs: 'data-destructive', off: 'y' }),
    ]), '');
    assert.equal(rowMore([]), '');
});

test("the administrator's item is never grayed for anyone else", () => {
    const bk = context(BOOKKEEPER);
    assert.equal(bk.rowMenuItem('Make Active', 'ActiveLists.set(1)', { attrs: 'data-write data-admin', off: 'x' }), '');
    // live, it carries data-admin, which App.adminPass hides
    assert.match(bk.rowMenuItem('Make Active', 'ActiveLists.set(1)', { attrs: 'data-write data-admin' }), /data-admin onclick=/);
    // the administrator sees it grayed with the reason
    assert.match(context(ADMIN).rowMenuItem('Make Active', 'ActiveLists.set(1)', { attrs: 'data-write data-admin', off: 'x' }), /aria-disabled="true"/);
});

// A stand-in for the page after the role passes ran: each item hidden or
// not, as App.hideWriteControls and App.adminPass left it.
function drawn(hidden) {
    const cls = new Set();
    const items = hidden.map(h => ({ hidden: false, classList: { contains: c => c === 'hidden' && h } }));
    const menu = { querySelectorAll: () => items };
    const wrap = {
        querySelector: () => menu,
        classList: { toggle: (c, on) => (on ? cls.add(c) : cls.delete(c)), contains: c => cls.has(c) },
    };
    return { wrap, root: { querySelectorAll: () => [wrap] } };
}

test('a More whose every item the role passes hid is hidden itself', () => {
    const { RowMore } = context(READ_ONLY);
    const all = drawn([true, true]);
    RowMore.prune(all.root);
    assert.ok(all.wrap.classList.contains('hidden'));
    const some = drawn([true, false]);
    RowMore.prune(some.root);
    assert.ok(!some.wrap.classList.contains('hidden'));
    // and only the items left are walked
    assert.equal(RowMore.items(some.wrap.querySelector()).length, 1);
});

test('App.rolePass prunes a More after the passes', () => {
    const app = fs.readFileSync(path.join(__dirname, '../../app/static/js/app.js'), 'utf8');
    const pass = app.slice(app.indexOf('    rolePass(root) {'), app.indexOf('\n    },', app.indexOf('    rolePass(root) {')));
    assert.ok(pass.indexOf('App.readOnlyPass(root)') < pass.indexOf('RowMore.prune(root)'), pass);
});
