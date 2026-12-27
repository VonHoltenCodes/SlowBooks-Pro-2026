// #1835: the arithmetic of a dialog that is moved and resized, in
// app/static/js/dialog_frame.js. In a browser it is
// tests/test_browser_dialog_frame_1835.py.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.join(__dirname, '../../app/static/js/dialog_frame.js'), 'utf8');
const DialogFrame = vm.runInNewContext(SRC + '\n;DialogFrame', {});
const plain = (o) => JSON.parse(JSON.stringify(o));

const WIN = { width: 1200, height: 800 };
const BOX = { left: 250, top: 40, width: 700, height: 500 };

test('a move keeps the title bar in reach on every side', () => {
    const at = (left, top) => plain(DialogFrame.clampPlace({ ...BOX, left, top }, WIN, 30));
    assert.deepEqual(at(300, 100), { left: 300, top: 100 });
    assert.deepEqual(at(-5000, -5000), { left: 120 - 700, top: 0 });
    assert.deepEqual(at(5000, 5000), { left: 1200 - 120, top: 770 });
});

test('a dialog narrower than what is kept stays whole in the window', () => {
    const at = (left) => DialogFrame.clampPlace({ left, top: 0, width: 80, height: 90 }, WIN, 30).left;
    assert.equal(at(-500), 0);
    assert.equal(at(5000), 1120);
});

test('an edge moves alone; the opposite one stays', () => {
    const r = (edge, dx, dy) => plain(DialogFrame.resizeBox(BOX, edge, dx, dy, WIN));
    assert.deepEqual(r('e', 50, 99), { ...BOX, width: 750 });
    assert.deepEqual(r('s', 99, 60), { ...BOX, height: 560 });
    assert.deepEqual(r('w', -50, 99), { ...BOX, left: 200, width: 750 });
    assert.deepEqual(r('n', 99, -20), { ...BOX, top: 20, height: 520 });
    assert.deepEqual(r('nw', 10, 10), { left: 260, top: 50, width: 690, height: 490 });
});

test('no smaller than the minimum, and the far edge does not move', () => {
    assert.deepEqual(plain(DialogFrame.resizeBox(BOX, 'se', -9999, -9999, WIN)), { ...BOX, width: 360, height: 180 });
    assert.deepEqual(plain(DialogFrame.resizeBox(BOX, 'nw', 9999, 9999, WIN)), { left: 950 - 360, top: 540 - 180, width: 360, height: 180 });
    // one that opened smaller than the minimum does not jump to it
    const low = { ...BOX, height: 120 };
    assert.equal(DialogFrame.resizeBox(low, 's', 0, -50, WIN).height, 120);
});

test('no edge is pulled past the window, and one past it does not jump', () => {
    assert.deepEqual(plain(DialogFrame.resizeBox(BOX, 'se', 9999, 9999, WIN)), { ...BOX, width: 950, height: 760 });
    assert.deepEqual(plain(DialogFrame.resizeBox(BOX, 'nw', -9999, -9999, WIN)), { left: 0, top: 0, width: 950, height: 540 });
    const off = { ...BOX, left: 900 };  // 400 of it past the right edge
    assert.equal(DialogFrame.resizeBox(off, 'e', 5, 0, WIN).width, 700);
    assert.equal(DialogFrame.resizeBox(off, 'e', -5, 0, WIN).width, 695);
    assert.equal(DialogFrame.resizeBox({ ...BOX, left: -600, width: 1100 }, 'e', 9999, 0, WIN).width, 1200);
});

test('the keyboard grows into the room there is, and moves over for it', () => {
    const g = (box, dx, dy) => plain(DialogFrame.growBox(box, dx, dy, WIN));
    assert.deepEqual(g(BOX, 20, 0), { ...BOX, width: 720 });
    assert.deepEqual(g({ ...BOX, left: 500 }, 20, 0), { ...BOX, left: 480, width: 720 });
    assert.deepEqual(g({ ...BOX, left: 0, width: 1190 }, 20, 0), { ...BOX, left: 0, width: 1200 });
    // hanging off a side, it does not jump back into the window
    assert.equal(g({ ...BOX, left: -300 }, 20, 0).left, -300);
    assert.equal(g({ ...BOX, left: 900 }, 20, 0).left, 880);
    assert.deepEqual(g({ ...BOX, width: 365 }, -20, 0), { ...BOX, width: 360 });
    assert.deepEqual(g(BOX, 0, -20), { ...BOX, height: 480 });
});

test('which edge a point is on', () => {
    const at = (x, y) => DialogFrame.edgeAt(BOX, x, y, 8);
    assert.equal(at(245, 300), 'w');
    assert.equal(at(955, 300), 'e');
    assert.equal(at(600, 35), 'n');
    assert.equal(at(600, 545), 's');
    assert.equal(at(955, 545), 'se');
    assert.equal(at(245, 35), 'nw');
    assert.equal(at(945, 545), 'se');  // along the foot, near the corner
    assert.equal(at(600, 300), '');
    assert.equal(at(960, 300), '');
    // the scrollbar, just inside the right border, is not the edge
    assert.equal(at(945, 300), '');
});
