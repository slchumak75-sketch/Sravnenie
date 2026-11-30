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
  products: name === 'b.xlsx' ? [{ name: 'Дверная ручка А', row: 1, sheetIndex: 0 }, { name: 'Дверная ручка А', row: 2, sheetIndex: 0 }] : [{ name: 'Дверная ручка А', row: 1, sheetIndex: 0 }],
  imageSizes: [[32, 24]],
  model: { styles: { xfs: [] }, sheets: [{ name: 'Прайс', images: [{ row: 1, col: 2, imgIndex: 0 }], merges: [{ r0: 0, r1: 0, c0: 0, c1: 1 }], rows: [
    { r: 0, cells: [{ c: 0, v: 'Наименование', mc: 1, mcRaw: 1 }, { c: 1, v: 'Цена' }] },
    { r: 1, cells: [{ c: 0, v: 'Дверная ручка А' }, { c: 1, v: 120 }] },
    { r: 2, cells: [{ c: 0, v: 'Дверная ручка А' }, { c: 1, v: 121 }] },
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
      if (channel === 'match') return { ok: true, pairs: 2, ms: 2, forward: [{ index: 0, matches: [{ index: 0, score: 0.92 }, { index: 1, score: 0.81 }] }], backward: [{ index: 0, matches: [{ index: 0, score: 0.92 }] }, { index: 1, matches: [{ index: 0, score: 0.81 }] }] };
      if (channel === 'getImage') return { dataUrl: 'data:image/png;base64,AAAA' };
      return { ok: true };
    },
  };
  window.eval(script);
  await new Promise(resolve => setTimeout(resolve, 30));
  assert.match(window.document.getElementById('summary-count').textContent, /2 пар найдено/);
  assert.equal(window.document.querySelectorAll('#sheetA .product-row').length, 1);
  assert.equal(window.document.querySelectorAll('#sheetB .product-row').length, 2);
  assert.equal(window.document.querySelector('#sheetA tr:nth-of-type(1) td:not(.row-no)').colSpan, 2);
  assert.equal(window.document.querySelectorAll('.excel-image[src^="data:image/png"]').length, 2);
  const matchButton = window.document.querySelector('#sheetA .match-action');
  assert.equal(matchButton.disabled, false);
  matchButton.click();
  assert.ok(window.document.querySelector('#B-p-0').classList.contains('target-row'));
  assert.match(window.document.getElementById('status').textContent, /Пара 1 из 2.*92%/);
  matchButton.click();
  assert.ok(window.document.querySelector('#B-p-1').classList.contains('target-row'));
  assert.match(window.document.getElementById('status').textContent, /Пара 2 из 2.*81%/);
  dom.window.close();
});
