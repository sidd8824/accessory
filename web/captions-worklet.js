// Deliver small PCM frames without retaining the recording in the audio thread.
class CaptionInput extends AudioWorkletProcessor {
  constructor() {
    super();
    this.frame = new Float32Array(4000);
    this.offset = 0;
  }
  process(inputs) {
    const mono = inputs[0]?.[0];
    if (mono)
      for (const value of mono) {
        this.frame[this.offset++] = value;
        if (this.offset === this.frame.length) {
          this.port.postMessage(this.frame);
          this.offset = 0;
        }
      }
    return true;
  }
}
registerProcessor("caption-input", CaptionInput);
