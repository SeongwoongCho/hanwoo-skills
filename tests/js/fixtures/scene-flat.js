// Flat test scene: a coloured box that slides, a caption in the spec font, and a frame-coded
// background strip at the top (rows 0..39) so capture timing can be checked pixel by pixel.
import { frameColor } from './frame-color.js';

export async function init(THREE, renderer, tl) {
  if (THREE !== null || renderer !== null) throw new Error('flat2d scenes get THREE = renderer = null');
  const { canvas } = window.__FORGE__;
  const stage = document.getElementById('stage');
  stage.style.background = '#f4efe3';
  const strip = document.createElement('div');
  strip.style.cssText = `position:absolute;left:0;top:0;width:${canvas.w}px;height:40px;`;
  const box = document.createElement('div');
  box.style.cssText = 'position:absolute;top:150px;width:90px;height:90px;border-radius:14px;background:#2f6fd6;';
  const cap = document.createElement('div');
  cap.style.cssText = `position:absolute;left:0;top:330px;width:${canvas.w}px;text-align:center;font-size:34px;color:#222;`;
  stage.append(strip, box, cap);
  return {
    update(t, i, local) {
      const f = Math.round(t * canvas.fps);
      strip.style.background = `rgb(${frameColor(f).join(',')})`;
      box.style.left = `${(20 + 140 * local).toFixed(2)}px`;
      box.style.background = i === 0 ? '#2f6fd6' : '#d6552f';
      cap.textContent = tl.scenes[i].caption;
    },
  };
}
