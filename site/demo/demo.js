/* Simulador do painel do Gatekeeper. Tudo local e fictício: nenhuma rede, nenhum armazenamento. */
(function () {
  'use strict';
  var L = window.GKLogic;
  var root = document.documentElement;
  root.classList.add('js');

  var KEYWORD = 'guia';
  var ACCOUNT = '@sua_conta';
  var STAGE_NAME = { comentou: 'Comentou', dm: 'DM enviada', espera: 'Aguardando follow', liberado: 'Liberado' };
  var PROFILES = ['maria.exemplo', 'carlos.demo', 'leo.exemplo', 'rafa.amostra', 'lia.demo', 'theo.ficticio', 'ana.amostra', 'joao.teste',
    'bia.ficticia', 'duda.teste', 'caio.exemplo', 'nina.demo', 'davi.teste', 'vera.amostra', 'gui.ficticio', 'lara.exemplo'];
  var COMMENTS = ['guia', 'GUIA!', 'quero o guia', 'Guía por favor'];

  var mq = window.matchMedia('(prefers-reduced-motion: reduce)');
  var reduced = function () { return mq.matches; };
  var $ = function (s) { return document.querySelector(s); };

  var state = L.createState(KEYWORD);
  var filter = { query: '', stage: 'todos' };
  var els = new Map();
  var keys = new Map();
  var timers = [];
  var rover = null;
  var logN = 0;
  var pick = 0;

  var board = $('#board'), form = $('#form'), texto = $('#texto'), erro = $('#erro-texto');
  var busca = $('#busca'), estados = $('#estados'), logEl = $('#log'), lockEl = $('#lock');
  var outs = { total: $('#n-total'), dms: $('#n-dms'), espera: $('#n-espera'), liberado: $('#n-lib') };
  Object.keys(outs).forEach(function (k) { outs[k].setAttribute('aria-live', 'off'); });

  /* ---------- números que contam ---------- */
  function setNum(out, value) {
    var from = parseInt(out.textContent, 10) || 0;
    if (out._raf) cancelAnimationFrame(out._raf);
    if (from === value) { out.textContent = value; return; }
    var box = out.closest('.stat');
    box.classList.remove('bump'); void box.offsetWidth; if (!reduced()) box.classList.add('bump');
    if (reduced()) { out.textContent = value; return; }
    var t0 = performance.now(), dur = 520;
    (function tick(now) {
      var p = Math.min(1, (now - t0) / dur), e = 1 - Math.pow(1 - p, 3);
      out.textContent = Math.round(from + (value - from) * e);
      if (p < 1) out._raf = requestAnimationFrame(tick); else out.textContent = value;
    })(t0);
  }

  /* ---------- cartões ---------- */
  function mk(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function button(label, act, solid) {
    var b = mk('button', 'btn sm' + (solid ? ' solid' : ''), label);
    b.type = 'button'; b.dataset.act = act; b.tabIndex = -1;
    return b;
  }
  function fill(el, c) {
    el.textContent = '';
    el.dataset.stage = c.stage;
    var who = mk('div', 'who', c.user), sub = mk('div', 'sub'), row = mk('div', 'row');
    if (c.stage === 'comentou') {
      sub.textContent = '“' + c.text + '”';
      row.appendChild(mk('span', 'pill', 'Reservado'));
    } else if (c.stage === 'dm') {
      sub.textContent = 'Botão enviado';
      row.appendChild(mk('span', 'pill', 'Aguardando clique'));
      row.appendChild(button('Tocar no botão', 'tap', true));
    } else if (c.stage === 'espera') {
      sub.textContent = c.tries ? 'Ainda não segue ' + ACCOUNT + '. Toque em Seguir primeiro.' : (c.followed ? 'Seguiu ' + ACCOUNT + ' (simulado)' : 'Não segue ' + ACCOUNT);
      if (c.tries && !c.followed) sub.classList.add('warn');
      row.appendChild(button('Seguir', 'follow', false));
      row.appendChild(button('Já sigo', 'check', true));
    } else {
      sub.textContent = 'Guia + checklist';
      var p = mk('span', 'pill on', 'Entregue'); row.appendChild(p);
    }
    el.append(who, sub, row);
    el.setAttribute('aria-label', c.user + ', ' + STAGE_NAME[c.stage]);
  }
  function ensure(c) {
    var el = els.get(c.id);
    if (!el) {
      el = mk('li', 'card'); el.dataset.id = c.id; el.tabIndex = -1;
      els.set(c.id, el);
    }
    var key = c.stage + '|' + c.followed + '|' + c.tries;
    if (keys.get(c.id) !== key) { fill(el, c); keys.set(c.id, key); }
    return el;
  }

  /* ---------- render com FLIP ---------- */
  function render() {
    var active = document.activeElement;
    var focusEl = active && active.closest ? active.closest('.card') : null;
    var focusId = focusEl && board.contains(focusEl) ? focusEl.dataset.id : null;

    var first = new Map();
    els.forEach(function (el, id) { if (el.isConnected && !el.hidden) first.set(id, el.getBoundingClientRect()); });

    var sorted = state.cards.slice().sort(function (a, b) { return b.order - a.order; });
    sorted.forEach(function (c) {
      var el = ensure(c);
      var vis = L.matchesFilter(c, filter);
      el.hidden = !vis;
      board.querySelector('[data-list="' + c.stage + '"]').appendChild(el);
    });
    els.forEach(function (el, id) { if (!state.cards.some(function (c) { return c.id === id; })) { el.remove(); els.delete(id); keys.delete(id); } });

    var t = L.totals(state, filter);
    L.STAGES.forEach(function (s) {
      var n = t.by[s], sh = t.shownBy[s];
      $('#c-' + s).textContent = sh === n ? n : sh + ' de ' + n;
      var empty = board.querySelector('[data-empty="' + s + '"]');
      empty.hidden = sh > 0;
      if (sh === 0 && n > 0) empty.textContent = 'Escondido pelo filtro.';
      else empty.textContent = { comentou: 'Nenhum comentário ainda.', dm: 'Nenhuma DM aguardando toque.', espera: 'Ninguém esperando o follow.', liberado: 'Nada liberado ainda.' }[s];
    });
    setNum(outs.total, t.total); setNum(outs.dms, t.dms); setNum(outs.espera, t.espera); setNum(outs.liberado, t.liberado);
    $('#n-block').textContent = t.blocked;
    var recon = $('#recon');
    if (t.ok) {
      recon.className = 'recon';
      recon.textContent = 'Conferência: ' + t.total + ' = ' + t.by.comentou + ' Comentou + ' + t.by.dm + ' DM enviada + ' + t.by.espera + ' Aguardando + ' + t.by.liberado + ' Liberado. DMs enviadas: ' + t.dms + '. Mostrando ' + t.shown + ' de ' + t.total + '. Duplicados bloqueados (' + t.blocked + ') não entram na conta.';
    } else {
      recon.className = 'recon bad';
      recon.textContent = 'Os totais não conferem. Clique em Reiniciar para recomeçar.';
    }
    $('#nores').hidden = !(t.total > 0 && t.shown === 0);

    // FLIP
    if (!reduced()) {
      els.forEach(function (el, id) {
        if (el.hidden || !el.animate) return;
        var a = first.get(id), b = el.getBoundingClientRect();
        if (!a) {
          el.animate([{ opacity: 0, transform: 'translateY(-10px) scale(.96)' }, { opacity: 1, transform: 'none' }], { duration: 420, easing: 'cubic-bezier(.22,1,.36,1)' });
        } else if (Math.abs(a.left - b.left) > 1 || Math.abs(a.top - b.top) > 1) {
          el.animate([{ transform: 'translate(' + (a.left - b.left) + 'px,' + (a.top - b.top) + 'px)' }, { transform: 'none' }], { duration: 560, easing: 'cubic-bezier(.22,1,.36,1)' });
        }
      });
    }

    // foco: um cartão com tabindex 0, botões só nele
    var visible = visibleCards();
    if (!visible.length) rover = null;
    else if (!visible.some(function (e) { return e.dataset.id === rover; })) rover = visible[0].dataset.id;
    syncRover();
    if (focusId) {
      var target = els.get(focusId);
      if (!target || target.hidden) target = visible[0];
      if (target) { rover = target.dataset.id; syncRover(); target.focus({ preventScroll: true }); }
      else $('#simular').focus();
    }
  }

  function visibleCards() {
    var out = [];
    L.STAGES.forEach(function (s) {
      board.querySelectorAll('[data-list="' + s + '"] .card:not([hidden])').forEach(function (e) { out.push(e); });
    });
    return out;
  }
  function syncRover() {
    els.forEach(function (el, id) {
      el.tabIndex = id === rover && !el.hidden ? 0 : -1;
      el.querySelectorAll('button').forEach(function (b) { b.tabIndex = id === rover ? 0 : -1; });
    });
  }
  function flash(id) {
    var el = els.get(id);
    if (!el || reduced()) return;
    el.classList.add('flash');
    setTimeout(function () { el.classList.remove('flash'); }, 700);
  }

  /* ---------- registro ---------- */
  function log(text) {
    logN += 1;
    var none = logEl.querySelector('.none'); if (none) none.remove();
    var li = mk('li', 'first', text); li.dataset.n = logN;
    Array.prototype.forEach.call(logEl.children, function (c) { c.classList.remove('first'); });
    logEl.prepend(li);
    while (logEl.children.length > 6) logEl.lastChild.remove();
  }
  function logEmpty() {
    logEl.textContent = ''; logN = 0;
    var li = mk('li', 'none', 'Nada aconteceu ainda. Simule um comentário.'); logEl.appendChild(li);
  }

  /* ---------- ações ---------- */
  function msg(text, bad) {
    erro.hidden = !text; erro.textContent = text || '';
    texto.setAttribute('aria-invalid', bad ? 'true' : 'false');
  }
  function later(fn, ms) {
    var s = state;
    if (reduced()) { fn(); return; }
    timers.push(setTimeout(function () { if (s === state) fn(); }, ms));
  }
  function sendDm(id) {
    var r = L.act(state, id, 'send');
    if (r.type !== 'moved') return;
    log('DM com botão enviada para ' + r.card.user + '. Falta ela tocar no botão.');
    render(); flash(id);
  }
  function nextProfile() {
    for (var i = 0; i < PROFILES.length; i++) {
      var u = '@' + PROFILES[(pick + i) % PROFILES.length];
      if (!state.cards.some(function (c) { return c.user === u; })) { pick = (pick + i + 1) % PROFILES.length; return u; }
    }
    return null;
  }
  function duplicateHit(card) {
    lockEl.classList.remove('hit'); void lockEl.offsetWidth; lockEl.classList.add('hit');
    flash(card.id);
    log(card.user + ' comentou de novo: bloqueado, nenhuma segunda DM.');
  }
  function doComment(user, text) {
    var r = L.comment(state, user, text);
    if (r.type === 'ignored') {
      msg('Sem a palavra “' + KEYWORD + '” o bot ignora o comentário. Nenhum cartão criado.', false);
      log(user + ' comentou sem a palavra-chave: ignorado.');
      return;
    }
    msg('');
    if (r.type === 'duplicate') { render(); duplicateHit(r.card); return; }
    log(user + ' comentou “' + text + '”. Reservado, 1 por pessoa.');
    render();
    var id = r.card.id;
    later(function () { sendDm(id); }, 1100);
  }
  function simulate() {
    var text = texto.value.trim();
    if (!text) { msg('Escreva um comentário para simular.', true); texto.focus(); return; }
    var user = nextProfile();
    if (!user) { msg('Acabaram os perfis fictícios. Clique em Reiniciar.', true); return; }
    // texto padrão varia a cada clique para mostrar a tolerância a caixa e acento
    doComment(user, text);
    if (texto.value === KEYWORD || COMMENTS.indexOf(texto.value) !== -1) texto.value = COMMENTS[(state.seq + pick) % COMMENTS.length];
  }
  form.addEventListener('submit', function (e) { e.preventDefault(); simulate(); });
  $('#simular').addEventListener('click', simulate);
  $('#repetir').addEventListener('click', function () {
    if (!state.cards.length) { msg('Simule um comentário primeiro para depois repeti-lo.', true); $('#simular').focus(); return; }
    var c = state.cards[Math.floor(Math.random() * state.cards.length)];
    doComment(c.user, texto.value.trim() || KEYWORD);
  });
  $('#reiniciar').addEventListener('click', function () {
    timers.forEach(clearTimeout); timers = [];
    state = L.createState(KEYWORD); pick = 0; rover = null;
    els.forEach(function (el) { el.remove(); }); els.clear(); keys.clear();
    filter = { query: '', stage: 'todos' }; busca.value = ''; texto.value = KEYWORD; msg('');
    syncChips(); render(); logEmpty();
    $('#simular').focus();
  });

  board.addEventListener('click', function (e) {
    var b = e.target.closest('button[data-act]');
    if (!b) return;
    var card = b.closest('.card'), id = card.dataset.id, act = b.dataset.act, u = state.cards.find(function (c) { return c.id === id; }).user;
    var r = L.act(state, id, act);
    if (act === 'tap' && r.type === 'moved') log(u + ' tocou no botão. Não segue ' + ACCOUNT + ': o bot pede o follow.');
    else if (act === 'follow') log(u + ' tocou em Seguir (simulado).');
    else if (act === 'check' && r.type === 'moved') log(u + ' clicou em Já sigo: follow confirmado, material entregue.');
    else if (act === 'check') log(u + ' clicou em Já sigo, mas ainda não segue. Segue em espera.');
    rover = id;
    render(); flash(id);
  });

  /* ---------- teclado no quadro ---------- */
  board.addEventListener('keydown', function (e) {
    var card = e.target.closest('.card');
    if (!card) return;
    if (e.key === 'Enter' && e.target === card) {
      var b = card.querySelector('.btn.solid') || card.querySelector('button');
      if (b) { e.preventDefault(); b.click(); }
      return;
    }
    if (e.target !== card || ['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].indexOf(e.key) === -1) return;
    e.preventDefault();
    var cols = L.STAGES.map(function (s) { return Array.prototype.slice.call(board.querySelectorAll('[data-list="' + s + '"] .card:not([hidden])')); });
    var ci = cols.findIndex(function (c) { return c.indexOf(card) !== -1; }), ri = cols[ci].indexOf(card), next = null;
    if (e.key === 'ArrowDown') next = cols[ci][ri + 1];
    if (e.key === 'ArrowUp') next = cols[ci][ri - 1];
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      var step = e.key === 'ArrowLeft' ? -1 : 1;
      for (var j = ci + step; j >= 0 && j < cols.length; j += step) if (cols[j].length) { next = cols[j][Math.min(ri, cols[j].length - 1)]; break; }
    }
    if (next) { rover = next.dataset.id; syncRover(); next.focus(); }
  });
  board.addEventListener('focusin', function (e) {
    var card = e.target.closest('.card');
    if (card && card.dataset.id !== rover) { rover = card.dataset.id; syncRover(); }
  });

  /* ---------- filtros ---------- */
  busca.addEventListener('input', function () { filter.query = busca.value; render(); });
  function syncChips() {
    estados.querySelectorAll('button').forEach(function (b) {
      var on = b.dataset.stage === filter.stage;
      b.setAttribute('aria-checked', on); b.tabIndex = on ? 0 : -1;
    });
  }
  estados.addEventListener('click', function (e) {
    var b = e.target.closest('button'); if (!b) return;
    filter.stage = b.dataset.stage; syncChips(); render();
  });
  estados.addEventListener('keydown', function (e) {
    var bs = Array.prototype.slice.call(estados.querySelectorAll('button')), i = bs.indexOf(document.activeElement);
    if (i < 0) return;
    var d = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
    if (!d) return;
    e.preventDefault();
    var n = bs[(i + d + bs.length) % bs.length];
    filter.stage = n.dataset.stage; syncChips(); render(); n.focus();
  });
  $('#limpar').addEventListener('click', function () {
    filter = { query: '', stage: 'todos' }; busca.value = ''; syncChips(); render(); busca.focus();
  });
  texto.addEventListener('input', function () { msg(''); });

  /* ---------- polimento: brilho do botão, topo, revelar ao rolar ---------- */
  document.addEventListener('pointermove', function (e) {
    var b = e.target.closest && e.target.closest('.btn.primary');
    if (!b) return;
    var r = b.getBoundingClientRect();
    b.style.setProperty('--x', e.clientX - r.left + 'px'); b.style.setProperty('--y', e.clientY - r.top + 'px');
  });
  var top = $('.top');
  var onScroll = function () { top.classList.toggle('scrolled', window.scrollY > 8); };
  addEventListener('scroll', onScroll, { passive: true }); onScroll();
  var rev = [$('.intro'), $('.window'), $('.disclaimer')];
  rev.forEach(function (n) { n.classList.add('reveal'); });
  if ('IntersectionObserver' in window) {
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (en) { if (en.isIntersecting) { en.target.classList.add('in'); io.unobserve(en.target); } });
    }, { threshold: 0.05 });
    rev.forEach(function (n, i) { n.style.transitionDelay = i === 0 ? '0s' : '.08s'; io.observe(n); });
  } else rev.forEach(function (n) { n.classList.add('in'); });

  syncChips(); logEmpty(); render();
})();
