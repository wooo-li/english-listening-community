/* Browser render-clock evidence, not a claim that a physical speaker is audible.
 * Track actual Web Audio source schedules, including stop/cutover; decoding or
 * handing a future chunk to the SDK alone must never advance listening time.
 */
export class RenderedAudioClock {
  constructor(context) {
    this.context = context;
    this.intervals = [];
    this.total = 0;
    this.permit = null;
    const create = context.createBufferSource.bind(context);
    context.createBufferSource = (...args) => {
      const source = create(...args);
      const start = source.start.bind(source), stop = source.stop.bind(source);
      let entry;
      source.start = (when = 0, offset = 0, duration) => {
        start(when, offset, ...(duration === undefined ? [] : [duration]));
        const rate = source.playbackRate?.value || 1;
        const available = Math.max(0, Number(source.buffer?.duration || 0) - offset);
        const length = Math.min(available, duration === undefined ? available : Math.max(0, duration)) / rate;
        if (this.permit && Number.isFinite(length)) {
          const from = Math.max(Number(when) || 0, context.currentTime);
          entry = {from, to: from + length, counted: from, permit: this.permit};
          this.intervals.push(entry);
        }
      };
      source.stop = (when = 0) => {
        if (entry) entry.to = Math.min(entry.to, Math.max(context.currentTime, Number(when) || 0));
        return stop(when);
      };
      return source;
    };
  }

  begin(permit) {
    this.permit = permit;
    this.intervals = [];
    this.total = 0;
    this.cursor = -Infinity;
  }

  read() {
    if (!this.permit) return this.total;
    // AudioContext currentTime stops advancing on suspension. Subtract the
    // browser's reported output latency, so a future output buffer gets no credit.
    const latency = Math.max(0, Number(this.context.outputLatency || 0))
      + Math.max(0, Number(this.context.baseLatency || 0));
    const now = this.context.currentTime - Math.min(latency, 2);
    const spans = this.intervals.filter(entry => entry.permit === this.permit)
      .map(entry => [Math.max(entry.from, this.cursor), Math.min(now, entry.to)])
      .filter(([from, to]) => to > from).sort((a, b) => a[0] - b[0]);
    let end = -Infinity;
    for (const [from, to] of spans) {
      this.total += Math.max(0, to - Math.max(from, end));
      end = Math.max(end, to);
    }
    this.cursor = Math.max(this.cursor, now);
    this.intervals = this.intervals.filter(entry => entry.to > now && entry.permit === this.permit);
    return this.total;
  }

  end() {
    this.read();
    this.permit = null;
    this.intervals = [];
  }
}
