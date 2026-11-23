export class Instrument {
  constructor() {
    this.cache = new Map();
  }

  async ready(resume = true) {
    if (!this.context) {
      this.context = new AudioContext();
      const compressor = this.context.createDynamicsCompressor();
      compressor.connect(this.context.destination);
      this.previewBus = this.context.createGain();
      this.previewBus.gain.value = 0.55;
      this.previewBus.connect(compressor);
    }
    if (resume) await this.context.resume();
  }

  load(url) {
    if (!this.cache.has(url)) {
      const pending = fetch(url).then(response => {
        if (!response.ok) throw new Error("Audio file unavailable.");
        return response.arrayBuffer();
      }).then(bytes => this.context.decodeAudioData(bytes)).catch(error => {
        this.cache.delete(url);
        throw error;
      });
      this.cache.set(url, pending);
      if (this.cache.size > 24) this.cache.delete(this.cache.keys().next().value);
    }
    return this.cache.get(url);
  }

  voice(buffer, start, end, time, volume, loop, bus) {
    const source = this.context.createBufferSource();
    const gain = this.context.createGain();
    source.buffer = buffer;
    source.loop = loop;
    source.loopStart = start;
    source.loopEnd = end;
    source.connect(gain).connect(bus);
    gain.gain.setValueAtTime(0, time);
    gain.gain.linearRampToValueAtTime(volume, time + .008);
    if (!loop) {
      const stop = time + end - start;
      gain.gain.setValueAtTime(volume, Math.max(time + .008, stop - .012));
      gain.gain.linearRampToValueAtTime(0, stop);
      source.start(time, start, end - start);
    } else {
      source.start(time, start);
    }
    return {source, gain};
  }

  async preview(item, start = 0, end = 8, onPlay) {
    const token = this.previewToken = Symbol();
    this.previewNotify?.(0);
    this.previewVoice?.source.stop();
    this.previewVoice = null;
    await this.ready();
    const buffer = await this.load(item.url);
    if (token !== this.previewToken) return;
    this.previewNotify = onPlay;
    this.previewVoice = this.voice(buffer, start, Math.min(buffer.duration, end), this.context.currentTime,
      1, false, this.previewBus);
    onPlay?.(Math.min(buffer.duration, end) - start);
    this.previewVoice.source.onended = () => { if (token === this.previewToken) onPlay?.(0); };
  }

  stopPreview() {
    this.previewToken = Symbol();
    this.previewNotify?.(0);
    try { this.previewVoice?.source.stop(); } catch {}
    this.previewVoice = null;
  }

}

