// Executes the shipped page script with a minimal DOM and real loopback HTTP.
// This is a frontend contract + HTTP integration test, not a browser rendering test.
const assert = require('node:assert/strict');
const vm = require('node:vm');

(async () => {
  const [base, mode] = process.argv.slice(2);
  assert.equal(new URL(base).hostname, '127.0.0.1');
  const html = await (await fetch(base + '/api-test.html')).text();
  const onclick = html.match(/onclick="([^"]+)"[^>]*>⚠️ 确认清空/)[1];
  assert.equal(onclick, "promptOpCode('deleteTrades')");
  const passwordInput = html.match(/<input[^>]*id="opCodeInput"[^>]*>/)[0];
  assert(passwordInput.includes('type="password"'));
  assert(!passwordInput.includes('maxlength='), 'environment codes must not be silently truncated');
  const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
  const elements = new Map();
  const element = id => {
    if (!elements.has(id)) {
      const classes = new Set();
      elements.set(id, {value: '', textContent: '', innerHTML: '', style: {},
        classList: {add: x => classes.add(x), remove: x => classes.delete(x), contains: x => classes.has(x)},
        focus() {}, addEventListener() {}});
    }
    return elements.get(id);
  };
  let allowConfirm = true;
  const calls = [];
  const context = vm.createContext({document: {getElementById: element},
    confirm: () => allowConfirm,
    fetch: async (path, options) => {
      const response = await fetch(base + path, options);
      calls.push({path, method: options?.method || 'GET', status: response.status});
      return response;
    }});
  vm.runInContext(script, context);
  const run = code => vm.runInContext(code, context);
  const enter = async code => {
    run(onclick);
    assert(element('opCodeModal').classList.contains('active'));
    element('opCodeInput').value = code;
    await run('confirmOpCode()');
  };
  run(onclick);
  run('closeModal(); confirmOpCode()');
  assert.equal(calls.length, 0, 'modal cancel must not submit');
  for (const code of ['', '   ']) {
    await enter(code);
    assert.equal(calls.length, 0, 'empty input must not submit');
    assert.equal(element('modal-error').style.display, 'block');
  }
  allowConfirm = false;
  await enter('test-only-control-code');
  assert.equal(calls.length, 0, 'confirmation cancel must not submit');
  assert.equal(element('opCodeInput').value, '', 'closing modal clears secret');
  allowConfirm = true;
  const stats = async () => {
    await run('fetchSimStats()');
    const data = JSON.parse(element('stats-response').textContent);
    assert.equal(data.success, true);
    return data.summary.trade_count;
  };
  assert.equal(await stats(), 1);
  await run('fetchConfig()');
  assert.equal(JSON.parse(element('config-response').textContent).success, true);
  // Missing-header HTTP bypass is rejected even though UI refuses empty input.
  const missing = await fetch(base + '/api/v1/trades', {method: 'DELETE'});
  assert.equal(missing.status, 401);
  for (const code of mode === 'unconfigured' ? ['test-only-control-code'] : ['wrong-test-code']) {
    const before = calls.length;
    await enter(code);
    assert.equal(calls.length, before + 1, '401 must not refresh stats');
    assert.equal(calls.at(-1).status, 401);
    assert(element('delete-response').textContent.includes('鉴权失败'));
    assert(!element('delete-response').textContent.includes(code));
    assert.equal(element('opCodeInput').value, '');
    assert.equal(await stats(), 1, 'rejected delete must retain temporary row');
  }
  if (mode === 'configured') {
    const before = calls.length;
    await enter('test-only-control-code');
    assert.deepEqual(calls.slice(before), [
      {path:'/api/v1/trades', method:'DELETE', status:200},
      {path:'/api/v1/sim-stats', method:'GET', status:200}
    ]);
    assert.equal(JSON.parse(element('delete-response').textContent).success, true);
    assert.equal(await stats(), 0);
  }
  console.log(`PASS frontend contract + actual loopback HTTP (${mode}): cancel/empty/header/401/delete/read-only`);
})().catch(() => { console.error('FAIL frontend contract / HTTP integration; credentials suppressed'); process.exitCode = 1; });
