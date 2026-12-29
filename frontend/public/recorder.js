// Runs on the browser's audio thread. Turns microphone sound into 16 kHz mono samples and sends them on every tenth of a second.
class Recorder extends AudioWorkletProcessor {
  constructor() {
    super();
    this.step = sampleRate / 16000;
    this.sum = 0; this.count = 0; this.position = 0;
    this.out = new Int16Array(1600); this.filled = 0;
  }
  process(inputs) {
    const channel = inputs[0][0];
    if (!channel) return true;
    for (const sample of channel) {
      // Averaging the samples that fall in each output step also removes most sound above 8 kHz.
      this.sum += sample; this.count++; this.position++;
      if (this.position < this.step) continue;
      this.position -= this.step;
      this.out[this.filled++] = Math.max(-1, Math.min(1, this.sum / this.count)) * 32767;
      this.sum = 0; this.count = 0;
      if (this.filled === 1600) { this.port.postMessage(this.out.slice()); this.filled = 0; }
    }
    return true;
  }
}
registerProcessor("recorder", Recorder);
