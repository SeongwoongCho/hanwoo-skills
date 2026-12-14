// Scene whose update never settles; the harness must stop with a time-out instead of waiting forever.
export async function init() {
  document.getElementById('stage').style.background = '#fff';
  return { update: () => new Promise(() => {}) };
}
