const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const test = require('node:test');

const source = fs.readFileSync(path.join(__dirname, '../../dashboard/app.js'), 'utf8')
  .replace(/boot\(\);\s*$/, '');

function app() {
  const elements = new Map();
  const context = vm.createContext({
    AbortController, TypeError, setTimeout, clearTimeout,
    document: {
      querySelector(selector) {
        if (!elements.has(selector)) elements.set(selector, { innerHTML: '', textContent: '', hidden: false });
        return elements.get(selector);
      },
    },
  });
  vm.runInContext(source + `
    const requests = [];
    api = (path, signal) => new Promise((resolve, reject) => requests.push({ path, signal, resolve, reject }));
    renderRuns = () => {};
    visible = () => [];
    adopt = data => { state.rows = data.rows; renderCards(); };
    globalThis.app = { state, requests, loadRun, renderCards };
  `, context);
  return { ...context.app, elements };
}

const result = name => ({ rows: [name], goals: [], goal_id: name });

test('irrelevant pages do not increase the item count', () => {
  const ui = app();
  ui.state.rows = [
    {item_id: 'a', url_key: 'p1', classification: 'RELEVANT'},
    {item_id: 'b', url_key: 'p1', classification: 'RELEVANT'},
    {item_id: 'c', url_key: 'p2', classification: 'IRRELEVANT'},
  ];
  ui.renderCards();
  assert.match(ui.elements.get('#tally').innerHTML, /2 items · 2 pages/);
});

function groupingApp() {
  const context = vm.createContext({ URL, document: {
    createElement: () => ({ innerHTML: '', className: '', children: [], append(child) { this.children.push(child); } }),
  } });
  vm.runInContext(source + '\nglobalThis.ui = {state, groupedRows, visible, whenOf, card};', context);
  return context.ui;
}

test('items from one analysis retain separate group membership', () => {
  const ui = groupingApp();
  ui.state.rows = [
    {item_id: 'a', analysis_id: 'page1', url_key: 'p1', relevance: 0.8, when: 'open'},
    {item_id: 'b', analysis_id: 'page1', url_key: 'p1', relevance: 0.7, when: 'later'},
    {item_id: 'c', analysis_id: 'page2', url_key: 'p2', relevance: 0.9, when: 'open'},
  ];
  ui.state.groups = [{members: ['a', 'c'], overview: 'Same object'}];
  const rows = ui.groupedRows();
  assert.equal(rows.length, 2);
  assert.deepEqual(Array.from(rows[0].members, r => r.item_id), ['a', 'c']);
  assert.equal(rows[1].item_id, 'b');
});

test('upcoming remains distinct and during only limits future starts', () => {
  const ui = groupingApp();
  ui.state.timeEnabled = true;
  ui.state.during = '7';
  ui.state.rows = [
    {analysis_id: 'future', when: 'later', starts_on: '2099-01-01', classification: 'RELEVANT'},
    {analysis_id: 'unknown', when: 'undated', classification: 'RELEVANT'},
  ];
  assert.equal(ui.visible().length, 1);
  ui.state.during = '';
  ui.state.whens.add('open');
  assert.equal(ui.visible().length, 0);
  ui.state.whens.clear();
  ui.state.whens.add('later');
  assert.equal(ui.visible()[0].analysis_id, 'future');
  ui.state.timeEnabled = false;
  assert.equal(ui.visible().length, 2);
});

test('groups retain original sources under filtering', () => {
  const ui = groupingApp();
  ui.state.rows = [
    {analysis_id: 'a', classification: 'RELEVANT', relevance: 0.9, when: 'over', ends_on: '2026-09-30',
      summary: 'two large', url: 'https://example.com/a', extracted: {}},
    {analysis_id: 'b', classification: 'RELEVANT', relevance: 0.7, when: 'open', ends_on: '2026-10-04',
      summary: 'any two', url: 'https://example.com/b', extracted: {price: {value: '10'}}},
  ];
  ui.state.groups = [{members: ['a', 'b'], overview: 'Same event; conditions differ.'}];
  ui.state.query = 'any two';
  ui.state.hasField = 'price';
  ui.state.whens.add('open');
  const rows = ui.visible();
  assert.equal(rows.length, 1);
  assert.equal(rows[0].members.length, 2);
  assert.equal(rows[0].ends_on, '');
  const card = ui.card(rows[0]);
  assert.match(card.innerHTML, /class="class-tag">relevant</);
  assert.doesNotMatch(card.innerHTML, /class="score"|avg /);
  assert.match(card.children[0].innerHTML, /two large/);
  assert.match(card.children[1].innerHTML, /any two/);
  assert.match(card.children[0].className, /result-ended/);
  assert.doesNotMatch(card.children[1].className, /result-ended/);
});

test('publication order ignores relevance scores', () => {
  const ui = groupingApp();
  ui.state.rows = [
    {item_id: 'old', published_at: '2026-10-15T12:00:00Z', relevance: 0.9},
    {item_id: 'undated', published_at: '', relevance: 1.0},
    {item_id: 'new', published_at: '2026-10-17T12:00:00Z', relevance: 0.2},
  ];
  assert.deepEqual(Array.from(ui.visible(), r => r.item_id), ['new', 'old', 'undated']);
});

test('cards display classification without scores', () => {
  const ui = groupingApp();
  for (const classification of ['RELEVANT', 'IRRELEVANT']) {
    const card = ui.card({classification, relevance: 0.85, url: 'https://example.com'});
    assert.match(card.innerHTML, new RegExp(`class="class-tag">${classification.toLowerCase()}<`));
    assert.doesNotMatch(card.innerHTML, /class="score"|0\.85/);
  }
});

test('unknown dates prevent a group from being classified as over', () => {
  const ui = groupingApp();
  assert.equal(ui.whenOf({members: [{when: 'over'}, {when: 'undated'}]}, ''), 'undated');
  assert.equal(ui.whenOf({members: [{when: 'over'}, {when: 'over'}]}, ''), 'over');
  assert.equal(ui.whenOf({members: [{when: 'over'}, {when: 'later', starts_on: '2099-01-01'}]}, '2026-01-01'), 'later');
});

test('only the latest run response is adopted', async () => {
  const ui = app();
  const first = ui.loadRun('first');
  const second = ui.loadRun('second');
  assert.equal(ui.requests[0].signal.aborted, true);
  ui.requests[1].resolve(result('second'));
  await second;
  ui.requests[0].resolve(result('first'));
  await first;
  assert.equal(ui.state.run, 'second');
  assert.equal(ui.state.rows[0], 'second');
});

test('filters preserve loading and failure displays', async () => {
  const ui = app();
  ui.state.rows = ['old run'];
  const loading = ui.loadRun('new');
  ui.state.whens.add('open');
  ui.renderCards();
  assert.match(ui.elements.get('#cards').innerHTML, /reading/);
  ui.requests[0].reject(new Error('server offline'));
  await loading;
  ui.state.whens.clear();
  ui.renderCards();
  assert.match(ui.elements.get('#cards').innerHTML, /server offline/);
  assert.equal(ui.state.loading, false);
  const retry = ui.loadRun('new');
  ui.requests[1].resolve(result('new'));
  await retry;
  assert.equal(ui.state.error, '');
  assert.equal(ui.state.rows[0], 'new');
});

test('an older request failure cannot replace the new run', async () => {
  const ui = app();
  const first = ui.loadRun('first');
  const second = ui.loadRun('second');
  ui.requests[1].resolve(result('second'));
  await second;
  ui.requests[0].reject(new Error('old failure'));
  await first;
  assert.equal(ui.state.error, '');
  assert.equal(ui.state.rows[0], 'second');
});

test('request timeout includes response body reads', async () => {
  let expire;
  let cleared = false;
  let reading;
  const bodyStarted = new Promise(resolve => { reading = resolve; });
  const context = vm.createContext({
    AbortController, TypeError,
    setTimeout(callback) { expire = callback; return 1; },
    clearTimeout() { cleared = true; },
    fetch: async (url, { signal }) => ({
      ok: true,
      json: () => new Promise((resolve, reject) => {
        signal.addEventListener('abort', () => reject(new Error('aborted')));
        reading();
      }),
    }),
  });
  vm.runInContext(source, context);
  const request = vm.runInContext('api("/api/run/test")', context);
  await bodyStarted;
  expire();
  await assert.rejects(request, /request timed out/);
  assert.equal(cleared, true);
});

test('default filters show relevant results except past ones', () => {
  const context = vm.createContext({
    URL,
    document: { querySelector: () => ({ closest: () => ({}) }) },
  });
  vm.runInContext(source + `
    renderFieldChoices = renderChips = renderWhenChips = renderCards = () => {};
    globalThis.ui = {state, adopt, visible};
  `, context);
  const {ui} = context;
  const rows = [
    {analysis_id: 'expired', when: 'over', classification: 'RELEVANT'},
    {analysis_id: 'live', when: 'open', classification: 'RELEVANT'},
    {analysis_id: 'uncertain', when: 'undated', classification: 'RELEVANT'},
    {analysis_id: 'future', when: 'later', classification: 'RELEVANT'},
    {analysis_id: 'rejected', when: 'undated', classification: 'IRRELEVANT'},
  ];
  const data = {goal_id: 'g', rows, goals: [], fields: [], time_enabled: true};
  ui.adopt(data);
  assert.equal(ui.state.rows.length, 5);
  assert.deepEqual(Array.from(ui.state.classes), ['RELEVANT']);
  assert.deepEqual(Array.from(ui.state.whens), ['open', 'later', 'undated']);
  assert.equal(ui.visible().length, 3);
  assert.equal(ui.visible().some(r => r.analysis_id === 'expired'), false);
  assert.equal(ui.visible().some(r => r.analysis_id === 'rejected'), false);
  ui.state.whens.clear();
  ui.state.whens.add('over');
  assert.equal(ui.visible()[0].analysis_id, 'expired');
  ui.state.whens.clear();
  ui.state.classes = new Set(['IRRELEVANT']);
  assert.equal(ui.visible()[0].analysis_id, 'rejected');
  ui.adopt({...data, time_enabled: false});
  assert.equal(ui.state.whens.size, 0);
  assert.equal(ui.visible().length, 4);
});

test('new sources use attributed URLs, fall back to page URLs and keep repeated results', () => {
  const ui = groupingApp();
  ui.state.rows = [
    {item_id: 'old', url: 'A'},
    {item_id: 'one', url: 'A', source_urls: ['B', 'C']},
    {item_id: 'two', url: 'C'},
    {item_id: 'missing', url: ''},
  ];
  ui.state.groups = [{members: ['old', 'one'], overview: 'mixed'}];
  ui.state.baselineUrls = new Set(['A', 'B']);
  ui.state.newOnly = true;
  assert.deepEqual(Array.from(ui.visible(), row => row.item_id), ['one', 'two']);
});
