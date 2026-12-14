// Scene that asks the browser to animate on its own clock (Web Animations); only setFrame(t) may move things.
export async function init() {
  const stage = document.getElementById('stage');
  const box = document.createElement('div');
  box.style.cssText = 'position:absolute;left:10px;top:10px;width:50px;height:50px;background:#c33;';
  stage.appendChild(box);
  return {
    update() {
      box.animate([{ transform: 'translateX(0)' }, { transform: 'translateX(100px)' }], 1000);
    },
  };
}
