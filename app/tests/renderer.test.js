'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { JSDOM } = require('jsdom');

const html = fs.readFileSync(path.join(__dirname, '../src/renderer/index.html'), 'utf8');
const script = fs.readFileSync(path.join(__dirname, '../src/renderer/renderer.js'), 'utf8');
const fixture = (name) => ({
  ok: true,
  file: { name },
  products: [{ name: name === 'a.xls' ? 'Дверная ручка А' : 'Дверная ручка А', row: 1, sheetIndex: 0 }],
  model: { styles: { xfs: [] }, sheets: [{ name: 'Прайс', rows: [
    { r: 0, cells: [{ c: 0, v: 'Наименование' }, { c: 1, v: 'Цена' }] },
    { r: 1, cells: [{ c: 0, v: 'Дверная ручка А' }, { c: 1, v: 120 }] },
  ] }] },
});

test('renderer: загружает две книги и показывает выделенную пару', async () => {
  const dom = new JSDOM(html, { runScripts: 'outside-only', pretendToBeVisual: true });
  const { window } = dom;
  window.sravnenie = {
    getPathForFile: () => '',
    ready: async () => ({ preload: ['a.xls', 'b.xlsx'] }),
    invoke: async (channel, args) => {
      if (channel === 'openFile') return fixture(args.path.split(/[\\/]/).pop());
      if (channel === 'match') return { ok: true, pairs: 1, ms: 2, forward: [{ index: 0, matches: [{ index: 0, score: 0.92 }] }], backward: [{ index: 0, matches: [{ index: 0, score: 0.92 }] }] };
      return { ok: true };
    },
  };
  window.eval(script);
  await new Promise(resolve => setTimeout(resolve, 30));
  assert.match(window.document.getElementById('summary-count').textContent, /1 пар найдено/);
  assert.equal(window.document.querySelectorAll('#sheetA .product-row').length, 1);
  assert.equal(window.document.querySelectorAll('#sheetB .product-row').length, 1);
  const matchButton = window.document.querySelector('#sheetA .match-action');
  assert.equal(matchButton.disabled, false);
  matchButton.click();
  assert.ok(window.document.querySelector('#B-p-0').classList.contains('target-row'));
  assert.match(window.document.getElementById('status').textContent, /92%/);
  dom.window.close();
});
