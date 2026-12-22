import assert from 'node:assert/strict';
import test from 'node:test';
import { initDashboard } from '../../src/crawlme/ui/dashboard/static/js/dashboard.js';

class Element {
  children = [];
  textContent = '';
  set innerHTML(value) { this.html = value; this.children = []; }
  get innerHTML() { return this.html || ''; }
  addEventListener(name, listener) { this.listeners ??= {}; this.listeners[name] = listener; }
  querySelector(selector) {
    return this.children.find(child => child.matches?.(selector)) ?? null;
  }
  append(...children) { this.children.push(...children); }
  replaceChildren() { this.children = []; }
  setAttribute(name, value) { this[name] = value; }
  closest() { return this; }
  close() { this.open = false; this.listeners?.close?.(); }
  showModal() { this.open = true; }
}

const row = (url, fields = {}) => ({url, item_id: url, classification: 'RELEVANT', ...fields});
const data = (rows, fields = {}) => ({rows, fields: [], goals: [], goal_id: 'g', ...fields});

async function page(t, current) {
  const elements = new Map();
  const get = id => {
    if (!elements.has(id)) elements.set(id, new Element());
    return elements.get(id);
  };
  globalThis.document = {
    querySelector: get, querySelectorAll: () => [], createElement: () => new Element(),
    addEventListener() {},
  };
  t.after(() => { delete globalThis.document; });
  const requests = [];
  const runs = ['current', 'a', 'b'].map(run => ({
    run, task_id: 'task-' + run, analyses: 1, pages: 1, state: 'COMPLETED', prompt: 'Original',
  }));
  const response = body => ({ok: true, json: async () => body});
  t.mock.method(globalThis, 'fetch', async (path, {signal}) => {
    if (path === '/api/runs') return response({runs});
    if (path === '/api/run/current') return response(current);
    return new Promise((resolve, reject) => requests.push({path, signal, resolve: body => resolve(response(body)), reject}));
  });
  await initDashboard();
  const choose = index => {
    get('#choose-baseline').onclick();
    return get('#baseline-list').children[index].children[0].onclick();
  };
  return {get, requests, choose, runs};
}

test('comparison uses the listed goal even after a replay', async t => {
  const {get, runs, choose, requests} = await page(t, data([row('X')]));
  runs[1].goal_id = 'original';
  const comparing = choose(0);
  const request = requests[0];
  request.resolve(request.path.endsWith('/original') ? data([row('X')]) : data([row('Y')]));
  await comparing;
  assert.equal(request.path, '/api/run/a/original');
  assert.equal(get('#source-count').textContent, '0 new sources');
  assert.equal(get('#new-only').checked, true);
  assert.equal(get('#cards').children.length, 0);
});

for (const first of ['comparison', 'refresh']) {
  test(`dedup refresh keeps new sources when ${first} finishes first`, async t => {
    const goals = [{goal_id: 'g'}];
    const {get, runs, choose, requests} = await page(t, data([row('X')], {goals}));
    const comparing = choose(0);
    runs[0] = {...runs[0], dedup_id: 'updated'};
    const refreshing = get('[data-page="dashboard"]').listeners.revisit();
    await new Promise(resolve => setImmediate(resolve));
    const finishComparison = () => {
      requests[0].resolve(data([row('X')]));
      return comparing;
    };
    if (first === 'comparison') {
      await finishComparison();
      assert.match(get('#cards').innerHTML, /reading/);
    }
    requests[1].resolve(data([row('X'), row('Y')], {goals}));
    await refreshing;
    if (first === 'refresh') await finishComparison();
    assert.equal(get('#new-only').checked, true);
    assert.equal(get('#source-count').textContent, '1 new source');
    assert.equal(get('#cards').children.length, 1);
    assert.match(get('#cards').children[0].innerHTML, /href="Y"/);
  });
}

test('switching baselines ignores the superseded response and clearing restores the list', async t => {
  const {get, choose, requests} = await page(t, data([row('A'), row('B')]));
  const first = choose(0);
  const second = choose(1);
  assert.ok(requests[0].signal.aborted);
  requests[1].resolve(data([row('B')]));
  await second;
  requests[0].resolve(data([row('A')]));
  await first;
  assert.equal(get('#baseline-name').textContent, 'task-b');
  assert.equal(get('#source-count').textContent, '1 new source');
  assert.match(get('#cards').children[0].innerHTML, /href="A"/);
  get('#clear-baseline').onclick();
  assert.equal(get('#cards').children.length, 2);
});

test('switching current runs preserves loading, errors, retry and latest response', async t => {
  const {get, requests} = await page(t, data([]));
  const select = index => get('#runs').children[index].children[0].onclick();
  const first = select(1);
  const second = select(2);
  assert.ok(requests[0].signal.aborted);
  get('#q').oninput({target: {value: ''}});
  assert.match(get('#cards').innerHTML, /reading/);
  requests[1].reject(new Error('server offline'));
  await second;
  requests[0].resolve(data([row('stale')]));
  await first;
  assert.match(get('#cards').innerHTML, /server offline/);
  const retry = select(2);
  requests[2].resolve(data([row('latest')]));
  await retry;
  assert.match(get('#cards').children[0].innerHTML, /href="latest"/);
  const older = select(1);
  const newer = select(2);
  requests[4].resolve(data([row('newer')]));
  await newer;
  requests[3].reject(new Error('ignored'));
  await older;
  assert.match(get('#cards').children[0].innerHTML, /href="newer"/);
});

test('cards preserve group members and default filters and count relevant items', async t => {
  const {get} = await page(t, data([
    row('a', {when: 'over', summary: 'two large'}),
    row('b', {when: 'open', summary: 'any two'}),
    row('old', {when: 'over'}),
    row('irrelevant', {classification: 'IRRELEVANT'}),
  ], {time_enabled: true, groups: [{members: ['a','b'], overview: 'same offer'}]}));
  const cards = get('#cards').children;
  assert.equal(cards.length, 1);
  assert.doesNotMatch(cards[0].innerHTML, /class="class-tag"|class="when-range"/);
  assert.doesNotMatch(cards[0].children[0].innerHTML, /class="class-tag"/);
  assert.doesNotMatch(cards[0].innerHTML, /class="score"|avg /);
  assert.match(cards[0].children[0].className, /result-ended/);
  assert.match(cards[0].children[1].innerHTML, /any two/);
  assert.match(get('#tally').innerHTML, /3 items · 4 pages/);
});

test('card headers show dates or the irrelevant label', async t => {
  const {get} = await page(t, data([
    row('dated', {when: 'open', ends_on: '2026-12-31'}),
    row('irrelevant', {classification: 'IRRELEVANT', when: 'undated'}),
  ]));
  const header = get('#cards').children[0].innerHTML.split('</div>')[0];
  assert.match(header, /class="when-range">until /);
  assert.doesNotMatch(header, /class="class-tag"/);
  get('#chips').children[0].onclick();
  assert.match(get('#cards').children[1].innerHTML, /class="class-tag">irrelevant/);
});

test('timeout during response body read shows the error and clears the timer', async t => {
  const {get} = await page(t, data([]));
  let expire, cleared = false, started;
  const reading = new Promise(resolve => { started = resolve; });
  t.mock.method(globalThis, 'setTimeout', callback => { expire = callback; return 1; });
  t.mock.method(globalThis, 'clearTimeout', () => { cleared = true; });
  t.mock.method(globalThis, 'fetch', async (_, {signal}) => ({
    ok: true, json: () => new Promise((_, reject) => {
      signal.addEventListener('abort', () => reject(new Error('aborted')));
      started();
    }),
  }));
  const loading = get('#runs').children[1].children[0].onclick();
  await reading;
  expire();
  await loading;
  assert.match(get('#cards').innerHTML, /timed out/);
  assert.ok(cleared);
});

test('changing runs clears unavailable fields and stale comparisons', async t => {
  const {get, choose, requests} = await page(t, data([row('A')], {fields: ['merchant']}));
  get('#has-field').onchange({target: {value: 'merchant'}});
  const comparing = choose(0);
  const loading = get('#runs').children[2].children[0].onclick();
  assert.ok(requests[0].signal.aborted);
  requests[1].resolve(data([row('B')]));
  await loading;
  requests[0].resolve(data([row('B')]));
  await comparing;
  assert.equal(get('#baseline-name').textContent, '');
  assert.equal(get('#new-only').disabled, true);
  assert.match(get('#cards').children[0].innerHTML, /href="B"/);
});

test('switching goals cancels a pending comparison', async t => {
  const goals = [{goal_id: 'g'}, {goal_id: 'replay'}];
  const {get, choose, requests} = await page(t, data([row('X')], {goals}));
  const comparing = choose(0);
  get('#goal').value = 'replay';
  const switching = get('#goal').onchange();
  assert.ok(requests[0].signal.aborted);
  requests[1].resolve(data([row('Y')], {goals, goal_id: 'replay'}));
  await switching;
  requests[0].resolve(data([row('Y')]));
  await comparing;
  assert.equal(get('#new-only').disabled, true);
  assert.equal(get('#source-count').textContent, '');
  assert.match(get('#cards').children[0].innerHTML, /href="Y"/);
});

test('job results open the requested task and replay goal', async t => {
  const {get, requests} = await page(t, data([]));
  globalThis.location = {hash: '#/dashboard?task=task-b'};
  t.after(() => { delete globalThis.location; });
  const open = get('[data-page="dashboard"]').listeners.revisit();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(requests[0].path, '/api/run/b');
  requests[0].resolve(data([row('resumed')]));
  await open;
  assert.match(get('#cards').children[0].innerHTML, /href="resumed"/);
  globalThis.location.hash += '&goal=alternate';
  const replay = get('[data-page="dashboard"]').listeners.revisit();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(requests[1].path, '/api/run/b/alternate');
  requests[1].resolve(data([row('replayed')], {goal_id: 'alternate'}));
  await replay;
  assert.match(get('#cards').children[0].innerHTML, /href="replayed"/);
});

for (const action of ['replay', 'dedup']) {
  test(`${action} opens with the selected goal`, async t => {
    const goals = [{goal_id: 'g', prompt: 'Original'}, {goal_id: 'other', prompt: 'Other'}];
    const {get, requests} = await page(t, data([], {goals}));
    get('#goal').value = 'other';
    const switching = get('#goal').onchange();
    requests[0].resolve(data([], {goals, goal_id: 'other'}));
    await switching;

    const form = get(`#${action}-form`);
    form.reset = () => {};
    form.elements = action === 'replay' ? {prompt: {}, force: {}, reextract: {}} : {};
    form.querySelector = () => ({classList: {toggle() {}}});
    get(`#open-${action}`).onclick();
    requests[1].reject(new Error('offline'));
    assert.ok(get(`#${action}-dialog`).open);
    if (action === 'replay') assert.equal(form.elements.prompt.value, 'Other');
  });
}

test('revisit refreshes dedup and keeps the selected goal and filters', async t => {
  const goals = [{goal_id: 'g'}, {goal_id: 'other'}];
  const rows = [row('A'), row('B'), row('C', {classification: 'IRRELEVANT'})];
  const {get, runs, requests} = await page(t, data(rows, {goals}));
  get('#goal').value = 'other';
  const switching = get('#goal').onchange();
  requests[0].resolve(data(rows, {goals, goal_id: 'other'}));
  await switching;
  get('#chips').children[1].onclick();
  assert.equal(get('#cards').children.length, 3);

  const revisit = get('[data-page="dashboard"]').listeners.revisit;
  runs[0] = {...runs[0], dedup_id: 'updated'};
  const refresh = revisit();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(requests[1].path, '/api/run/current/other');
  requests[1].resolve(data(rows, {goals, goal_id: 'other', groups: [{members: ['A','B'], overview: 'merged'}]}));
  await refresh;
  assert.equal(get('#cards').children.length, 2);
  assert.match(get('#cards').children[0].innerHTML, /merged/);
  await revisit();
  assert.equal(requests.length, 2);
});

test('goal options distinguish replays with the same prompt', async t => {
  const goals = [
    {goal_id: 'g', prompt: 'Find <things>', analyzed_at: '2026-01-02T12:34:00'},
    {goal_id: 'old', prompt: 'Find <things>'},
  ];
  const {get} = await page(t, data([], {goals}));
  assert.match(get('#goal').innerHTML, /2026-01-02 12:34 · g · Find &lt;things&gt;/);
  assert.match(get('#goal').innerHTML, /not analysed · old · Find/);
});
