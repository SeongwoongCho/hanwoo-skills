// 장면 코드의 모양을 보여 주는 최소 예제(장면 3개). 실제 편은 8~11개다.
// 컴포지터는 이 파일의 init(THREE, renderer, tl) 을 부르고, 돌려받은 update(t, i, local) 을
// 프레임마다 부른다. local 은 그 장면 안에서의 0~1 진행도다.
import { stage, S, g_, txt, clamp, eo, sm, pr, lerp } from '../runtime/stage.js';
import { character } from '../runtime/character.js';
import { doc, certificate, building, envelope, arrow, question, crumbs, C } from '../runtime/parts.js';

export async function init(THREE, renderer, tl) {
  const st = stage(tl, { chip: ['서양 고문서 복원에', ['왜 ', '한국 종이', '를 쓸까?']] });
  const L = {}, A = {};                       // L[ev] = 장면 그룹, A[ev] = 움직이는 조각

  { // 1 intro — 캐릭터가 낡은 문서를 본다. 가장자리가 바스러진다.
    const p = st.layer(L, 'intro');
    const d = g_(p, { transform: 'translate(360 400)' });
    doc(d, { w: 300, h: 420, lines: 4 });
    A.intro = { crumbs: crumbs(d, { n: 5, x0: -120, y: 214 }),
                host: character(p, { x: 760, y: 400, s: 0.8, body: 'sheet' }) };
  }
  { // 2 ask — 캐릭터가 물음표를 든다.
    const p = st.layer(L, 'ask');
    character(p, { x: 480, y: 420, armR: [250, 10] });
    A.ask = { q: g_(p, { transform: 'translate(740 420)' }) };
    question(A.ask.q);
  }
  { // 3 cert — 연구소에서 인증서 두 장이 펼쳐진다.
    const p = st.layer(L, 'cert');
    building(g_(p, { transform: 'translate(540 260) scale(0.6)' }), { label: '' });
    A.cert = { sheets: [-1, 1].map((dir) => {
      const g = g_(p, { 'data-dir': dir });
      certificate(g, { title: '복원용' });
      return g;
    }) };
  }

  // 움직임은 장면 앞 st.MOVE(78%) 동안만. 뒤 22%는 완전히 멈춘다.
  function anim(ev, local) {
    const p = eo(clamp(local / st.MOVE));
    const q = sm(clamp(local / st.MOVE));
    if (ev === 'intro') {
      A.intro.crumbs.forEach((c, k) => c.setAttribute('cy', (214 + 30 * q * (1 + k * 0.3)).toFixed(1)));
      A.intro.host.setAttribute('opacity', p.toFixed(3));
    } else if (ev === 'ask') {
      const s = lerp(0.2, 1, eo(clamp(local / 0.35)));
      A.ask.q.setAttribute('transform', `translate(740 ${420 - 16 * Math.sin(q * Math.PI)}) scale(${s.toFixed(3)})`);
    } else if (ev === 'cert') {
      A.cert.sheets.forEach((el, k) => {
        const dir = +el.getAttribute('data-dir');
        const a = eo(pr(local, k * 0.16 * st.MOVE, k * 0.16 * st.MOVE + 0.42 * st.MOVE));
        el.setAttribute('transform', `translate(${540 + dir * 180 * a} 560) rotate(${dir * 7 * a})`);
        el.setAttribute('opacity', a.toFixed(3));
      });
    }
  }

  return st.mount(L, anim);
}
