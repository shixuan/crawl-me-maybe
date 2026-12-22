import assert from 'node:assert/strict';
import test from 'node:test';
import * as results from '../../src/crawlme/ui/dashboard/static/js/results.js';

function resultState() {
  return {rows: [], groups: [], classes: new Set(), whens: new Set(), query: '', sort: 'published'};
}

test('items from one analysis retain separate group membership', () => {
  const state = resultState();
  state.rows = [
    {item_id: 'a', analysis_id: 'page1', url_key: 'p1', relevance: 0.8, when: 'open'},
    {item_id: 'b', analysis_id: 'page1', url_key: 'p1', relevance: 0.7, when: 'later'},
    {item_id: 'c', analysis_id: 'page2', url_key: 'p2', relevance: 0.9, when: 'open'},
  ];
  state.groups = [{members: ['a', 'c'], overview: 'Same object'}];
  const rows = results.groupedRows(state);
  assert.equal(rows.length, 2);
  assert.deepEqual(Array.from(rows[0].members, r => r.item_id), ['a', 'c']);
  assert.equal(rows[1].item_id, 'b');
});

test('upcoming remains distinct and during only limits future starts', () => {
  const state = resultState();
  state.timeEnabled = true;
  state.during = '7';
  state.rows = [
    {analysis_id: 'future', when: 'later', starts_on: '2099-01-01', classification: 'RELEVANT'},
    {analysis_id: 'unknown', when: 'undated', classification: 'RELEVANT'},
  ];
  assert.equal(results.buildResults(state).rows.length, 1);
  state.during = '';
  state.whens.add('open');
  assert.equal(results.buildResults(state).rows.length, 0);
  state.whens.clear();
  state.whens.add('later');
  assert.equal(results.buildResults(state).rows[0].analysis_id, 'future');
  state.timeEnabled = false;
  assert.equal(results.buildResults(state).rows.length, 2);
});

test('publication order ignores relevance scores', () => {
  const state = resultState();
  state.rows = [
    {item_id: 'old', published_at: '2026-10-15T12:00:00Z', relevance: 0.9},
    {item_id: 'undated', published_at: '', relevance: 1.0},
    {item_id: 'new', published_at: '2026-10-17T12:00:00Z', relevance: 0.2},
  ];
  assert.deepEqual(Array.from(results.buildResults(state).rows, r => r.item_id), ['new', 'old', 'undated']);
});

test('unknown dates prevent a group from being classified as over', () => {
  assert.equal(results.whenOf({members: [{when: 'over'}, {when: 'undated'}]}), 'undated');
  assert.equal(results.whenOf({members: [{when: 'over'}, {when: 'over'}]}), 'over');
  assert.equal(results.whenOf({members: [{when: 'over'}, {when: 'later', starts_on: '2099-01-01'}]}), 'later');
});

test('new sources use attributed URLs, fall back to page URLs and keep repeated results', () => {
  const state = resultState();
  state.rows = [
    {item_id: 'old', url: 'A'},
    {item_id: 'one', url: 'A', source_urls: ['B', 'C']},
    {item_id: 'two', url: 'C'},
    {item_id: 'missing', url: ''},
  ];
  state.groups = [{members: ['old', 'one'], overview: 'mixed'}];
  state.baselineUrls = new Set(['A', 'B']);
  state.newOnly = true;
  assert.deepEqual(Array.from(results.buildResults(state).rows, row => row.item_id), ['one', 'two']);
});

test('source comparison counts distinct new URLs across results', () => {
  const rows = [{source_urls: ['A', 'C']}, {url: 'C'}, {url: 'D'}];
  assert.deepEqual([...results.newSourceUrls(rows, new Set(['A', 'B']))], ['C', 'D']);
});

test('group titles follow the headline and break ties in source order', () => {
  const state = resultState();
  state.rows = ['First', ' Second ', 'SECOND', 'first'].map((name, i) => ({
    item_id: String(i), title: i ? 'Workshop' : 'First page', extracted: {name: {value: name}},
  }));
  state.groups = [{members: ['0', '1', '2', '3'], overview: 'Summary'}];
  state.headline = 'name';
  assert.equal(results.groupedRows(state)[0].title, 'First');
  state.rows[3].extracted.name.value = ' ';
  assert.equal(results.groupedRows(state)[0].title, 'Second');
  state.headline = 'missing';
  assert.equal(results.groupedRows(state)[0].title, 'First page');
  state.headline = results.TITLE_KEY;
  assert.equal(results.groupedRows(state)[0].title, 'Workshop');
});

test('changing goals discards missing field filters', () => {
  const previous = {hasField: 'name', query: 'coffee', sort: 'title'};
  const state = results.resultState({rows: [], fields: ['city']}, previous);
  assert.equal(state.hasField, '');
  assert.equal(state.query, 'coffee');
  assert.equal(state.sort, 'title');
  assert.equal(results.resultState({rows: [], fields: ['name']}, previous).hasField, 'name');
  assert.equal(results.resultState({rows: [], fields: []}, {hasField: results.ANY_FIELD}).hasField, '');
});
