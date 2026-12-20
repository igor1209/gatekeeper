/* Regras do simulador, sem DOM. Espelham app/main.py e app/matcher.py:
   palavra-chave sem acento/caixa, 1 reserva por pessoa por post, follow checado só no toque. */
(function (root) {
  'use strict';

  var STAGES = ['comentou', 'dm', 'espera', 'liberado'];

  function normalize(text) {
    return String(text).normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  }

  function containsKeyword(comment, keyword) {
    var k = normalize(keyword).trim();
    return k !== '' && normalize(comment).indexOf(k) !== -1;
  }

  function createState(keyword) {
    return { keyword: keyword, cards: [], blocked: 0, ignored: 0, seq: 0 };
  }

  // Resultado: {type: 'ignored'|'duplicate'|'created', card?}
  function comment(state, user, text) {
    if (!containsKeyword(text, state.keyword)) {
      state.ignored += 1;
      return { type: 'ignored' };
    }
    var existing = state.cards.find(function (c) { return c.user === user; });
    if (existing) {
      state.blocked += 1;
      return { type: 'duplicate', card: existing };
    }
    state.seq += 1;
    var card = { id: 'c' + state.seq, user: user, text: text, stage: 'comentou', followed: false, tries: 0, order: state.seq };
    state.cards.push(card);
    return { type: 'created', card: card };
  }

  // Ações: send (comentou->dm), tap (dm->espera), follow (marca que seguiu), check (espera->liberado se seguiu)
  function act(state, id, action) {
    var card = state.cards.find(function (c) { return c.id === id; });
    if (!card) return { type: 'missing' };
    state.seq += 1;
    if (action === 'send' && card.stage === 'comentou') { card.stage = 'dm'; card.order = state.seq; return { type: 'moved', card: card }; }
    if (action === 'tap' && card.stage === 'dm') { card.stage = 'espera'; card.order = state.seq; return { type: 'moved', card: card }; }
    if (action === 'follow' && card.stage === 'espera') { card.followed = true; return { type: 'followed', card: card }; }
    if (action === 'check' && card.stage === 'espera') {
      if (card.followed) { card.stage = 'liberado'; card.order = state.seq; return { type: 'moved', card: card }; }
      card.tries += 1;
      return { type: 'not-following', card: card };
    }
    return { type: 'invalid' };
  }

  function matchesFilter(card, filter) {
    var q = normalize(filter.query || '').trim();
    if (filter.stage && filter.stage !== 'todos' && card.stage !== filter.stage) return false;
    return q === '' || normalize(card.user + ' ' + card.text).indexOf(q) !== -1;
  }

  // Totais sempre sobre todos os cartões; "shown" depende do filtro.
  function totals(state, filter) {
    var by = { comentou: 0, dm: 0, espera: 0, liberado: 0 };
    var shownBy = { comentou: 0, dm: 0, espera: 0, liberado: 0 };
    var f = filter || {};
    state.cards.forEach(function (c) {
      by[c.stage] += 1;
      if (matchesFilter(c, f)) shownBy[c.stage] += 1;
    });
    var total = state.cards.length;
    var shown = STAGES.reduce(function (n, s) { return n + shownBy[s]; }, 0);
    return {
      total: total,
      dms: by.dm + by.espera + by.liberado, // DMs já enviadas, inclusive as que avançaram
      espera: by.espera,
      liberado: by.liberado,
      by: by,
      shownBy: shownBy,
      shown: shown,
      blocked: state.blocked,
      ok: total === by.comentou + by.dm + by.espera + by.liberado && shown <= total
    };
  }

  var api = { STAGES: STAGES, normalize: normalize, containsKeyword: containsKeyword, createState: createState, comment: comment, act: act, matchesFilter: matchesFilter, totals: totals };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.GKLogic = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
