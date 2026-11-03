export class Instrument {
  constructor(onStep, onSound) {
    this.onStep = onStep;
    this.onSound = onSound;
    this.cache = new Map();
    this.loops = new Map();
    this.hits = new Set();
  }

  async ready() {
    if (!this.context) {
      this.context = new AudioContext();
      const compressor = this.context.createDynamicsCompressor();
      compressor.connect(this.context.destination);
      this.mix = this.context.createGain();
      this.mix.gain.value = 0.65;
      this.mix.connect(compressor);
      this.previewBus = this.context.createGain();
      this.previewBus.gain.value = 0.55;
      this.previewBus.connect(compressor);
    }
    await this.context.resume();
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

  async preview(item, start = 0, end = 8) {
    const token = this.previewToken = Symbol();
    this.previewVoice?.source.stop();
    this.previewVoice = null;
    await this.ready();
    const buffer = await this.load(item.url);
    if (token !== this.previewToken) return;
    this.previewVoice = this.voice(buffer, start, Math.min(buffer.duration, end), this.context.currentTime,
      1, false, this.previewBus);
  }

  start(tracks, getBpm) {
    this.stop();
    this.next = this.context.currentTime + .05;
    this.step = 0;
    const tick = () => {
      const now = this.context.currentTime;
      if (this.next < now - .1) this.next = now;
      for (const track of tracks) {
        const loop = this.loops.get(track);
        const active = track.buffer && !track.mute && track.mode === "loop" && track.volume > 0;
        const trim = [track.start, track.end].join("/");
        if (loop && (!active || loop.trim !== trim)) this.endLoop(track);
        if (active && !this.loops.has(track)) {
          const voice = this.voice(track.buffer, track.start, track.end, now + .02, track.volume, true, this.mix);
          this.loops.set(track, {...voice, trim});
        } else if (active) {
          this.loops.get(track).gain.gain.setTargetAtTime(track.volume, now, .01);
        }
      }
      for (const track of this.loops.keys()) if (!tracks.includes(track)) this.endLoop(track);
      while (this.next < now + .085) {
        const step = this.step;
        const audible = tracks.filter(t => t.buffer && !t.mute && t.volume > 0 && t.mode === "step" && t.steps[step]);
        for (const track of audible) {
          const hit = this.voice(track.buffer, track.start, track.end, Math.max(now, this.next), track.volume, false, this.mix);
          hit.track = track;
          this.hits.add(hit);
          hit.source.onended = () => this.hits.delete(hit);
        }
        const at = this.next;
        this.events.push({at, step, audible});
        this.step = (step + 1) % 16;
        this.next += 15 / getBpm();
      }
      while (this.events.length && this.events[0].at <= now) {
        const {step, audible} = this.events.shift();
        this.onStep(step);
        for (const track of audible) if (!track.mute && tracks.includes(track)) this.onSound(track, false);
      }
      for (const track of this.loops.keys()) this.onSound(track, true);
      for (const hit of this.hits) if (hit.track.mute || !tracks.includes(hit.track)) hit.source.stop();
    };
    this.events = [];
    this.timer = setInterval(tick, 24);
    tick();
  }

  endLoop(track) {
    const voice = this.loops.get(track);
    const now = this.context.currentTime;
    voice.gain.gain.cancelScheduledValues(now);
    voice.gain.gain.setTargetAtTime(0, now, .006);
    voice.source.stop(now + .035);
    this.loops.delete(track);
  }

  stop() {
    clearInterval(this.timer);
    this.timer = null;
    for (const track of this.loops.keys()) this.endLoop(track);
    for (const hit of this.hits) hit.source.stop();
    this.hits.clear();
    this.events = [];
    this.onStep(-1);
  }
}

