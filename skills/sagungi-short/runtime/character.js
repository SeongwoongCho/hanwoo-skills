// 캐릭터. 몸통만 갈아 끼우면 다른 채널 캐릭터가 된다.
// 레퍼런스의 마스코트는 쓰지 않는다 — 포맷은 베껴도 캐릭터는 못 베낀다. 몸통은 직접 그린다.
import { S, sv, g_, path, circ, rect } from './stage.js';

// 팔다리: 굵은 먹선 위를 가는 흰선으로 덮어 '윤곽 있는 관'을 만든다.
export function limb(p, d, tube = 40) {
  path(p, d, { 'stroke-width': tube + 2 * S.line });
  path(p, d, { stroke: '#fff', 'stroke-width': tube });
}

// 눈 둘 + 하이라이트 + 입 + 눈썹 하나. s 로 크기를 바꾼다.
export function face(p, cx, cy, s = 1) {
  for (const dx of [-46, 46]) {
    sv('ellipse', { cx: cx + dx * s, cy, rx: 19 * s, ry: 24 * s, fill: '#262626' }, p);
    circ(p, cx + dx * s - 6 * s, cy - 9 * s, 6.5 * s, { fill: '#fff', stroke: 'none' });
  }
  sv('ellipse', { cx, cy: cy + 46 * s, rx: 15 * s, ry: 18 * s, fill: '#EE9FB0',
                  stroke: S.ink, 'stroke-width': S.line }, p);
  path(p, `M ${cx + 26 * s} ${cy - 58 * s} q ${20 * s} ${-16 * s} ${40 * s} 0`, {});
}

// 몸통 모양. 새 채널이면 여기에 하나 더 만든다. (x, y) 가운데, 반지름쯤 되는 크기 130×180.
export const BODY = {
  // 한 장의 종이. 오른쪽 위 모서리가 접혔다.
  sheet(p, fill = '#F7F0DE', fold = '#E7DCBE') {
    path(p, 'M -132 -186 L 60 -186 L 132 -114 L 132 154 Q 132 180 106 180 L -106 180 Q -132 180 -132 154 Z',
         { fill });
    path(p, 'M 60 -186 L 60 -114 L 132 -114', { fill: fold });
  },
  // 위아래로 말린 두루마리.
  scroll(p, fill = '#F7F0DE', cap = '#E7DCBE') {
    rect(p, -108, -160, 216, 322, { fill });
    rect(p, -142, -198, 284, 62, { fill: cap, rx: 31 });
    rect(p, -142, 138, 284, 62, { fill: cap, rx: 31 });
  },
  // 선장본(옛 책). 왼쪽 등에 실로 꿴 자국.
  book(p, fill = '#F2E7CF', spine = '#2F4A63', thread = '#E9B949') {
    rect(p, -136, -190, 272, 380, { fill, rx: 18 });
    rect(p, -136, -190, 62, 380, { fill: spine, rx: 18 });
    for (const y of [-126, -36, 54, 144])
      path(p, `M -105 ${y - 16} L -105 ${y + 16}`, { stroke: thread, 'stroke-width': 11 });
  },
};

// 캐릭터 하나를 그린다.
//   character(p, { x, y, s, body: 'sheet', armL: [-230, 190], armR: [230, 190] })
// armL/armR 은 손이 놓일 자리(몸통 가운데 기준). 팔은 몸통 옆에서 그 자리까지 휘어 간다.
export function character(p, { x = 540, y = 415, s = 1, body = 'sheet', bodyArgs = [],
                               armL = [-230, 190], armR = [230, 190], face: fy = -30 } = {}) {
  const G = g_(p, { transform: `translate(${x} ${y}) scale(${s})` });
  limb(G, `M -110 60 C ${armL[0] * 0.6} ${armL[1] * 0.5} ${armL[0] * 0.95} ${armL[1] * 0.8} ${armL[0]} ${armL[1]}`);
  limb(G, `M 110 60 C ${armR[0] * 0.6} ${armR[1] * 0.5} ${armR[0] * 0.95} ${armR[1] * 0.8} ${armR[0]} ${armR[1]}`);
  const B = g_(G);
  (BODY[body] || BODY.sheet)(B, ...bodyArgs);
  // 몸통 윤곽을 한 번 더 덮어 팔 선을 가린다
  B.querySelectorAll('path, rect').forEach((e) => {
    if (!e.getAttribute('stroke')) { e.setAttribute('stroke', S.ink); e.setAttribute('stroke-width', S.line); }
    e.setAttribute('stroke-linejoin', 'round');
  });
  face(G, 0, fy, 1);
  circ(G, armL[0], armL[1], 30);
  circ(G, armR[0], armR[1], 30);
  return G;
}
