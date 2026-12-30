/**
 * True when a tenth of a second at 16 kHz sounds like a voice: it repeats itself 75 to 400 times a second. A fan, a click, rustling or traffic
 * does not. Steady hum and slow rumble are taken away first.
 */
export function pitched(block: ArrayLike<number>): boolean {
  const n = block.length >> 1, x = new Float32Array(n);
  let slow = 0, slower = 0;
  for (let i = 0; i < n; i++) { const s = (block[2 * i] + block[2 * i + 1]) / 2; slow += (s - slow) * 0.06; const h = s - slow; slower += (h - slower) * 0.06; x[i] = h - slower; }
  const width = n - 107;
  let best = 0;
  for (let lag = 20; lag <= 107; lag++) {
    let both = 0, a = 1, b = 1;
    for (let i = 0; i < width; i++) { both += x[i] * x[i + lag]; a += x[i] * x[i]; b += x[i + lag] * x[i + lag]; }
    best = Math.max(best, both / Math.sqrt(a * b));
  }
  return best > 0.6;
}
