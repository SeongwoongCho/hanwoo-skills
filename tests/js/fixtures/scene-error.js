// Scene that throws a page error from frame 6 on; the harness must stop with exit 1.
export async function init() {
  const stage = document.getElementById('stage');
  stage.style.background = '#fff';
  return {
    update(t) {
      if (t >= 0.2) setTimeout(() => { throw new Error('deliberate page error'); }, 0);
      if (t >= 0.3) throw new Error('deliberate update error');
    },
  };
}
