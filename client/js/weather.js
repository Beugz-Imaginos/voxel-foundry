import * as THREE from 'three';
import {
    BIOME_PLAINS, BIOME_FOREST, BIOME_HILLS, BIOME_MOUNTAINS, BIOME_DESERT,
} from './constants.js';

const WEATHER = [
    { until: 0.42, id: 'clear', label: 'Ciel clair' },
    { until: 0.60, id: 'mist', label: 'Brume des anciens' },
    { until: 0.82, id: 'rain', label: 'Pluie argentée' },
    { until: 1.01, id: 'arcane', label: 'Poussière arcanique' },
];

const BIOME_WEATHER = {
    [BIOME_PLAINS]: { color: 0xffd477, opacity: 0.055, size: 0.10, motion: 'rise' },
    [BIOME_FOREST]: { color: 0x72ffd2, opacity: 0.11, size: 0.13, motion: 'rise' },
    [BIOME_HILLS]: { color: 0xb48cff, opacity: 0.075, size: 0.12, motion: 'drift' },
    [BIOME_MOUNTAINS]: { color: 0xd5f3ff, opacity: 0.12, size: 0.10, motion: 'fall' },
    [BIOME_DESERT]: { color: 0xffaa62, opacity: 0.10, size: 0.11, motion: 'wind' },
};

const WEATHER_DYNAMICS = {
    clear: { wind: 0.34, moisture: 0.08, arcane: 0 },
    mist: { wind: 0.14, moisture: 0.72, arcane: 0.08 },
    rain: { wind: 0.92, moisture: 1, arcane: 0.04 },
    arcane: { wind: 0.48, moisture: 0.18, arcane: 1 },
};

/** Lightweight synchronized fantasy weather driven by shared world time. */
export class FantasyWeather {
    constructor(scene, camera) {
        this.scene = scene;
        this.camera = camera;
        this.state = WEATHER[0];
        this.biome = BIOME_PLAINS;
        this.colorTarget = new THREE.Color(BIOME_WEATHER[BIOME_PLAINS].color);
        this.group = new THREE.Points(
            this._geometry(520),
            new THREE.PointsMaterial({
                color: 0x9fdfff, size: 0.12, transparent: true,
                opacity: 0, depthWrite: false, blending: THREE.NormalBlending,
            }),
        );
        this.group.frustumCulled = false;
        this.scene.add(this.group);
    }

    setBiome(biome) {
        if (BIOME_WEATHER[biome]) this.biome = biome;
    }

    _geometry(count) {
        const positions = new Float32Array(count * 3);
        const speeds = new Float32Array(count);
        for (let i = 0; i < count; i++) {
            positions[i * 3] = (Math.random() - 0.5) * 70;
            positions[i * 3 + 1] = Math.random() * 34 - 5;
            positions[i * 3 + 2] = (Math.random() - 0.5) * 70;
            speeds[i] = 5 + Math.random() * 8;
        }
        const geometry = new THREE.BufferGeometry();
        geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
        geometry.setAttribute('speed', new THREE.BufferAttribute(speeds, 1));
        return geometry;
    }

    setTime(worldTime) {
        const normalized = ((Number(worldTime) || 0) % 1 + 1) % 1;
        const next = WEATHER.find((entry) => normalized < entry.until) || WEATHER[0];
        if (next.id === this.state.id) return;
        this.state = next;
        const indicator = document.getElementById('weather-indicator');
        if (indicator) indicator.textContent = next.label;
    }

    getEnvironmentState() {
        const dynamics = WEATHER_DYNAMICS[this.state.id] || WEATHER_DYNAMICS.clear;
        return {
            id: this.state.id,
            wind: dynamics.wind,
            moisture: dynamics.moisture,
            arcane: dynamics.arcane,
        };
    }

    update(dt, elapsed) {
        const profile = BIOME_WEATHER[this.biome] || BIOME_WEATHER[BIOME_PLAINS];
        const eventColors = { rain: 0x94cfff, arcane: 0xc287ff };
        this.colorTarget.setHex(eventColors[this.state.id] || profile.color);
        this.group.material.color.lerp(this.colorTarget, Math.min(1, dt * 1.4));
        this.group.material.opacity = this.state.id === 'arcane'
            ? 0.68
            : this.state.id === 'rain' ? 0.46 : profile.opacity;
        this.group.material.size = this.state.id === 'arcane' ? 0.16 : profile.size;
        this.group.position.set(this.camera.position.x, this.camera.position.y + 4, this.camera.position.z);
        const positions = this.group.geometry.attributes.position.array;
        const speeds = this.group.geometry.attributes.speed.array;
        for (let i = 0; i < speeds.length; i++) {
            const offset = i * 3;
            if (this.state.id === 'rain') {
                positions[offset + 1] -= speeds[i] * dt * 1.7;
            } else if (this.state.id === 'arcane') {
                positions[offset + 1] -= speeds[i] * dt * 0.35;
                positions[offset] += Math.sin(elapsed * 1.8 + i) * dt * 0.6;
            } else if (profile.motion === 'fall') {
                positions[offset + 1] -= speeds[i] * dt * 0.24;
                positions[offset] += Math.sin(elapsed * 0.7 + i) * dt * 0.18;
            } else if (profile.motion === 'wind') {
                positions[offset] += speeds[i] * dt * 0.28;
                positions[offset + 1] += Math.sin(elapsed + i) * dt * 0.12;
            } else {
                positions[offset + 1] += speeds[i] * dt * 0.055;
                positions[offset] += Math.sin(elapsed * 0.45 + i) * dt * (profile.motion === 'drift' ? 0.32 : 0.12);
            }
            if (positions[offset + 1] < -8) positions[offset + 1] = 28;
            if (positions[offset + 1] > 28) positions[offset + 1] = -8;
            if (positions[offset] > 35) positions[offset] = -35;
        }
        this.group.geometry.attributes.position.needsUpdate = true;
        if (this.state.id === 'mist') this.scene.fog.density = Math.max(this.scene.fog.density, 0.016);
        if (this.state.id === 'rain') this.scene.fog.density = Math.max(this.scene.fog.density, 0.011);
        if (this.state.id === 'arcane') this.scene.fog.color.lerp(new THREE.Color(0x463266), 0.05);
    }
}
