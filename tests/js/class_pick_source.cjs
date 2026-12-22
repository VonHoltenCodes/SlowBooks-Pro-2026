// ClassPick's block of utils.js (#1648): the class pickers, columns and
// filters every page draws through. A probe that loads a page alone, with
// its own $ and $$ rather than utils.js's, runs this in its context first.
const fs = require('node:fs');
const path = require('node:path');

module.exports = function classPickSource() {
    const utils = fs.readFileSync(path.join(__dirname, '../../app/static/js/utils.js'), 'utf8');
    const start = utils.indexOf('const ClassPick = {');
    const end = utils.indexOf('// ---- end of the class pickers');
    return utils.slice(start, end) + '\nthis.ClassPick = ClassPick;';
};
