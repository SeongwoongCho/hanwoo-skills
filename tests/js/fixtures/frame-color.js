// Colour that encodes a frame number, shared by the colour fixtures (tests/test_forge_render.py mirrors it).
export function frameColor(f) {
  return [(f * 8) % 256, 255 - ((f * 8) % 256), f % 2 ? 200 : 40];
}
