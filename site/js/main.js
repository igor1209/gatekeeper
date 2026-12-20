(() => {
  'use strict';
  window.__gk = 1; // avisa o script inline que o JS carregou; sem isso a classe .js cai e o conteúdo fica visível
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const mq = matchMedia('(prefers-reduced-motion: reduce)');
  const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
  let reduced = mq.matches;

  /* revelar ao rolar */
  const rev = $$('[data-reveal]');
  if ('IntersectionObserver' in window && !reduced) {
    const io = new IntersectionObserver((es) => es.forEach((e) => {
      if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); }
    }), { threshold: 0.12, rootMargin: '0px 0px -6% 0px' });
    rev.forEach((el) => io.observe(el));
  } else rev.forEach((el) => el.classList.add('in'));

  /* palavras da frase acendem com a rolagem */
  const st = $('#statement');
  const words = [];
  if (st) {
    st.innerHTML = st.textContent.trim().split(/\s+/).map((w) => `<span class="w">${w}</span>`).join(' ');
    words.push(...$$('.w', st));
  }

  /* cena presa à rolagem */
  const scene = $('#fluxo');
  const steps = $$('.step', scene);
  const msgs = $$('.msg', scene);
  let pinned = false, cur = 0;
  const showStep = (n) => {
    if (n === cur) return;
    cur = n;
    msgs.forEach((m) => m.classList.toggle('on', +m.dataset.s <= n));
    steps.forEach((s) => {
      const on = +s.dataset.step === n;
      s.classList.toggle('is-active', on);
      const b = $('.step-btn', s);
      if (b) on ? b.setAttribute('aria-current', 'step') : b.removeAttribute('aria-current');
    });
  };
  const buttons = () => {
    steps.forEach((s) => {
      const h = $('h3', s);
      if (pinned && !$('.step-btn', h)) {
        const b = document.createElement('button');
        b.type = 'button'; b.className = 'step-btn'; b.textContent = h.textContent;
        b.addEventListener('click', () => {
          const n = +s.dataset.step;
          const top = scene.getBoundingClientRect().top + scrollY;
          const range = scene.offsetHeight - innerHeight;
          scrollTo({ top: top + ((n - 0.5) / steps.length) * range, behavior: reduced ? 'auto' : 'smooth' });
        });
        h.textContent = ''; h.append(b);
      } else if (!pinned && $('.step-btn', h)) h.textContent = $('.step-btn', h).textContent;
    });
  };
  const setPinned = () => {
    pinned = !reduced;
    scene.classList.toggle('is-pinned', pinned);
    buttons();
    cur = 0;
    if (pinned) showStep(1);
    else { msgs.forEach((m) => m.classList.add('on')); steps.forEach((s) => s.classList.remove('is-active')); }
  };
  setPinned();

  /* barra de progresso e loop de rolagem */
  const bar = $('.progress');
  let tick = false;
  const frame = () => {
    tick = false;
    const h = document.documentElement;
    bar.style.setProperty('--sp', clamp(scrollY / (h.scrollHeight - innerHeight || 1)).toFixed(4));
    if (pinned) {
      const r = scene.getBoundingClientRect();
      const range = r.height - innerHeight;
      const p = clamp(-r.top / range);
      scene.style.setProperty('--p', p.toFixed(4));
      showStep(clamp(Math.floor(p * steps.length) + 1, 1, steps.length));
    }
    if (words.length && !reduced) {
      const r = st.getBoundingClientRect();
      const p = clamp((innerHeight * 0.85 - r.top) / (r.height + innerHeight * 0.35));
      const n = Math.round(p * words.length);
      words.forEach((w, i) => w.classList.toggle('on', i < n));
    }
  };
  const req = () => { if (!tick) { tick = true; requestAnimationFrame(frame); } };
  addEventListener('scroll', req, { passive: true });
  addEventListener('resize', req);
  mq.addEventListener('change', () => { reduced = mq.matches; setPinned(); frame(); });
  frame();

  /* guarda: cancela e olhos */
  const face = $('#face'), hint = $('#face-hint');
  if (face) {
    const head = $('.face__head', face);
    const msgs = ['Toque no guarda: ele não deixa passar.', 'Só passa quem segue. De novo?', 'Ele continua de cara fechada.'];
    let n = 0;
    face.addEventListener('click', () => {
      hint.textContent = msgs[++n % msgs.length];
      face.setAttribute('aria-pressed', n % 2 === 1);
      if (reduced) return;
      face.classList.remove('is-no'); void face.offsetWidth; face.classList.add('is-no');
    });
    if (matchMedia('(pointer:fine)').matches) {
      addEventListener('pointermove', (e) => {
        if (reduced) return;
        const r = face.getBoundingClientRect();
        const dx = clamp((e.clientX - (r.left + r.width / 2)) / innerWidth, -1, 1);
        const dy = clamp((e.clientY - (r.top + r.height / 2)) / innerHeight, -1, 1);
        head.style.transform = `translate(${(dx * 5).toFixed(1)}px,${(dy * 3).toFixed(1)}px) rotate(${(dx * 5).toFixed(1)}deg)`;
      }, { passive: true });
    }
  }

  /* botões levemente atraídos pelo ponteiro */
  if (matchMedia('(pointer:fine)').matches) {
    $$('.btn').forEach((b) => {
      b.addEventListener('pointermove', (e) => {
        if (reduced) return;
        const r = b.getBoundingClientRect();
        b.style.setProperty('--mx', ((e.clientX - r.left - r.width / 2) * 0.08).toFixed(1) + 'px');
        b.style.setProperty('--my', ((e.clientY - r.top - r.height / 2) * 0.16).toFixed(1) + 'px');
      });
      b.addEventListener('pointerleave', () => { b.style.setProperty('--mx', '0px'); b.style.setProperty('--my', '0px'); });
    });
  }

  /* palavra-chave */
  const norm = (t) => t.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase();
  const kin = $('#kw-in'), knorm = $('#kw-norm'), kout = $('#kw-out');
  const kw = () => {
    const n = norm(kin.value);
    const ok = n.includes('guia');
    knorm.textContent = n || '(vazio)';
    kout.dataset.ok = ok ? '1' : '0';
    kout.innerHTML = ok ? '<span>O bot responde o comentário e manda a DM.</span>' : '<span>Não contém a palavra-chave. O bot ignora.</span>';
  };
  kin.addEventListener('input', kw);
  $$('.chip').forEach((c) => c.addEventListener('click', () => { kin.value = c.dataset.v; kw(); kin.focus(); }));
  kw();

  /* follow */
  const segs = $$('.seg__b');
  segs.forEach((b) => b.addEventListener('click', () => {
    segs.forEach((o) => o.setAttribute('aria-pressed', o === b));
    const yes = b.dataset.f === 'yes';
    $('#dm-yes').hidden = !yes;
    $('#dm-no').hidden = yes;
  }));

  /* hash (HMAC-SHA256 com chave aleatória desta página) */
  const hin = $('#h-in'), hout = $('#h-out');
  const hex = (buf) => [...new Uint8Array(buf)].map((x) => x.toString(16).padStart(2, '0')).join('');
  if (window.crypto && crypto.subtle) {
    const keyP = crypto.subtle.importKey('raw', crypto.getRandomValues(new Uint8Array(32)), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
    let n = 0;
    const calc = async () => {
      const my = ++n;
      const key = await keyP;
      const sig = await crypto.subtle.sign('HMAC', key, new TextEncoder().encode(hin.value));
      if (my === n) hout.textContent = hex(sig).slice(0, 32) + '…';
    };
    hin.addEventListener('input', calc);
    calc();
  } else hout.textContent = 'Seu navegador não oferece a API de criptografia nesta página.';

  /* retenção */
  const ret = $('#ret'), rv = $('#ret-v'), rb = $('.ret'), ro = $('#ret-out');
  const rt = () => {
    const d = +ret.value, gone = d >= 90;
    rv.textContent = d;
    rb.style.setProperty('--rp', (d / 120).toFixed(3));
    rb.classList.toggle('gone', gone);
    ro.textContent = gone ? `Com ${d} dias o registro já foi apagado.` : `Com ${d} dias o registro ainda existe. Faltam ${90 - d} para ser apagado.`;
  };
  ret.addEventListener('input', rt);
  rt();
})();
