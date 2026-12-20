/* Gatekeeper: página de apresentação. Tudo roda no navegador, com dados fictícios.
   As regras vêm de demo/logic.js (as mesmas do bot: palavra sem acento nem caixa, 1 DM por pessoa por post,
   follow checado só no toque do botão). */
(function () {
  'use strict';
  var L = window.GKLogic;
  if (!L) return;

  var KEY = 'skills', ME = '@voce', ACC = 'sua_conta';
  var reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  var STAGE_NAME = { comentou: 'Comentou', dm: 'DM enviada', espera: 'Aguardando follow', liberado: 'Liberado' };
  var GATE = 'Opa! Vi seu comentário 👀\n\nToque no botão abaixo que eu libero o material pra você.';
  var FOLLOW = 'Falta só uma coisa 👀\nPara liberar o material, segue @' + ACC + ' no Instagram.\n\nDepois toque em "Já estou seguindo" no botão abaixo que eu libero na hora.';
  var NOT_YET = 'Ainda não vi o follow por aqui 👀\nSegue @' + ACC + ' e toque em "Já estou seguindo" de novo.';
  var LINKS = 'Tá na mão! Aqui está o guia ⬇️\n\n➡️ Guia\nexemplo.com/guia\n\n➡️ Checklist\nexemplo.com/checklist';

  function $(s, r) { return (r || document).querySelector(s); }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function paragraphs(box, text) {
    text.split('\n\n').forEach(function (block) {
      var p = el('p');
      block.split('\n').forEach(function (line, i) {
        if (i) p.appendChild(document.createElement('br'));
        p.appendChild(document.createTextNode(line));
      });
      box.appendChild(p);
    });
    return box;
  }

  /* ---------- palavra-chave ---------- */
  var kw = $('#kw'), kwList = $('#kw-list');
  var SAMPLES = ['SKILLS', 'Skílls!!', 'quero as skills', 'Me manda as SKILLS pfv', 'skill', 'ski lls'];
  function renderKw() {
    kwList.textContent = '';
    SAMPLES.forEach(function (s) {
      var ok = L.containsKeyword(s, kw.value);
      var li = el('li'), left = el('div');
      left.appendChild(el('b', '', s));
      left.appendChild(el('small', '', 'o bot lê: ' + L.normalize(s)));
      li.appendChild(left);
      li.appendChild(el('span', 'tag' + (ok ? ' tag--yes' : ''), ok ? 'recebe a DM' : 'ignorado'));
      kwList.appendChild(li);
    });
  }
  if (kw && kwList) { kw.addEventListener('input', renderKw); renderKw(); }

  /* ---------- conversa e painel ---------- */
  var thread = $('#thread'), composer = $('#composer'), input = $('#c-text');
  var statsBox = $('#stats'), board = $('#board'), foot = $('#win-foot');
  var radios = document.querySelectorAll('input[name="segue"]'), peek = $('#peek');
  function mood(m) { peek.removeAttribute('data-mood'); void peek.getBoundingClientRect(); if (m) peek.setAttribute('data-mood', m); }
  var state, meCard, follows = false, busy = false, timers = [], lastStage = {};

  function later(fn, ms) { if (reduce) fn(); else timers.push(setTimeout(fn, ms)); }
  function say(node) { thread.appendChild(node); thread.scrollTop = thread.scrollHeight; return node; }
  function note(text) { return el('p', 'note', text); }
  function bubble(text) { return paragraphs(el('div', 'bubble bubble--bot'), text); }
  function buttons(list) {
    var box = el('div', 'btns');
    list.forEach(function (it) {
      var b = el('button', 'btn-msg', it.label);
      b.type = 'button';
      b.dataset.act = it.act;
      box.appendChild(b);
    });
    return box;
  }
  function typing(then) {
    var t = el('div', 'typing');
    t.setAttribute('aria-hidden', 'true');
    for (var i = 0; i < 3; i++) t.appendChild(document.createElement('i'));
    say(t);
    later(function () { t.remove(); then(); }, 750);
  }
  function lock(box) { box.querySelectorAll('button').forEach(function (b) { b.disabled = true; }); }

  function seed() {
    var m = L.comment(state, '@maria.exemplo', 'quero as skills').card;
    ['send', 'tap', 'follow', 'check'].forEach(function (a) { L.act(state, m.id, a); });
    var j = L.comment(state, '@joao.demo', 'SKILLS').card;
    ['send', 'tap'].forEach(function (a) { L.act(state, j.id, a); });
    var n = L.comment(state, '@ana.teste', 'skills!').card;
    L.act(state, n.id, 'send');
  }

  function reset() {
    timers.forEach(clearTimeout);
    timers = []; busy = false; meCard = null; lastStage = {}; mood('');
    state = L.createState(KEY);
    seed();
    thread.textContent = '';
    input.value = KEY;
    post(KEY, true);  // começa com o comentário feito e o botão esperando o toque
  }

  function renderPanel() {
    var T = L.totals(state);
    statsBox.textContent = '';
    [['Comentários', T.total], ['DMs enviadas', T.dms], ['Aguardando follow', T.espera], ['Liberados', T.liberado]].forEach(function (s) {
      var d = el('div', 'stat');
      d.appendChild(el('span', '', s[0]));
      d.appendChild(el('b', '', String(s[1])));
      statsBox.appendChild(d);
    });
    board.textContent = '';
    L.STAGES.forEach(function (stage) {
      var col = el('section', 'col'), h = el('h4');
      h.appendChild(el('span', '', STAGE_NAME[stage]));
      h.appendChild(el('b', '', String(T.by[stage])));
      col.appendChild(h);
      var cards = state.cards.filter(function (c) { return c.stage === stage; }).sort(function (a, b) { return a.order - b.order; });
      if (!cards.length) col.appendChild(el('p', 'col__empty', 'Ninguém aqui.'));
      cards.forEach(function (c) {
        var mine = c.user === ME;
        var card = el('div', 'card' + (mine ? ' card--me' : '') + (lastStage[c.id] !== stage ? ' is-new' : ''));
        card.appendChild(el('b', '', c.user + (mine ? ' (você)' : '')));
        var detail = stage === 'comentou' ? 'comentou “' + c.text + '”' : stage === 'dm' ? 'DM enviada, sem toque' :
          stage === 'espera' ? (c.tries ? 'tentou ' + c.tries + ' vez' + (c.tries > 1 ? 'es' : '') + ' sem seguir' : 'tocou, falta seguir') : 'material entregue';
        card.appendChild(el('small', '', detail));
        col.appendChild(card);
        lastStage[c.id] = stage;
      });
      board.appendChild(col);
    });
    foot.textContent = (T.ok ? 'A soma das colunas confere com o total.' : 'A soma das colunas não confere.') + ' ' +
      T.blocked + (T.blocked === 1 ? ' DM bloqueada' : ' DMs bloqueadas') + ' pela trava de duplicidade.';
  }

  function askFollow() {
    typing(function () {
      mood('no');
      say(bubble(FOLLOW));
      say(buttons([{ label: '➡️ Já estou seguindo', act: 'check' }, { label: '➡️ Seguir @' + ACC, act: 'open' }]));
      busy = false; renderPanel();
    });
  }
  function deliver() {
    L.act(state, meCard.id, 'follow');
    L.act(state, meCard.id, 'check');
    renderPanel();
    typing(function () {
      mood('yes');
      say(bubble(LINKS));
      say(note('Material entregue. O bot não manda de novo.'));
      busy = false; renderPanel();
    });
  }

  function post(text, instant) {
    var r = L.comment(state, ME, text);
    if (r.type === 'ignored') {
      say(note('Sem “' + KEY + '” no comentário, o bot não responde. O comentário fica só no post.'));
    } else if (r.type === 'duplicate') {
      say(note('Trava de duplicidade: esta pessoa já recebeu a DM neste post. A segunda DM foi bloqueada.'));
    } else {
      meCard = r.card; busy = true;
      say(note('No post'));
      var pub = el('div', 'pub');
      pub.appendChild(el('p', '', 'você: ' + text));
      pub.appendChild(el('p', '', ACC + ': Te mandei na DM ✅'));
      say(pub);
      var dm = function () {
        L.act(state, meCard.id, 'send');
        say(note('Na DM. Toque no botão para continuar.'));
        say(bubble(GATE));
        say(buttons([{ label: '➡️ CLICA AQUI ⬅️', act: 'tap' }]));
        busy = false; renderPanel();
      };
      if (instant) dm(); else later(function () { typing(dm); }, 450);
    }
    renderPanel();
  }

  composer.addEventListener('submit', function (e) {
    e.preventDefault();
    var text = input.value.trim();
    if (text && !busy) post(text, false);
  });

  thread.addEventListener('click', function (e) {
    var b = e.target.closest('button[data-act]');
    if (!b || b.disabled || !meCard || busy) return;
    var act = b.dataset.act, group = b.parentNode;
    if (act === 'tap') {
      lock(group); busy = true;
      L.act(state, meCard.id, 'tap');
      say(note('Você tocou no botão. O bot confere se segue @' + ACC + '.'));
      renderPanel();
      if (follows) deliver(); else askFollow();
    } else if (act === 'open') {
      b.disabled = true;
      follows = true;
      radios.forEach(function (r) { r.checked = r.value === 'sim'; });
      say(note('Você seguiu @' + ACC + '. Agora toque em “Já estou seguindo”.'));
    } else if (act === 'check') {
      lock(group); busy = true;
      if (follows) { deliver(); return; }
      L.act(state, meCard.id, 'check');
      renderPanel();
      typing(function () {
        mood('no');
        say(bubble(NOT_YET));
        say(buttons([{ label: '➡️ Já estou seguindo', act: 'check' }, { label: '➡️ Seguir @' + ACC, act: 'open' }]));
        busy = false; renderPanel();
      });
    }
  });

  radios.forEach(function (r) {
    r.addEventListener('change', function () { follows = r.checked && r.value === 'sim' ? true : (r.checked ? false : follows); });
  });
  $('#recomecar').addEventListener('click', function () {
    follows = false;
    radios.forEach(function (r) { r.checked = r.value === 'nao'; });
    reset();
  });
  reset();

  /* ---------- o guarda ---------- */
  var guard = $('#guarda-btn'), guardMsg = $('#guarda-msg'), n = 0;
  var SAYS = ['Toque no guarda: ele não deixa passar.', 'Não.', 'Ainda não segue.', 'Segue primeiro.', 'Hoje não.'];
  guard.addEventListener('click', function () {
    n = (n + 1) % SAYS.length;
    guardMsg.textContent = SAYS[n];
    guard.classList.remove('is-no');
    void guard.offsetWidth;
    guard.classList.add('is-no');
  });

  /* ---------- índice lateral ---------- */
  var links = document.querySelectorAll('.index a');
  if ('IntersectionObserver' in window && links.length) {
    var byId = {};
    links.forEach(function (a) { byId[a.getAttribute('href').slice(1)] = a; });
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        if (!en.isIntersecting) return;
        links.forEach(function (a) { a.removeAttribute('aria-current'); });
        var a = byId[en.target.id];
        if (a) a.setAttribute('aria-current', 'true');
      });
    }, { rootMargin: '-45% 0px -50% 0px' });
    Object.keys(byId).forEach(function (id) { var s = document.getElementById(id); if (s) io.observe(s); });
  }
})();
