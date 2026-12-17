// #102: jog steps in whole DMX bytes, the same on the jog pad's arrow keys, the readout's - / + and the mouse wheel
// (and MCP head_jog): coarse = one coarse byte, fine = one fine byte on a 16-bit head (one byte on an 8-bit head).
// The fine byte carries into the coarse one, so + at fine 255 goes on to the next coarse step instead of sticking.
const clamp01 = (v) => Math.max(0, Math.min(1, v));

export const stepSize = (sixteen, fine) => (sixteen ? (fine ? 1 / 65535 : 256 / 65535) : 1 / 255);

export const nudge = (pos, d, sixteen, fine) => clamp01(pos + d * stepSize(sixteen, fine));

// d whole steps of one byte (0 = coarse, 1 = fine) on DMX bytes [coarse] or [coarse, fine]
export function stepBytes(bytes, byte, d) {
  if (bytes.length > 1) {
    const v = Math.max(0, Math.min(65535, bytes[0] * 256 + bytes[1] + d * (byte ? 1 : 256)));
    return [Math.floor(v / 256), v % 256];
  }
  return [Math.max(0, Math.min(255, bytes[0] + d))];
}
