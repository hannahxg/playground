// Use active blocks rather than whole-file averages or peak normalization.
export function quietLevel(buffer, start, end, policy) {
  if (!policy) return {gain:1,boost_db:0};
  const first=Math.max(0,Math.round(start*buffer.sampleRate));
  const last=Math.min(buffer.length,Math.round(end*buffer.sampleRate));
  const block=Math.max(1,Math.round(buffer.sampleRate*policy.block_seconds));
  const channels=Array.from({length:buffer.numberOfChannels},(_,i)=>buffer.getChannelData(i));
  const powers=[],sizes=[];
  let peak=0,maximum=0;
  for(let offset=first;offset<last;offset+=block) {
    const stop=Math.min(last,offset+block),size=stop-offset;
    let energy=0;
    for(const channel of channels) for(let i=offset;i<stop;i++) {
      const sample=channel[i];
      if(!Number.isFinite(sample)) throw Error('Cannot measure invalid audio.');
      peak=Math.max(peak,Math.abs(sample));energy+=sample*sample;
    }
    const power=energy/(size*channels.length);
    powers.push(power);sizes.push(size);maximum=Math.max(maximum,power);
  }
  const floor=10**(policy.silence_db/10);
  const gate=Math.max(maximum*10**(policy.relative_gate_db/10),floor);
  let sum=0,count=0;
  powers.forEach((power,i)=>{if(power>=gate){sum+=power*sizes[i];count+=sizes[i];}});
  const power=count ? sum/count : 0;
  const db=power>0 ? 10*Math.log10(power) : null;
  let boost=0;
  if(db!==null && db<policy.quiet_db && power>floor) {
    const amount=Math.min(1,(policy.quiet_db-db)/policy.knee_db);
    const knee=amount*amount*(3-2*amount);
    boost=Math.min(policy.max_boost_db,policy.target_db-db)*knee;
  }
  const wanted=10**(boost/20),headroom=peak ? Math.max(1,policy.ceiling/peak) : 1;
  const gain=Math.min(wanted,headroom);
  return {gain,boost_db:20*Math.log10(gain),active_db:db,peak,headroom_limited:gain<wanted-1e-9};
}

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
    const selectedEnd=Math.min(buffer.duration,end);
    const adjustment=quietLevel(buffer,start,selectedEnd,this.leveling);
    this.previewVoice = this.voice(buffer, start, Math.min(buffer.duration, end), this.context.currentTime,
      adjustment.gain, false, this.previewBus);
    this.previewVoice.leveling=adjustment;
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

