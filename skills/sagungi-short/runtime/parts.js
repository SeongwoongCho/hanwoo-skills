// 그림 부품 창고. 장면 하나를 짤 때 여기서 골라 조립한다.
// 모든 부품은 (0,0)을 가운데로 두고 그린다. 놓을 자리는 g_(p, {transform:'translate(x y)'}) 로 준다.
// 크기 맞춤(stage.mount)이 알아서 화면에 채우므로 좌표는 서로의 비율만 맞으면 된다.
import { S, sv, g_, path, rect, circ, txt } from './stage.js';

export const C = {                       // 자주 쓰는 색
  paper: '#F7F0DE', paper2: '#E7DCBE', gold: '#E9B949', navy: '#2F4A63',
  mint: '#CFE9E4', grey: '#9B9B9A', pink: '#EE9FB0', white: '#fff',
};

// 줄 그어진 문서 한 장. torn 을 주면 아래쪽이 찢긴다.
export function doc(p, { w = 320, h = 420, fill = '#EFE3C6', lines = 5, torn = 0 } = {}) {
  const G = g_(p);
  if (torn) {
    const zz = [];
    for (let i = 0; i <= 6; i++) zz.push(`${-w / 2 + (i * w) / 6} ${h / 2 - (i % 2 ? torn : 0)}`);
    path(G, `M ${-w / 2} ${-h / 2} L ${w / 2} ${-h / 2} L ${w / 2} ${h / 2 - torn} L ${zz.join(' L ')} Z`, { fill });
  } else {
    rect(G, -w / 2, -h / 2, w, h, { fill });
  }
  for (let k = 0; k < lines; k++)
    path(G, `M ${-w / 2 + 40} ${-h / 2 + 60 + k * 60} L ${w / 2 - 40} ${-h / 2 + 60 + k * 60}`,
         { stroke: '#C9B88E', 'stroke-width': 7 });
  return G;
}

// 인증서/상장. 머리띠에 글자가 들어간다.
export function certificate(p, { w = 300, h = 420, title = '', seal = '인증', band = C.gold } = {}) {
  const G = g_(p);
  rect(G, -w / 2, -h / 2, w, h, { rx: 12 });
  rect(G, -w / 2, -h / 2, w, 72, { fill: band, rx: 12 });
  if (title) txt(G, 0, -h / 2 + 48, title, 34);
  for (let k = 0; k < 3; k++)
    path(G, `M ${-w / 2 + 44} ${-h / 2 + 130 + k * 54} L ${w / 2 - 44} ${-h / 2 + 130 + k * 54}`,
         { stroke: C.grey, 'stroke-width': 7 });
  circ(G, 0, h / 2 - 90, 42, { fill: '#F3E3E6' });
  if (seal) txt(G, 0, h / 2 - 78, seal, 30);
  return G;
}

// 기관 건물(지붕 + 창문). 연구소·박물관·관청에 쓴다.
export function building(p, { w = 340, h = 340, label = '', win = C.mint, door = C.navy } = {}) {
  const G = g_(p);
  rect(G, -w / 2, -h / 2, w, h, { rx: 10 });
  path(G, `M ${-w / 2 - 20} ${-h / 2} L 0 ${-h / 2 - 110} L ${w / 2 + 20} ${-h / 2}`, { fill: '#E6E6E6' });
  for (const [cx, cy] of [[-90, -60], [0, -60], [90, -60], [-90, 50], [90, 50]])
    rect(G, cx - 36, cy - 40, 72, 80, { fill: win, rx: 6 });
  rect(G, -46, 30, 92, h / 2 - 30, { fill: door, rx: 8 });
  if (label) txt(p, 0, h / 2 + 70, label, 40);
  return G;
}

// 봉투. 견본·서류가 오가는 장면에 쓴다.
export function envelope(p, { w = 140, h = 92, label = '', fill = C.paper } = {}) {
  const G = g_(p);
  rect(G, -w / 2, -h / 2, w, h, { fill, rx: 8 });
  path(G, `M ${-w / 2} ${-h / 2} L 0 ${h * 0.1} L ${w / 2} ${-h / 2}`, {});
  if (label) txt(G, 0, h / 2 + 40, label, 36);
  return G;
}

// 화살표. dir: 'r' 'l' 'u' 'd'. both 를 주면 양쪽에 촉이 붙는다(당기는 힘 같은 뜻).
export function arrow(p, { len = 230, dir = 'r', both = false, w = 14, color = C.gold } = {}) {
  const G = g_(p);
  const h = 28, a = len / 2;
  const vert = dir === 'u' || dir === 'd';
  const pt = (x, y) => (vert ? `${y} ${x}` : `${x} ${y}`);
  const sign = dir === 'l' || dir === 'u' ? -1 : 1;
  path(G, `M ${pt(-a, 0)} L ${pt(a, 0)}`, { stroke: color, 'stroke-width': w });
  path(G, `M ${pt(a * sign - sign * h, -h)} L ${pt(a * sign, 0)} L ${pt(a * sign - sign * h, h)}`,
       { stroke: color, 'stroke-width': w });
  if (both) path(G, `M ${pt(-a * sign + sign * h, -h)} L ${pt(-a * sign, 0)} L ${pt(-a * sign + sign * h, h)}`,
                 { stroke: color, 'stroke-width': w });
  return G;
}

// 둥근 꼬리표. 시험 항목·단서 표시에 쓴다.
export function tag(p, { text = '', w = 300, h = 68, fill = C.white, size = 34 } = {}) {
  const G = g_(p);
  rect(G, -w / 2, -h / 2, w, h, { fill, rx: h / 2 });
  if (text) txt(G, 0, h / 4, text, size);
  return G;
}

// 전/후 비교: 왼쪽 네모 → 화살표 → 오른쪽 네모. 라벨 두 개.
export function beforeAfter(p, { gap = 300, w = 180, h = 240, labels = ['전', '후'],
                                 fills = [C.paper, '#D9C9A3'] } = {}) {
  const G = g_(p);
  [[-gap / 2, fills[0], labels[0]], [gap / 2, fills[1], labels[1]]].forEach(([x, f, lb]) => {
    rect(G, x - w / 2, -h / 2, w, h, { fill: f, rx: 8 });
    if (lb) txt(G, x, h / 2 + 46, lb, 34);
  });
  const a = arrow(G, { len: gap - w - 40, color: S.ink, w: 10 });
  a.setAttribute('transform', 'translate(0 0)');
  return G;
}

// 섬유가 엇갈려 쌓인 종이. 한지·직물 원리 장면용. 각도 둘을 준다.
export function crosshatch(p, { w = 500, h = 340, angles = [-26, 26],
                                cols = ['#B9A77A', '#CDBD95'], id = 'sg-hatch' } = {}) {
  const G = g_(p);
  rect(G, -w / 2, -h / 2, w, h, { fill: C.paper, rx: 10 });
  const clip = sv('clipPath', { id }, G);
  sv('rect', { x: -w / 2, y: -h / 2, width: w, height: h, rx: 10 }, clip);
  const layers = angles.map((a, k) => {
    const ly = g_(G, { 'clip-path': `url(#${id})` });
    for (let i = -7; i <= 7; i++)
      path(ly, `M ${i * 46 - w * 0.44} ${-h * 0.68} L ${i * 46 + w * 0.44} ${h * 0.68}`,
           { stroke: cols[k], 'stroke-width': 9, transform: `rotate(${a})` });
    return ly;
  });
  rect(G, -w / 2, -h / 2, w, h, { fill: 'none', rx: 10 });
  return { group: G, layers };
}

// 물이 담긴 통(발틀·수조). 세로 줄무늬.
export function vat(p, { w = 480, h = 300, fill = C.mint, stripe = '#A9CFC8' } = {}) {
  const G = g_(p);
  rect(G, -w / 2, -h / 2, w, h, { fill, rx: 14 });
  for (let k = 0; k <= 12; k++)
    path(G, `M ${-w / 2 + 20 + (k * (w - 40)) / 12} ${-h / 2 + 10} L ${-w / 2 + 20 + (k * (w - 40)) / 12} ${h / 2 - 10}`,
         { stroke: stripe, 'stroke-width': 5 });
  return G;
}

// 물음표. 질문 장면에 쓴다. 흰 테두리를 둘러 배경에서 뜬다.
export function question(p, { size = 190, color = C.gold } = {}) {
  const G = g_(p);
  txt(G, 0, size * 0.24, '?', size, { 'font-size': size, stroke: '#fff', 'stroke-width': 18, 'paint-order': 'stroke' });
  txt(G, 0, size * 0.24, '?', size, { fill: color });
  return G;
}

// 작은 부스러기 점들. 낡음·흩어짐을 나타낸다. 반환값으로 cy 를 움직일 수 있다.
export function crumbs(p, { n = 5, x0 = -120, dx = 60, y = 0 } = {}) {
  return Array.from({ length: n }, (_, k) =>
    sv('circle', { cx: x0 + k * dx, cy: y, r: 7 + k, fill: '#D8C79E' }, p));
}
