const $ = id => document.getElementById(id);
async function call(method, path, body) {
  const o = { method, headers: { 'X-SV': '1' }, credentials: 'same-origin' };
  if (body !== undefined) { o.body = JSON.stringify(body); o.headers['Content-Type'] = 'application/json'; }
  let r; try { r = await fetch(path, o); } catch (e) { throw new Error('Cannot reach the server.'); }
  let j = null; try { j = await r.json(); } catch (e) {}
  if (!r.ok) throw new Error((j && j.error) || 'The server answered ' + r.status + '.');
  return j;
}
let mode = '';
async function start() {
  try {
    const a = await call('GET', '/api/auth');
    if (a.brand && window.applyBrand) window.applyBrand(a.brand);
    if (a.mode === 'none' || a.signed_in) { location.replace('/'); return; }
    mode = a.mode;
  } catch (e) { $('intro').textContent = e.message; return; }
  const setup = mode === 'setup';
  $('intro').textContent = setup
    ? 'Welcome. Choose a user name and password for your vault, or skip the password if this is only on your private network.'
    : 'Sign in to open your vault.';
  $('fields').hidden = false; $('go').hidden = false; $('skip').hidden = !setup; $('pass2').hidden = !setup;
  $('go').textContent = setup ? 'Create sign-in' : 'Sign in';
  $('pass').autocomplete = setup ? 'new-password' : 'current-password';
  $('user').focus();
}
$('sf').addEventListener('submit', async e => {
  e.preventDefault(); $('err').textContent = '';
  const setup = mode === 'setup', user = $('user').value.trim(), pw = $('pass').value;
  if (setup && pw !== $('pass2').value) { $('err').textContent = 'The two passwords do not match.'; return; }
  $('go').disabled = true;
  try {
    await call('POST', setup ? '/api/setup' : '/api/login', setup ? { mode: 'password', username: user, password: pw } : { username: user, password: pw });
    location.replace('/');
  } catch (err) { $('err').textContent = err.message; $('pass').value = ''; $('pass2').value = ''; $('go').disabled = false; }
});
$('skip').addEventListener('click', async () => {
  if (!confirm('Anyone who can reach this address will be able to open your vault. Continue without a password?')) return;
  try { await call('POST', '/api/setup', { mode: 'none' }); location.replace('/'); } catch (err) { $('err').textContent = err.message; }
});
start();
