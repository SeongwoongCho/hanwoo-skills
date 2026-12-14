// Scene that leans on Math.random, Date.now, performance.now and new Date(); the harness must
// still make every frame repeatable.
export async function init(THREE, renderer, tl) {
  const stage = document.getElementById('stage');
  stage.style.background = '#101820';
  const dots = Array.from({ length: 40 }, () => {
    const d = document.createElement('div');
    const s = 6 + Math.random() * 20;
    d.style.cssText = `position:absolute;width:${s}px;height:${s}px;border-radius:50%;` +
      `background:hsl(${Math.floor(Math.random() * 360)},80%,60%);`;
    stage.appendChild(d);
    return d;
  });
  const clock = document.createElement('div');
  clock.style.cssText = 'position:absolute;left:10px;top:10px;font-size:20px;color:#fff;';
  stage.appendChild(clock);
  return {
    update(t) {
      for (const d of dots) {
        d.style.left = `${(Math.random() * 250).toFixed(1)}px`;
        d.style.top = `${(Math.random() * 460).toFixed(1)}px`;
      }
      clock.textContent = `${Date.now() % 100000} ${performance.now().toFixed(0)} ${new Date().getUTCSeconds()}`;
    },
  };
}
