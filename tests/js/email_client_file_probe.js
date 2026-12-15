globalThis.window = globalThis;
require('../../app/static/js/email_signin.js');
const crypto = require('crypto');
const p = window.EmailSignIn.parseClientFile;
// Made up at run time: no literal client secret is kept in the repository.
const digits = Array.from(crypto.randomBytes(12), function (b) { return String(b % 10); }).join('');
const id = digits + '-' + crypto.randomBytes(16).toString('hex') + '.apps.googleusercontent.com';
const secret = crypto.randomBytes(24).toString('base64url');
const out = {
  used: {clientId: id, clientSecret: secret},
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
