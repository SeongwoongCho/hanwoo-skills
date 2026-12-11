// 사물궁이형 세로 쇼츠의 화면 틀. 숫자는 전부 레퍼런스 4편에서 잰 값이다(reference/numbers.json).
//
//   import { stage, S, sv, g_, path, rect, circ, txt, clamp, sm, eo, pr, lerp } from './stage.js';
//
//   export async function init(THREE, renderer, tl) {
//     const st = stage(tl, { chip: ['윗줄', ['왼쪽 ', '강조', ' 오른쪽']] });
//     const L = {}, A = {};
//     { const p = st.layer(L, 'intro'); /* 그림을 그린다 */ }
//     function anim(ev, local) { const p = eo(clamp(local / st.MOVE)); /* ... */ }
//     return st.mount(L, anim);
//   }
//
// 결정적이다: (t, i, local)과 타임라인에만 의존한다. 시계도 난수도 쓰지 않는다.

export const S = {
  W: 1080, H: 1920,
  chip: { x: 179, y: 197, w: 723, h: 230, r: 38, bg: '#4A4949', fg: '#fff', hi: '#FFE14D', size: 74 },
  art: { top: 430, h: 830, cx: 540, cy: 415, fitW: 1000, fitH: 820 },
  cap: { size: 88, color: '#1b1b1b', stroke: 11, two: [1369, 1456], one: 1437 },
  bg: ['#F4F5F5', '#F0F1F1', '#DADBDB'],
  ink: '#3C3C3C', line: 9,
  move: 0.78,                 // 장면 앞 78%만 움직이고 뒤 22%는 완전히 멈춘다
  beat: { dur: 0.30, amp: 11 },
  endBeatLead: 1.05,
};

export const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
export const sm = (x) => { x = clamp(x); return x * x * (3 - 2 * x); };
export const eo = (x) => 1 - Math.pow(1 - clamp(x), 3);
export const pr = (t, a, b) => clamp((t - a) / (b - a));
export const lerp = (a, b, k) => a + (b - a) * k;

const NS = 'http://www.w3.org/2000/svg';
export const sv = (n, a = {}, parent) => {
  const e = document.createElementNS(NS, n);
  for (const k in a) if (a[k] !== undefined) e.setAttribute(k, a[k]);
  if (parent) parent.appendChild(e);
  return e;
};
export const g_ = (p, a = {}) => sv('g', a, p);
export const path = (p, d, a = {}) => sv('path', { d, fill: 'none', stroke: S.ink, 'stroke-width': S.line,
  'stroke-linecap': 'round', 'stroke-linejoin': 'round', ...a }, p);
export const rect = (p, x, y, w, h, a = {}) => sv('rect', { x, y, width: w, height: h, fill: '#fff',
  stroke: S.ink, 'stroke-width': S.line, 'stroke-linejoin': 'round', ...a }, p);
export const circ = (p, cx, cy, r, a = {}) => sv('circle', { cx, cy, r, fill: '#fff', stroke: S.ink,
  'stroke-width': S.line, ...a }, p);
export const txt = (p, x, y, s, size = 38, a = {}) => {
  const e = sv('text', { x, y, 'font-size': size, 'text-anchor': 'middle', fill: S.ink, 'font-family': 'Hand', ...a }, p);
  e.textContent = s; return e;
};

// opts.chip   ['윗줄', ['왼쪽 ', '강조', ' 오른쪽']]  — 영상 내내 고정되는 질문 띠
// opts.font   글꼴 파일 URL (기본 /pipeline/compositor/fonts/DoHyeon-Regular.ttf)
// opts.hide   공용 컴포지터에서 숨길 선택자 (기본은 이 파이프라인의 기본 틀)
export function stage(tl, opts = {}) {
  const font = opts.font || '/pipeline/compositor/fonts/DoHyeon-Regular.ttf';
  const hide = opts.hide || '#title, #caption, #hud, #ladder, #gl, #frame';
  const css = document.createElement('style');
  css.textContent = `
    @font-face { font-family: "Hand"; src: url("${font}"); }
    ${hide} { display: none !important; }
    #base { position: absolute !important; left: 0 !important; top: 0 !important;
            width: ${S.W}px !important; height: ${S.H}px !important; background: none !important; }
    html, body, #stage { background: ${S.bg[0]} !important; }
    #sg { position: absolute; left: 0; top: 0; width: ${S.W}px; height: ${S.H}px; overflow: hidden;
          background: linear-gradient(180deg, ${S.bg[0]} 0%, ${S.bg[1]} 45%, ${S.bg[2]} 100%);
          font-family: "Hand", "Noto Sans CJK KR", sans-serif; }
    #sg .chip { position: absolute; left: ${S.chip.x}px; top: ${S.chip.y}px; width: ${S.chip.w}px;
                height: ${S.chip.h}px; border-radius: ${S.chip.r}px; background: ${S.chip.bg};
                display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 6px; }
    #sg .chip div { color: ${S.chip.fg}; font-size: ${S.chip.size}px; line-height: 1;
                    letter-spacing: -.01em; white-space: nowrap; }
    #sg .chip b { color: ${S.chip.hi}; font-weight: inherit; }
    #sg .cap { position: absolute; left: 0; width: ${S.W}px; text-align: center; font-size: ${S.cap.size}px;
               line-height: 1; color: ${S.cap.color}; -webkit-text-stroke: ${S.cap.stroke}px #fff;
               paint-order: stroke fill; white-space: nowrap; }
  `;
  document.head.appendChild(css);

  const root = document.createElement('div');
  root.id = 'sg';
  const c = opts.chip || tl.chipLines || ['', ['', '', '']];
  root.innerHTML = `<div class="chip"><div>${c[0]}</div><div>${c[1][0]}<b>${c[1][1]}</b>${c[1][2]}</div></div>`;
  document.getElementById('stage').appendChild(root);

  const svg = sv('svg', { viewBox: `0 0 ${S.W} ${S.art.h}`, width: S.W, height: S.art.h,
                          style: `position:absolute;left:0;top:${S.art.top}px` }, root);
  const capL1 = document.createElement('div'); capL1.className = 'cap';
  const capL2 = document.createElement('div'); capL2.className = 'cap';
  root.append(capL1, capL2);

  let capKey = null;
  function setCaption(text) {
    if (text === capKey) return;
    capKey = text;
    if (!text) { capL1.style.display = capL2.style.display = 'none'; return; }
    const parts = text.split('<br>');
    if (parts.length === 1) {
      capL1.style.display = 'none';
      capL2.style.display = 'block'; capL2.style.top = `${S.cap.one}px`; capL2.textContent = parts[0];
    } else {
      capL1.style.display = 'block'; capL1.style.top = `${S.cap.two[0]}px`; capL1.textContent = parts[0];
      capL2.style.display = 'block'; capL2.style.top = `${S.cap.two[1]}px`; capL2.textContent = parts[1];
    }
  }

  // 자막은 장면이 아니라 낱말 시각으로 바뀐다(tl.caps). 장면의 caption 은 그 장면의 첫 묶음일 뿐이다.
  const CAPS = (tl.caps || []).slice().sort((a, b) => a.t - b.t);
  // 마지막 자막 뒤가 비면 '끝 화면 유지'가 레퍼런스(0.72~1.33초)보다 길어진다. 끝 앞에 박자를 하나 더 둔다.
  if (tl.duration && CAPS.length && tl.duration - S.endBeatLead > CAPS[CAPS.length - 1].t)
    CAPS.push({ t: tl.duration - S.endBeatLead, text: CAPS[CAPS.length - 1].text });
  let capIdx = -1;
  function capAt(t) {
    let i = capIdx >= 0 && CAPS[capIdx] && CAPS[capIdx].t <= t ? capIdx : 0;
    while (i + 1 < CAPS.length && CAPS[i + 1].t <= t) i++;
    while (i > 0 && CAPS[i].t > t) i--;
    capIdx = i;
    return CAPS.length && CAPS[i].t <= t ? CAPS[i].text : '';
  }
  // 자막 묶음마다 그림이 한 번 '툭' 한다. 레퍼런스는 움직임 시작이 10초에 15~23회인데
  // 장면 애니메이션만으로는 장면 수만큼밖에 안 나온다.
  function beatDy(t) {
    const c = CAPS[capIdx];
    if (!c) return 0;
    const u = (t - c.t) / S.beat.dur;
    return u >= 0 && u <= 1 ? -S.beat.amp * Math.sin(Math.PI * u) : 0;
  }

  return {
    svg, root, S, MOVE: S.move, setCaption, capAt,
    // 장면 하나의 그룹. 보일 것만 켠다.
    layer(L, ev) { return (L[ev] = g_(svg, { style: 'display:none' })); },

    // anim(ev, local) 을 받아 compositor 가 쓰는 { update } 를 만든다.
    // 크기 맞춤은 장면이 지나는 상태 7곳의 **합집합**으로 잰다. 끝 상태만 재면 중간에
    // 멀리 있던 요소가 화면 밖으로 밀려난다.
    mount(L, anim, { debug = false } = {}) {
      const FIT = {};
      for (const ev in L) {
        L[ev].style.display = '';
        let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
        for (const u of [0, 0.15, 0.3, 0.5, 0.7, 0.85, 1]) {
          anim(ev, u);
          const b = L[ev].getBBox();
          if (!b.width && !b.height) continue;
          x0 = Math.min(x0, b.x); y0 = Math.min(y0, b.y);
          x1 = Math.max(x1, b.x + b.width); y1 = Math.max(y1, b.y + b.height);
        }
        const w = x1 - x0, h = y1 - y0;
        const k = Math.min(S.art.fitH / h, S.art.fitW / w);
        FIT[ev] = `translate(${(S.art.cx - (x0 + w / 2) * k).toFixed(1)} ${(S.art.cy - (y0 + h / 2) * k).toFixed(1)}) scale(${k.toFixed(4)})`;
        L[ev].setAttribute('transform', FIT[ev]);
        L[ev].style.display = 'none';
        if (debug) console.log(`fit ${ev}: ${(w * k).toFixed(0)} x ${(h * k).toFixed(0)}`);
      }
      let shown = null;
      return {
        update(t, i, local) {
          const ev = tl.scenes[i].ev;
          if (ev !== shown) {
            for (const k in L) L[k].style.display = k === ev ? '' : 'none';
            shown = ev;
          }
          anim(ev, local);
          setCaption(capAt(t));
          const dy = beatDy(t);
          L[ev].setAttribute('transform', dy ? `${FIT[ev]} translate(0 ${dy.toFixed(2)})` : FIT[ev]);
        },
      };
    },
  };
}
