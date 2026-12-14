// Scene that draws with crypto randomness; the harness seeds it like Math.random, so frames repeat.
export async function init() {
  const stage = document.getElementById('stage');
  stage.style.background = '#202020';
  const label = document.createElement('div');
  label.style.cssText = 'position:absolute;left:10px;top:10px;font-size:16px;color:#fff;';
  const box = document.createElement('div');
  box.style.cssText = 'position:absolute;top:100px;width:40px;height:40px;background:#3c9;';
  stage.append(label, box);
  return {
    update() {
      const a = crypto.getRandomValues(new Uint32Array(2));
      label.textContent = crypto.randomUUID();
      box.style.left = `${a[0] % 200}px`;
    },
  };
}
