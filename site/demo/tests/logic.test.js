const test = require('node:test');
const assert = require('node:assert/strict');
const L = require('../logic.js');

const fresh = () => L.createState('guia');

test('palavra-chave ignora acento e caixa', () => {
  assert.ok(L.containsKeyword('Quero o GUÍA!', 'guia'));
  assert.ok(!L.containsKeyword('oi', 'guia'));
  assert.ok(!L.containsKeyword('qualquer', ''));
});

test('comentário sem palavra-chave não cria cartão', () => {
  const s = fresh();
  assert.equal(L.comment(s, '@a.exemplo', 'bom dia').type, 'ignored');
  assert.equal(s.cards.length, 0);
  assert.equal(s.ignored, 1);
});

test('mesma pessoa comentando de novo não gera segunda DM', () => {
  const s = fresh();
  assert.equal(L.comment(s, '@a.exemplo', 'guia').type, 'created');
  assert.equal(L.comment(s, '@a.exemplo', 'GUIA!').type, 'duplicate');
  const t = L.totals(s, {});
  assert.equal(t.total, 1);
  assert.equal(t.blocked, 1);
});

test('só libera depois de seguir e conferir; conferir sem seguir não libera', () => {
  const s = fresh();
  const { card } = L.comment(s, '@a.exemplo', 'guia');
  assert.equal(L.act(s, card.id, 'tap').type, 'invalid'); // ainda sem DM
  L.act(s, card.id, 'send');
  L.act(s, card.id, 'tap');
  assert.equal(L.act(s, card.id, 'check').type, 'not-following');
  assert.equal(card.stage, 'espera');
  L.act(s, card.id, 'follow');
  assert.equal(L.act(s, card.id, 'check').type, 'moved');
  assert.equal(card.stage, 'liberado');
});

test('totais reconciliam a cada passo e depois de filtrar', () => {
  const s = fresh();
  const users = ['@a.exemplo', '@b.demo', '@c.teste', '@d.amostra'];
  const cards = users.map((u) => L.comment(s, u, 'guia').card);
  L.comment(s, '@a.exemplo', 'guia'); // duplicado
  const steps = [
    [cards[0], 'send'], [cards[1], 'send'], [cards[2], 'send'],
    [cards[0], 'tap'], [cards[1], 'tap'], [cards[0], 'follow'], [cards[0], 'check'],
  ];
  const filters = [{}, { stage: 'espera' }, { query: 'B.DEMO' }, { query: 'zzz' }, { stage: 'liberado', query: 'a.' }];
  for (const [c, a] of steps) {
    L.act(s, c.id, a);
    for (const f of filters) {
      const t = L.totals(s, f);
      assert.equal(t.total, t.by.comentou + t.by.dm + t.by.espera + t.by.liberado);
      assert.equal(t.dms, t.by.dm + t.by.espera + t.by.liberado);
      assert.equal(t.shown, Object.values(t.shownBy).reduce((x, y) => x + y, 0));
      assert.ok(t.shown <= t.total && t.ok);
    }
  }
  const t = L.totals(s, { stage: 'liberado' });
  assert.deepEqual([t.total, t.dms, t.espera, t.liberado, t.shown, t.blocked], [4, 3, 1, 1, 1, 1]);
});
