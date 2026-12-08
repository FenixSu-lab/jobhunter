class InterviewPcmProcessor extends AudioWorkletProcessor {
  constructor(options) {
    super();
    this.channel = options.processorOptions?.channel ?? 0;
    this.targetRate = options.processorOptions?.targetRate ?? 16000;
    this.chunkSamples = options.processorOptions?.chunkSamples ?? 3200;
    this.output = new Float32Array(this.chunkSamples);
    this.offset = 0;
    this.nextSourcePosition = 0;
    this.inputPosition = 0;
  }

  process(inputs) {
    const channels = inputs[0];
    if (!channels || !channels.length) return true;
    const frameLength = channels[0].length;
    const ratio = sampleRate / this.targetRate;

    for (let index = 0; index < frameLength; index++) {
      if (this.inputPosition >= this.nextSourcePosition) {
        let value = 0;
        for (let channel = 0; channel < channels.length; channel++) {
          value += channels[channel][index] || 0;
        }
        this.output[this.offset++] = value / channels.length;
        this.nextSourcePosition += ratio;
        if (this.offset >= this.chunkSamples) {
          this.flush();
        }
      }
      this.inputPosition++;
    }
    return true;
  }

  flush() {
    const pcm = new Int16Array(this.offset);
    let sum = 0;
    for (let index = 0; index < this.offset; index++) {
      const value = Math.max(-1, Math.min(1, this.output[index]));
      pcm[index] = value < 0 ? value * 32768 : value * 32767;
      sum += value * value;
    }
    this.port.postMessage(
      {
        type: "pcm",
        channel: this.channel,
        pcm: pcm.buffer,
        level: Math.sqrt(sum / Math.max(1, this.offset))
      },
      [pcm.buffer]
    );
    this.offset = 0;
  }
}

registerProcessor("interview-pcm-processor", InterviewPcmProcessor);
