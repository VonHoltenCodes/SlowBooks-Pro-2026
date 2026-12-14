globalThis.window = globalThis;
require('../../app/static/js/email_signin.js');
const p = window.EmailSignIn.parseClientFile;
const id = '123456789012-abcdefghijklmnopqrstuvwxyz012345.apps.googleusercontent.com';
const secret = 'GOCSPX-' + 'x'.repeat(28);
const out = {
  desktop: p(JSON.stringify({installed: {client_id: id, client_secret: secret, redirect_uris: ['http://localhost']}})),
  web: p(JSON.stringify({web: {client_id: id, client_secret: secret}})),
  notjson: p('this is not json'),
  empty: p(''),
  noid: p(JSON.stringify({installed: {client_secret: secret}})),
  nosecret: p(JSON.stringify({installed: {client_id: id}})),
  toobig: p('{"installed":' + ' '.repeat(70000) + '{}]}'),
  array: p('[1,2]'),
};
process.stdout.write(JSON.stringify(out));