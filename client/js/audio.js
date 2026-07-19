/**
 * Procedural audio using Web Audio API — no external sound files needed.
 * Generates all game sounds from oscillators and noise buffers.
 */

const CREATURE_VOICE_STATES = new Set([
    'socializing', 'curious', 'grazing', 'enchanted',
    'howling', 'aggressive', 'hunting', 'watching', 'blessing',
]);
const CREATURE_VOICE_DISTANCE = Object.freeze({
    howling: 48, blessing: 38, enchanted: 34,
    aggressive: 26, hunting: 26, watching: 28,
    socializing: 22, curious: 20, grazing: 16,
});
const CREATURE_VOICE_COOLDOWN = Object.freeze({
    howling: 8, blessing: 5, enchanted: 5, aggressive: 3.5,
    hunting: 4, watching: 6, socializing: 3.5, curious: 4, grazing: 7,
});

class GameAudio {
    constructor() {
        this.ctx = null;
        this.masterGain = null;
        this.ready = false;
        this.noiseBuffers = new Map();
        this.ambience = null;
        this.lastAmbienceUpdate = 0;
        this.nextWorldCallAt = Infinity;
        this.nextEventWhisperAt = 0;
        this.creatureVoiceBudget = 3;
        this.activeCreatureVoices = 0;
        this.creatureVoiceCooldowns = new Map();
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
            this._initAmbience();
        } catch (e) {
            console.warn('Web Audio API not available');
        }
    }

    setMasterVolume(value) {
        const volume = Math.max(0, Math.min(1, Number(value) || 0));
        if (this.masterGain) this.masterGain.gain.value = volume * 0.5;
    }

    setCreatureVoiceBudget(value) {
        this.creatureVoiceBudget = Math.max(1, Math.min(4, Math.round(Number(value) || 2)));
    }

    // ---- Primitive helpers ----

    _noiseBuffer(duration) {
        const key = Math.max(0.04, Math.ceil(duration * 20) / 20);
        if (this.noiseBuffers.has(key)) return this.noiseBuffers.get(key);
        const len = Math.floor(this.ctx.sampleRate * key);
        const buffer = this.ctx.createBuffer(1, len, this.ctx.sampleRate);
        const data = buffer.getChannelData(0);
        for (let i = 0; i < len; i++) data[i] = Math.random() * 2 - 1;
        this.noiseBuffers.set(key, buffer);
        return buffer;
    }

    _noise(duration, volume, filterFreq, filterType = 'lowpass') {
        if (!this.ready) return;
        const ctx = this.ctx;
        const src = ctx.createBufferSource();
        src.buffer = this._noiseBuffer(duration);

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

    footstep(surface = 'earth', sprinting = false) {
        const force = sprinting ? 1.28 : 1;
        if (surface === 'stone') {
            this._noise(0.035, 0.052 * force, 1150 + Math.random() * 450, 'highpass');
            this._tone(145 + Math.random() * 35, 0.035, 0.025 * force, 'triangle');
        } else if (surface === 'wood') {
            this._noise(0.045, 0.052 * force, 780 + Math.random() * 240);
            this._tone(105 + Math.random() * 30, 0.055, 0.04 * force, 'square');
        } else if (surface === 'sand') {
            this._noise(0.065, 0.072 * force, 520 + Math.random() * 180);
        } else if (surface === 'crystal') {
            this._noise(0.035, 0.045 * force, 1800, 'highpass');
            this._tone(720 + Math.random() * 260, 0.085, 0.038 * force, 'sine');
        } else {
            this._noise(0.05, 0.058 * force, 390 + Math.random() * 190);
        }
    }

    // ---- Living ambience ----

    _initAmbience() {
        const ctx = this.ctx;
        const bus = ctx.createGain();
        const filter = ctx.createBiquadFilter();
        bus.gain.value = 0.001;
        filter.type = 'lowpass';
        filter.frequency.value = 12000;
        bus.connect(filter);
        filter.connect(this.masterGain);

        const makeNoiseLayer = (filterType) => {
            const source = ctx.createBufferSource();
            source.buffer = this._noiseBuffer(4);
            source.loop = true;
            const toneFilter = ctx.createBiquadFilter();
            toneFilter.type = filterType;
            const gain = ctx.createGain();
            gain.gain.value = 0.001;
            source.connect(toneFilter);
            toneFilter.connect(gain);
            gain.connect(bus);
            source.start();
            return { source, filter: toneFilter, gain };
        };

        const wind = makeNoiseLayer('bandpass');
        const texture = makeNoiseLayer('highpass');
        const drone = ctx.createOscillator();
        const droneGain = ctx.createGain();
        drone.type = 'sine';
        drone.frequency.value = 98;
        droneGain.gain.value = 0.001;
        drone.connect(droneGain);
        droneGain.connect(bus);
        drone.start();
        this.ambience = { bus, filter, wind, texture, drone, droneGain };
        this.nextWorldCallAt = ctx.currentTime + 12 + Math.random() * 10;
    }

    updateAmbience({ biome = 0, weather = 'clear', nightFactor = 0, underwater = false } = {}) {
        if (!this.ready || !this.ambience) return;
        const nowMs = performance.now();
        if (nowMs - this.lastAmbienceUpdate < 220) return;
        this.lastAmbienceUpdate = nowMs;
        const ctx = this.ctx;
        const now = ctx.currentTime;
        const profiles = [
            { wind: 620, windGain: 0.014, texture: 2800, textureGain: 0.004, drone: 98, call: [392, 587] },
            { wind: 430, windGain: 0.011, texture: 3200, textureGain: 0.011, drone: 82, call: [330, 494] },
            { wind: 920, windGain: 0.023, texture: 2400, textureGain: 0.004, drone: 110, call: [440, 659] },
            { wind: 1280, windGain: 0.026, texture: 3900, textureGain: 0.007, drone: 73, call: [523, 784] },
            { wind: 760, windGain: 0.021, texture: 1800, textureGain: 0.009, drone: 92, call: [294, 440] },
        ];
        const profile = profiles[biome] || profiles[0];
        const rain = weather === 'rain' ? 1 : 0;
        const arcane = weather === 'arcane' ? 1 : 0;
        const windGain = underwater ? 0.002 : profile.windGain + rain * 0.018;
        const textureGain = underwater ? 0.001 : profile.textureGain + rain * 0.028 + arcane * 0.008;
        const droneGain = underwater ? 0.014 : 0.004 + nightFactor * 0.008 + arcane * 0.009;
        const target = (param, value, speed = 1.3) => {
            param.cancelScheduledValues(now);
            param.setTargetAtTime(Math.max(0.001, value), now, speed);
        };
        target(this.ambience.bus.gain, underwater ? 0.62 : 1, 0.7);
        target(this.ambience.filter.frequency, underwater ? 420 : 12000, 0.35);
        target(this.ambience.wind.filter.frequency, underwater ? 180 : profile.wind + rain * 260, 0.8);
        target(this.ambience.wind.gain.gain, windGain, 1.2);
        target(this.ambience.texture.filter.frequency, profile.texture, 1.1);
        target(this.ambience.texture.gain.gain, textureGain, 1.2);
        target(this.ambience.drone.frequency, underwater ? 48 : profile.drone + arcane * 24, 1.8);
        target(this.ambience.droneGain.gain, droneGain, 1.4);

        if (!underwater && weather !== 'rain' && now >= this.nextWorldCallAt) {
            this._worldCall(profile.call, nightFactor);
            this.nextWorldCallAt = now + 18 + Math.random() * 24;
        }
    }

    _worldCall(frequencies, nightFactor) {
        if (!this.ready) return;
        const ctx = this.ctx;
        const now = ctx.currentTime;
        const panner = ctx.createStereoPanner?.();
        if (panner) panner.pan.value = Math.random() * 1.6 - 0.8;
        frequencies.forEach((frequency, index) => {
            const oscillator = ctx.createOscillator();
            const gain = ctx.createGain();
            oscillator.type = index ? 'sine' : 'triangle';
            oscillator.frequency.setValueAtTime(frequency * (0.92 + Math.random() * 0.12), now + index * 0.18);
            oscillator.frequency.exponentialRampToValueAtTime(frequency * 0.82, now + 1.5 + index * 0.18);
            gain.gain.setValueAtTime(0.001, now + index * 0.18);
            gain.gain.exponentialRampToValueAtTime(0.012 + nightFactor * 0.009, now + 0.35 + index * 0.18);
            gain.gain.exponentialRampToValueAtTime(0.001, now + 2.2 + index * 0.18);
            oscillator.connect(gain);
            if (panner) gain.connect(panner);
            else gain.connect(this.masterGain);
            oscillator.start(now + index * 0.18);
            oscillator.stop(now + 2.3 + index * 0.18);
        });
        if (panner) panner.connect(this.masterGain);
    }

    worldWhisper(biome = 0, resolved = false, pan = 0) {
        if (!this.ready || this.ctx.currentTime < this.nextEventWhisperAt) return false;
        const ctx = this.ctx;
        const now = ctx.currentTime;
        this.nextEventWhisperAt = now + (resolved ? 1.2 : 2.8);
        const roots = [220, 196, 246.94, 174.61, 207.65];
        const root = roots[biome] || roots[0];
        const bus = ctx.createGain();
        const panner = ctx.createStereoPanner?.();
        bus.gain.value = resolved ? 0.8 : 0.46;
        if (panner) {
            panner.pan.value = Math.max(-0.9, Math.min(0.9, Number(pan) || 0));
            bus.connect(panner);
            panner.connect(this.masterGain);
        } else {
            bus.connect(this.masterGain);
        }
        const ratios = resolved ? [1, 1.5, 2, 3] : [1, 1.5, 2];
        let finalOscillator = null;
        ratios.forEach((ratio, index) => {
            const oscillator = ctx.createOscillator();
            const gain = ctx.createGain();
            const start = now + index * 0.07;
            const duration = (resolved ? 1.55 : 0.88) + index * 0.08;
            oscillator.type = index % 2 ? 'sine' : 'triangle';
            oscillator.frequency.setValueAtTime(root * ratio * 0.72, start);
            oscillator.frequency.exponentialRampToValueAtTime(root * ratio * (resolved ? 1.08 : 0.92), start + duration);
            gain.gain.setValueAtTime(0.001, start);
            gain.gain.exponentialRampToValueAtTime((resolved ? 0.06 : 0.028) / (index + 1), start + 0.16);
            gain.gain.exponentialRampToValueAtTime(0.001, start + duration);
            oscillator.connect(gain);
            gain.connect(bus);
            oscillator.start(start);
            oscillator.stop(start + duration + 0.02);
            finalOscillator = oscillator;
        });
        finalOscillator?.addEventListener('ended', () => {
            bus.disconnect();
            panner?.disconnect();
        }, { once: true });
        return true;
    }

    /**
     * Play a short state-driven animal call. Sounds are generated on demand,
     * stereo-positioned, distance-attenuated and globally voice-limited.
     */
    creatureVoice({ id, type, state, biome = 0, distance = 0, pan = 0 } = {}) {
        if (!this.ready || !id || this.activeCreatureVoices >= this.creatureVoiceBudget) return false;
        if (!CREATURE_VOICE_STATES.has(state)) return false;

        const maxDistance = CREATURE_VOICE_DISTANCE[state] || 22;
        const safeDistance = Math.max(0, Number(distance) || 0);
        if (safeDistance >= maxDistance) return false;
        const attenuation = Math.pow(1 - safeDistance / maxDistance, 1.35);
        if (attenuation < 0.045) return false;

        const ctx = this.ctx;
        const now = ctx.currentTime;
        const key = `${id}:${state}`;
        if (now - (this.creatureVoiceCooldowns.get(key) ?? -Infinity) < (CREATURE_VOICE_COOLDOWN[state] || 4)) return false;
        this.creatureVoiceCooldowns.set(key, now);
        if (this.creatureVoiceCooldowns.size > 128) {
            for (const [entry, playedAt] of this.creatureVoiceCooldowns) {
                if (now - playedAt > 18) this.creatureVoiceCooldowns.delete(entry);
                if (this.creatureVoiceCooldowns.size <= 96) break;
            }
            while (this.creatureVoiceCooldowns.size > 96) {
                this.creatureVoiceCooldowns.delete(this.creatureVoiceCooldowns.keys().next().value);
            }
        }

        const voiceBus = ctx.createGain();
        voiceBus.gain.value = attenuation;
        const panner = ctx.createStereoPanner?.();
        if (panner) {
            panner.pan.value = Math.max(-0.92, Math.min(0.92, Number(pan) || 0));
            voiceBus.connect(panner);
            panner.connect(this.masterGain);
        } else {
            voiceBus.connect(this.masterGain);
        }

        const voiceSources = [];
        const addTone = (start, duration, from, to, volume, wave = 'sine') => {
            const oscillator = ctx.createOscillator();
            const gain = ctx.createGain();
            oscillator.type = wave;
            oscillator.frequency.setValueAtTime(Math.max(20, from), now + start);
            oscillator.frequency.exponentialRampToValueAtTime(Math.max(20, to), now + start + duration);
            gain.gain.setValueAtTime(0.001, now + start);
            gain.gain.exponentialRampToValueAtTime(Math.max(0.002, volume), now + start + Math.min(0.09, duration * 0.25));
            gain.gain.exponentialRampToValueAtTime(0.001, now + start + duration);
            oscillator.connect(gain);
            gain.connect(voiceBus);
            oscillator.start(now + start);
            oscillator.stop(now + start + duration + 0.02);
            voiceSources.push({ node: oscillator, endsAt: start + duration + 0.02 });
        };
        const addBreath = (duration, volume, frequency) => {
            const source = ctx.createBufferSource();
            const filter = ctx.createBiquadFilter();
            const gain = ctx.createGain();
            source.buffer = this._noiseBuffer(duration);
            filter.type = 'bandpass';
            filter.frequency.value = frequency;
            filter.Q.value = 2.4;
            gain.gain.setValueAtTime(Math.max(0.002, volume), now);
            gain.gain.exponentialRampToValueAtTime(0.001, now + duration);
            source.connect(filter);
            filter.connect(gain);
            gain.connect(voiceBus);
            source.start(now);
            voiceSources.push({ node: source, endsAt: duration });
        };

        const transpose = [1, 0.94, 1.1, 1.18, 1.04][biome] || 1;
        if (type === 'wolf' && state === 'howling') {
            addTone(0, 2.35, 128 * transpose, 238 * transpose, 0.075, 'triangle');
            addTone(0.16, 2.15, 258 * transpose, 182 * transpose, 0.025, 'sine');
        } else if (type === 'wolf' && (state === 'aggressive' || state === 'hunting')) {
            addBreath(0.48, 0.075, 185 * transpose);
            addTone(0, 0.52, 92 * transpose, 54 * transpose, 0.055, 'sawtooth');
        } else if (type === 'wolf' && state === 'watching') {
            addBreath(0.62, 0.035, 310 * transpose);
            addTone(0.08, 0.48, 118 * transpose, 92 * transpose, 0.026, 'triangle');
        } else if (type === 'guardian' && state === 'blessing') {
            [1, 1.5, 2].forEach((ratio, index) => {
                addTone(index * 0.08, 1.25 + index * 0.12, 220 * transpose * ratio, 330 * transpose * ratio, 0.055 / (index + 1), 'sine');
            });
        } else if (state === 'enchanted') {
            addTone(0, 0.8, 390 * transpose, 620 * transpose, 0.042, 'triangle');
            addTone(0.12, 0.92, 585 * transpose, 930 * transpose, 0.022, 'sine');
        } else if (state === 'grazing') {
            addBreath(0.28, 0.02, 1050);
            addTone(0.02, 0.18, 460 * transpose, 405 * transpose, 0.012, 'sine');
        } else {
            const curious = state === 'curious';
            addTone(0, 0.19, (curious ? 520 : 610) * transpose, (curious ? 760 : 840) * transpose, 0.032, 'sine');
            if (state === 'socializing') addTone(0.22, 0.16, 720 * transpose, 590 * transpose, 0.024, 'triangle');
        }

        if (!voiceSources.length) {
            voiceBus.disconnect();
            panner?.disconnect();
            return false;
        }
        this.activeCreatureVoices += 1;
        const finalSource = voiceSources.reduce((latest, source) => (
            source.endsAt > latest.endsAt ? source : latest
        ));
        finalSource.node.addEventListener('ended', () => {
            this.activeCreatureVoices = Math.max(0, this.activeCreatureVoices - 1);
            voiceBus.disconnect();
            panner?.disconnect();
        }, { once: true });
        return true;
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

    relicResonance() {
        if (!this.ready) return;
        const ctx = this.ctx;
        const now = ctx.currentTime;
        [196, 293.66, 440, 659.25].forEach((frequency, index) => {
            const oscillator = ctx.createOscillator();
            const gain = ctx.createGain();
            oscillator.type = index % 2 ? 'sine' : 'triangle';
            oscillator.frequency.setValueAtTime(frequency * 0.72, now + index * 0.055);
            oscillator.frequency.exponentialRampToValueAtTime(frequency, now + 0.7 + index * 0.055);
            gain.gain.setValueAtTime(0.001, now + index * 0.055);
            gain.gain.exponentialRampToValueAtTime(0.095 / (index + 1), now + 0.12 + index * 0.055);
            gain.gain.exponentialRampToValueAtTime(0.001, now + 1.2 + index * 0.08);
            oscillator.connect(gain);
            gain.connect(this.masterGain);
            oscillator.start(now + index * 0.055);
            oscillator.stop(now + 1.35 + index * 0.08);
        });
        this._noise(0.65, 0.035, 4200, 'highpass');
    }

    secretAwakening(biome = 0) {
        if (!this.ready) return;
        const ctx = this.ctx;
        const now = ctx.currentTime;
        const roots = [220, 196, 246.94, 174.61, 207.65];
        const root = roots[biome] || roots[0];
        const panner = ctx.createStereoPanner?.();
        [1, 1.5, 2, 3].forEach((ratio, index) => {
            const oscillator = ctx.createOscillator();
            const gain = ctx.createGain();
            oscillator.type = index % 2 ? 'sine' : 'triangle';
            oscillator.frequency.setValueAtTime(root * ratio * 0.72, now + index * 0.075);
            oscillator.frequency.exponentialRampToValueAtTime(root * ratio, now + 0.8 + index * 0.075);
            gain.gain.setValueAtTime(0.001, now + index * 0.075);
            gain.gain.exponentialRampToValueAtTime(0.075 / (index + 1), now + 0.22 + index * 0.075);
            gain.gain.exponentialRampToValueAtTime(0.001, now + 2.1 + index * 0.11);
            oscillator.connect(gain);
            if (panner) gain.connect(panner);
            else gain.connect(this.masterGain);
            oscillator.start(now + index * 0.075);
            oscillator.stop(now + 2.25 + index * 0.11);
        });
        if (panner) {
            panner.pan.setValueAtTime(-0.55, now);
            panner.pan.linearRampToValueAtTime?.(0.55, now + 1.7);
            panner.connect(this.masterGain);
        }
        this._noise(0.9, 0.026, 5200, 'highpass');
    }
}

export const audio = new GameAudio();
