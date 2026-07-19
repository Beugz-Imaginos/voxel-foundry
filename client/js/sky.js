/**
 * Sky and lighting manager for day/night cycle.
 * Maps world time (0-1) to sky color, fog, sun position, and light intensities.
 *
 * Time mapping:
 *   0.0  = midnight
 *   0.25 = sunrise
 *   0.5  = noon
 *   0.75 = sunset
 *   1.0  = midnight (wraps)
 */

import * as THREE from 'three';

// Keyframe table: time -> visual parameters
const TIME_KEYS = [
    { t: 0.00, sky: 0x05071f, fog: 0x0b1232, sun: 0x6f8fff, sunI: 0.11, hemiI: 0.18, ambI: 0.16, fillI: 0.06, fogD: 0.009 },
    { t: 0.20, sky: 0x11173c, fog: 0x17234d, sun: 0x7f9fff, sunI: 0.17, hemiI: 0.24, ambI: 0.13, fillI: 0.09, fogD: 0.008 },
    { t: 0.25, sky: 0xb95c69, fog: 0xa65758, sun: 0xffa65f, sunI: 0.52, hemiI: 0.38, ambI: 0.08, fillI: 0.16, fogD: 0.0055 },
    { t: 0.30, sky: 0x638fbd, fog: 0x698fad, sun: 0xffe2bd, sunI: 0.78, hemiI: 0.50, ambI: 0.08, fillI: 0.21, fogD: 0.0036 },
    { t: 0.50, sky: 0x6aa4d4, fog: 0x709cba, sun: 0xffebce, sunI: 0.92, hemiI: 0.55, ambI: 0.08, fillI: 0.22, fogD: 0.0034 },
    { t: 0.70, sky: 0x638fbd, fog: 0x698fad, sun: 0xffe2bd, sunI: 0.78, hemiI: 0.50, ambI: 0.08, fillI: 0.21, fogD: 0.0036 },
    { t: 0.75, sky: 0xc65a48, fog: 0xa74b45, sun: 0xff8647, sunI: 0.52, hemiI: 0.38, ambI: 0.08, fillI: 0.16, fogD: 0.0055 },
    { t: 0.80, sky: 0x161d48, fog: 0x1c2853, sun: 0x738dd4, sunI: 0.20, hemiI: 0.25, ambI: 0.13, fillI: 0.09, fogD: 0.008 },
    { t: 1.00, sky: 0x05071f, fog: 0x0b1232, sun: 0x6f8fff, sunI: 0.11, hemiI: 0.18, ambI: 0.16, fillI: 0.06, fogD: 0.009 },
];

const _c1 = new THREE.Color();
const _c2 = new THREE.Color();
const _tmp = new THREE.Color();

function lerpColor(out, hex1, hex2, alpha) {
    _c1.setHex(hex1);
    _c2.setHex(hex2);
    out.copy(_c1).lerp(_c2, alpha);
}

function lerp(a, b, t) {
    return a + (b - a) * t;
}

function sampleKeys(time) {
    let low = TIME_KEYS[0];
    let high = TIME_KEYS[TIME_KEYS.length - 1];

    for (let i = 0; i < TIME_KEYS.length - 1; i++) {
        if (time >= TIME_KEYS[i].t && time <= TIME_KEYS[i + 1].t) {
            low = TIME_KEYS[i];
            high = TIME_KEYS[i + 1];
            break;
        }
    }

    const range = high.t - low.t;
    const alpha = range > 0 ? (time - low.t) / range : 0;
    return { low, high, alpha };
}


export class SkyManager {
    constructor(scene, sunLight, hemiLight, fillLight, ambientLight) {
        this.scene = scene;
        this.sunLight = sunLight;
        this.hemiLight = hemiLight;
        this.fillLight = fillLight;
        this.ambientLight = ambientLight;

        this.enabled = false;
        this.suppressFogUpdate = false;
        this.targetTime = 0.5;
        this.currentTime = 0.5;
        this.lerpSpeed = 3.0;
        this.nightFactor = 0; // 0 = full day, 1 = full night


    }

    setEnabled(enabled) {
        this.enabled = enabled;
    }

    setTime(serverTime) {
        this.targetTime = serverTime;
    }

    update(dt) {
        if (!this.enabled) {
            return;
        }

        // Smooth interpolation toward server time (handles wrap-around)
        let diff = this.targetTime - this.currentTime;
        if (diff > 0.5) diff -= 1.0;
        if (diff < -0.5) diff += 1.0;
        this.currentTime = (this.currentTime + diff * this.lerpSpeed * dt) % 1.0;
        if (this.currentTime < 0) this.currentTime += 1.0;

        const { low, high, alpha } = sampleKeys(this.currentTime);

        // Sky color and fog (skip if underwater overlay is active)
        if (!this.suppressFogUpdate) {
            lerpColor(_tmp, low.sky, high.sky, alpha);
            this.scene.background.copy(_tmp);

            lerpColor(_tmp, low.fog, high.fog, alpha);
            this.scene.fog.color.copy(_tmp);

            // Fog density (very light during day, denser at night)
            this.scene.fog.density = lerp(low.fogD, high.fogD, alpha);
        }

        // Night factor: 1.0 at night, 0.0 during day, smooth transitions
        const t = this.currentTime;
        if (t < 0.20 || t > 0.80) {
            this.nightFactor = 1.0;
        } else if (t < 0.30) {
            this.nightFactor = 1.0 - (t - 0.20) / 0.10;
        } else if (t > 0.70) {
            this.nightFactor = (t - 0.70) / 0.10;
        } else {
            this.nightFactor = 0;
        }

        // Sun light color and intensity
        lerpColor(_tmp, low.sun, high.sun, alpha);
        this.sunLight.color.copy(_tmp);
        this.sunLight.intensity = lerp(low.sunI, high.sunI, alpha);

        // Sun position: arc across the sky
        const sunAngle = this.currentTime * Math.PI * 2;
        this.sunLight.position.set(
            Math.cos(sunAngle * 0.3) * 60,
            Math.sin(sunAngle) * 120,
            Math.cos(sunAngle) * 40
        );

        // Hemisphere light
        this.hemiLight.intensity = lerp(low.hemiI, high.hemiI, alpha);

        // Fill light
        this.fillLight.intensity = lerp(low.fillI, high.fillI, alpha);

        // Ambient (stronger at night for base visibility)
        this.ambientLight.intensity = lerp(low.ambI, high.ambI, alpha);


    }
}
