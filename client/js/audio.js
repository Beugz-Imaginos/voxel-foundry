/**
 * Procedural audio using Web Audio API — no external sound files needed.
 * Generates all game sounds from oscillators and noise buffers.
 */

class GameAudio {
    constructor() {
        this.ctx = null;
        this.masterGain = null;
        this.ready = false;
    }

    /** Must be called from a user gesture (click/key) */
    init() {
        if (this.ready) return;
        try {
            this.ctx = new (window.AudioContext || window.webkitAudioContext)();
            this.masterGain = this.ctx.createGain();
            this.masterGain.gain.value = 0.35;
            this.masterGain.connect(this.ctx.destination);
            this.ready = true;
        } catch (e) {
            console.warn('Web Audio API not available');
        }
    }

    // ---- Primitive helpers ----

    _noise(duration, volume, filterFreq, filterType = 'lowpass') {
        if (!this.ready) return;
        const ctx = this.ctx;
        const len = Math.floor(ctx.sampleRate * duration);
        const buf = ctx.createBuffer(1, len, ctx.sampleRate);
        const data = buf.getChannelData(0);
        for (let i = 0; i < len; i++) data[i] = Math.random() * 2 - 1;

        const src = ctx.createBufferSource();
        src.buffer = buf;

        const filt = ctx.createBiquadFilter();
        filt.type = filterType;
        filt.frequency.value = filterFreq;

        const gain = ctx.createGain();
        const t = ctx.currentTime;
        gain.gain.setValueAtTime(volume, t);
        gain.gain.exponentialRampToValueAtTime(0.001, t + duration);

        src.connect(filt);
        filt.connect(gain);
        gain.connect(this.masterGain);
        src.start(t);
    }

    _tone(freq, duration, volume, type = 'square') {
        if (!this.ready) return;
        const ctx = this.ctx;
        const osc = ctx.createOscillator();
        osc.type = type;
        osc.frequency.value = freq;

        const gain = ctx.createGain();
        const t = ctx.currentTime;
        gain.gain.setValueAtTime(volume, t);
        gain.gain.exponentialRampToValueAtTime(0.001, t + duration);

        osc.connect(gain);
        gain.connect(this.masterGain);
        osc.start(t);
        osc.stop(t + duration);
    }

    // ---- Game sounds ----

    blockBreak() {
        this._noise(0.14, 0.45, 500);
        this._tone(70 + Math.random() * 50, 0.07, 0.18, 'square');
    }

    blockPlace() {
        this._tone(220 + Math.random() * 60, 0.05, 0.22, 'square');
        this._noise(0.04, 0.18, 1400);
    }

    footstep() {
        this._noise(0.035, 0.06 + Math.random() * 0.03, 350 + Math.random() * 250);
    }

    jump() {
        if (!this.ready) return;
        const ctx = this.ctx;
        const osc = ctx.createOscillator();
        osc.type = 'sine';
        const t = ctx.currentTime;
        osc.frequency.setValueAtTime(140, t);
        osc.frequency.exponentialRampToValueAtTime(320, t + 0.1);

        const gain = ctx.createGain();
        gain.gain.setValueAtTime(0.1, t);
        gain.gain.exponentialRampToValueAtTime(0.001, t + 0.14);

        osc.connect(gain);
        gain.connect(this.masterGain);
        osc.start(t);
        osc.stop(t + 0.14);
    }

    land() {
        this._noise(0.07, 0.18, 250);
    }

    selectBlock() {
        this._tone(600 + Math.random() * 100, 0.03, 0.1, 'sine');
    }

    shoot(charge = 0) {
        if (!this.ready) return;
        const ctx = this.ctx;
        const t = ctx.currentTime;
        const dur = 0.3 + charge * 0.3;

        // Whoosh: bandpass noise sweep (deeper and louder with charge)
        const len = Math.floor(ctx.sampleRate * dur);
        const buf = ctx.createBuffer(1, len, ctx.sampleRate);
        const data = buf.getChannelData(0);
        for (let i = 0; i < len; i++) data[i] = Math.random() * 2 - 1;

        const src = ctx.createBufferSource();
        src.buffer = buf;

        const filt = ctx.createBiquadFilter();
        filt.type = 'bandpass';
        filt.frequency.setValueAtTime(400 - charge * 150, t);
        filt.frequency.exponentialRampToValueAtTime(1200 + charge * 600, t + dur * 0.5);
        filt.Q.value = 2;

        const gain = ctx.createGain();
        gain.gain.setValueAtTime(0.25 + charge * 0.2, t);
        gain.gain.exponentialRampToValueAtTime(0.001, t + dur);

        src.connect(filt);
        filt.connect(gain);
        gain.connect(this.masterGain);
        src.start(t);

        // Low rumble (deeper with charge)
        const osc = ctx.createOscillator();
        osc.type = 'sine';
        osc.frequency.setValueAtTime(80 - charge * 30, t);
        osc.frequency.exponentialRampToValueAtTime(40, t + dur * 0.7);

        const oscGain = ctx.createGain();
        oscGain.gain.setValueAtTime(0.15 + charge * 0.2, t);
        oscGain.gain.exponentialRampToValueAtTime(0.001, t + dur * 0.8);

        osc.connect(oscGain);
        oscGain.connect(this.masterGain);
        osc.start(t);
        osc.stop(t + dur);
    }

    // ---- Portal sounds ----

    portalShoot(color) {
        if (!this.ready) return;
        const ctx = this.ctx;
        const t = ctx.currentTime;
        const baseFreq = color === 'blue' ? 300 : 200;

        // Whoosh sweep
        const osc = ctx.createOscillator();
        osc.type = 'sine';
        osc.frequency.setValueAtTime(baseFreq, t);
        osc.frequency.exponentialRampToValueAtTime(baseFreq * 3, t + 0.15);

        const gain = ctx.createGain();
        gain.gain.setValueAtTime(0.15, t);
        gain.gain.exponentialRampToValueAtTime(0.001, t + 0.2);

        osc.connect(gain);
        gain.connect(this.masterGain);
        osc.start(t);
        osc.stop(t + 0.2);

        this._noise(0.08, 0.1, 2000);
    }

    portalOpen() {
        if (!this.ready) return;
        const ctx = this.ctx;
        const t = ctx.currentTime;

        // Rising tone
        const osc = ctx.createOscillator();
        osc.type = 'sine';
        osc.frequency.setValueAtTime(120, t);
        osc.frequency.exponentialRampToValueAtTime(600, t + 0.3);

        const gain = ctx.createGain();
        gain.gain.setValueAtTime(0.2, t);
        gain.gain.setValueAtTime(0.2, t + 0.2);
        gain.gain.exponentialRampToValueAtTime(0.001, t + 0.5);

        osc.connect(gain);
        gain.connect(this.masterGain);
        osc.start(t);
        osc.stop(t + 0.5);

        // Harmonics
        const osc2 = ctx.createOscillator();
        osc2.type = 'triangle';
        osc2.frequency.setValueAtTime(240, t);
        osc2.frequency.exponentialRampToValueAtTime(900, t + 0.25);

        const gain2 = ctx.createGain();
        gain2.gain.setValueAtTime(0.08, t);
        gain2.gain.exponentialRampToValueAtTime(0.001, t + 0.4);

        osc2.connect(gain2);
        gain2.connect(this.masterGain);
        osc2.start(t);
        osc2.stop(t + 0.4);

        this._noise(0.15, 0.1, 3000, 'highpass');
    }

    portalFizzle() {
        if (!this.ready) return;
        const ctx = this.ctx;
        const t = ctx.currentTime;

        // Descending buzz
        const osc = ctx.createOscillator();
        osc.type = 'sawtooth';
        osc.frequency.setValueAtTime(400, t);
        osc.frequency.exponentialRampToValueAtTime(80, t + 0.3);

        const gain = ctx.createGain();
        gain.gain.setValueAtTime(0.12, t);
        gain.gain.exponentialRampToValueAtTime(0.001, t + 0.35);

        osc.connect(gain);
        gain.connect(this.masterGain);
        osc.start(t);
        osc.stop(t + 0.35);

        this._noise(0.2, 0.15, 600);
    }

    portalTraverse() {
        if (!this.ready) return;
        const ctx = this.ctx;
        const t = ctx.currentTime;

        // Warp whoosh — two tones crossing
        const osc1 = ctx.createOscillator();
        osc1.type = 'sine';
        osc1.frequency.setValueAtTime(200, t);
        osc1.frequency.exponentialRampToValueAtTime(800, t + 0.15);
        osc1.frequency.exponentialRampToValueAtTime(200, t + 0.3);

        const gain1 = ctx.createGain();
        gain1.gain.setValueAtTime(0.2, t);
        gain1.gain.exponentialRampToValueAtTime(0.001, t + 0.35);

        osc1.connect(gain1);
        gain1.connect(this.masterGain);
        osc1.start(t);
        osc1.stop(t + 0.35);

        // Sub boom
        const osc2 = ctx.createOscillator();
        osc2.type = 'sine';
        osc2.frequency.setValueAtTime(60, t);
        osc2.frequency.exponentialRampToValueAtTime(30, t + 0.2);

        const gain2 = ctx.createGain();
        gain2.gain.setValueAtTime(0.25, t);
        gain2.gain.exponentialRampToValueAtTime(0.001, t + 0.25);

        osc2.connect(gain2);
        gain2.connect(this.masterGain);
        osc2.start(t);
        osc2.stop(t + 0.25);

        this._noise(0.15, 0.12, 4000, 'highpass');
    }

    modeSwitch() {
        this._tone(440, 0.04, 0.12, 'sine');
        this._tone(660, 0.04, 0.08, 'sine');
    }
}

export const audio = new GameAudio();
