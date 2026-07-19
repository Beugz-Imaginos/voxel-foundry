/**
 * Biome-aware environmental life: pollen, spores, fireflies, frost motes,
 * sand embers and short-lived particles disturbed by footsteps or relic waves.
 */

import * as THREE from 'three';
import {
    BIOME_PLAINS, BIOME_FOREST, BIOME_HILLS, BIOME_MOUNTAINS, BIOME_DESERT,
} from './constants.js';

const AMBIENT_COUNT = 192;
const GLOW_COUNT = 52;
const BURST_COUNT = 56;
const FIELD_RADIUS = 27;

const BIOME_EFFECTS = {
    [BIOME_PLAINS]: {
        ambient: 0xffd982, glow: 0x9effdc, trail: 0xd5ef8c,
        motion: 'rise', ambientOpacity: 0.20, glowOpacity: 0.42, drift: 0.34,
    },
    [BIOME_FOREST]: {
        ambient: 0x79f2bd, glow: 0x60ffe1, trail: 0x7ee8a6,
        motion: 'spore', ambientOpacity: 0.27, glowOpacity: 0.72, drift: 0.22,
    },
    [BIOME_HILLS]: {
        ambient: 0xc39aff, glow: 0x9b70ff, trail: 0xc19afd,
        motion: 'drift', ambientOpacity: 0.22, glowOpacity: 0.58, drift: 0.48,
    },
    [BIOME_MOUNTAINS]: {
        ambient: 0xd8f7ff, glow: 0x72dcff, trail: 0xb8efff,
        motion: 'fall', ambientOpacity: 0.28, glowOpacity: 0.52, drift: 0.30,
    },
    [BIOME_DESERT]: {
        ambient: 0xffbd69, glow: 0xff8d4a, trail: 0xe9a758,
        motion: 'wind', ambientOpacity: 0.24, glowOpacity: 0.35, drift: 0.72,
    },
};

function createMoteTexture(core = false) {
    const canvas = document.createElement('canvas');
    canvas.width = 64;
    canvas.height = 64;
    const ctx = canvas.getContext('2d');
    const gradient = ctx.createRadialGradient(32, 32, core ? 1 : 3, 32, 32, 30);
    gradient.addColorStop(0, 'rgba(255,255,255,1)');
    gradient.addColorStop(core ? 0.16 : 0.08, 'rgba(255,255,255,.95)');
    gradient.addColorStop(core ? 0.42 : 0.30, 'rgba(255,255,255,.34)');
    gradient.addColorStop(1, 'rgba(255,255,255,0)');
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, 64, 64);
    const texture = new THREE.CanvasTexture(canvas);
    texture.colorSpace = THREE.SRGBColorSpace;
    texture.needsUpdate = true;
    return texture;
}

function makeCloud(count, texture, size, additive = false) {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array(count * 3), 3));
    const material = new THREE.PointsMaterial({
        map: texture,
        color: 0xffffff,
        size,
        transparent: true,
        opacity: 0,
        alphaTest: additive ? 0.01 : 0.035,
        depthWrite: false,
        blending: additive ? THREE.AdditiveBlending : THREE.NormalBlending,
        fog: true,
        sizeAttenuation: true,
    });
    const points = new THREE.Points(geometry, material);
    points.frustumCulled = false;
    points.renderOrder = additive ? 4 : 2;
    return points;
}

export class EnvironmentFx {
    constructor(scene, camera) {
        this.scene = scene;
        this.camera = camera;
        this.biome = BIOME_PLAINS;
        this.ambientTarget = new THREE.Color(BIOME_EFFECTS[BIOME_PLAINS].ambient);
        this.glowTarget = new THREE.Color(BIOME_EFFECTS[BIOME_PLAINS].glow);
        this.ambient = makeCloud(AMBIENT_COUNT, createMoteTexture(false), 0.15, false);
        this.glow = makeCloud(GLOW_COUNT, createMoteTexture(true), 0.32, true);
        this.ambient.material.color.copy(this.ambientTarget);
        this.glow.material.color.copy(this.glowTarget);
        this.scene.add(this.ambient, this.glow);

        this.ambientSpeed = new Float32Array(AMBIENT_COUNT);
        this.ambientPhase = new Float32Array(AMBIENT_COUNT);
        this.glowSpeed = new Float32Array(GLOW_COUNT);
        this.glowPhase = new Float32Array(GLOW_COUNT);
        this._seedCloud(this.ambient, this.ambientSpeed, this.ambientPhase, AMBIENT_COUNT, false);
        this._seedCloud(this.glow, this.glowSpeed, this.glowPhase, GLOW_COUNT, true);

        this.burstTexture = createMoteTexture(true);
        this.bursts = [];
        for (let i = 0; i < BURST_COUNT; i++) {
            const material = new THREE.SpriteMaterial({
                map: this.burstTexture,
                color: 0xffffff,
                transparent: true,
                opacity: 0,
                depthWrite: false,
                blending: THREE.AdditiveBlending,
                fog: true,
            });
            const sprite = new THREE.Sprite(material);
            sprite.visible = false;
            sprite.renderOrder = 5;
            this.scene.add(sprite);
            this.bursts.push({ sprite, velocity: new THREE.Vector3(), life: 0, maxLife: 1 });
        }
        this._burstCursor = 0;
        this._lastContext = null;
    }

    _seedCloud(points, speeds, phases, count, glow) {
        const positions = points.geometry.attributes.position.array;
        for (let i = 0; i < count; i++) {
            const offset = i * 3;
            const radius = Math.sqrt(Math.random()) * FIELD_RADIUS;
            const angle = Math.random() * Math.PI * 2;
            positions[offset] = this.camera.position.x + Math.cos(angle) * radius;
            positions[offset + 1] = this.camera.position.y - 3 + Math.random() * (glow ? 9 : 17);
            positions[offset + 2] = this.camera.position.z + Math.sin(angle) * radius;
            speeds[i] = 0.35 + Math.random() * (glow ? 0.65 : 1.1);
            phases[i] = Math.random() * Math.PI * 2;
        }
        points.geometry.attributes.position.needsUpdate = true;
    }

    _reseedParticle(positions, offset, glow = false) {
        const radius = 9 + Math.random() * (FIELD_RADIUS - 9);
        const angle = Math.random() * Math.PI * 2;
        positions[offset] = this.camera.position.x + Math.cos(angle) * radius;
        positions[offset + 1] = this.camera.position.y - 3 + Math.random() * (glow ? 9 : 17);
        positions[offset + 2] = this.camera.position.z + Math.sin(angle) * radius;
    }

    disturb(position, velocity, biome = this.biome, intensity = 1) {
        const profile = BIOME_EFFECTS[biome] || BIOME_EFFECTS[BIOME_PLAINS];
        const count = Math.max(2, Math.round(4 + intensity * 3));
        const horizontalSpeed = Math.hypot(velocity?.x || 0, velocity?.z || 0);
        for (let i = 0; i < count; i++) {
            const angle = Math.random() * Math.PI * 2;
            const speed = 0.35 + Math.random() * (0.8 + horizontalSpeed * 0.035);
            this._emitBurst(
                position.x + (Math.random() - 0.5) * 0.75,
                position.y + 0.08 + Math.random() * 0.22,
                position.z + (Math.random() - 0.5) * 0.75,
                profile.trail,
                Math.cos(angle) * speed - (velocity?.x || 0) * 0.025,
                0.35 + Math.random() * 0.75,
                Math.sin(angle) * speed - (velocity?.z || 0) * 0.025,
                0.65 + Math.random() * 0.65,
                0.09 + Math.random() * 0.12,
            );
        }
    }

    pulse(origin, radius = 28, biome = this.biome) {
        const profile = BIOME_EFFECTS[biome] || BIOME_EFFECTS[BIOME_PLAINS];
        const count = 32;
        for (let i = 0; i < count; i++) {
            const angle = (i / count) * Math.PI * 2 + Math.random() * 0.12;
            const speed = 2.2 + Math.random() * 2.0;
            const startRadius = 0.8 + Math.random() * 1.6;
            this._emitBurst(
                origin.x + Math.cos(angle) * startRadius,
                origin.y + 0.22 + Math.random() * 0.75,
                origin.z + Math.sin(angle) * startRadius,
                i % 3 === 0 ? 0xb779ff : profile.glow,
                Math.cos(angle) * speed,
                0.3 + Math.random() * 0.9,
                Math.sin(angle) * speed,
                1.15 + Math.min(0.8, radius / 40) + Math.random() * 0.45,
                0.13 + Math.random() * 0.17,
            );
        }
    }

    _emitBurst(x, y, z, color, vx, vy, vz, life, size) {
        const burst = this.bursts[this._burstCursor];
        this._burstCursor = (this._burstCursor + 1) % this.bursts.length;
        burst.life = life;
        burst.maxLife = life;
        burst.velocity.set(vx, vy, vz);
        burst.sprite.position.set(x, y, z);
        burst.sprite.material.color.setHex(color);
        burst.sprite.material.opacity = 0.95;
        burst.sprite.scale.setScalar(size);
        burst.sprite.visible = true;
    }

    update(dt, elapsed, context) {
        this._lastContext = context;
        const biome = BIOME_EFFECTS[context.biome] ? context.biome : BIOME_PLAINS;
        const profile = BIOME_EFFECTS[biome];
        this.biome = biome;
        this.ambientTarget.setHex(context.weather.id === 'arcane' ? 0xc99bff : profile.ambient);
        this.glowTarget.setHex(context.weather.id === 'arcane' ? 0xae77ff : profile.glow);
        this.ambient.material.color.lerp(this.ambientTarget, Math.min(1, dt * 1.5));
        this.glow.material.color.lerp(this.glowTarget, Math.min(1, dt * 1.9));

        const reduced = Boolean(context.reducedMotion);
        const hidden = Boolean(context.underwater);
        const rainSuppression = context.weather.id === 'rain' ? 0.34 : 1;
        const mistBoost = context.weather.id === 'mist' ? 1.22 : 1;
        const arcaneBoost = context.weather.id === 'arcane' ? 1.55 : 1;
        const targetAmbientOpacity = hidden ? 0 : profile.ambientOpacity * rainSuppression * mistBoost * arcaneBoost;
        const targetGlowOpacity = hidden ? 0 : profile.glowOpacity
            * (0.18 + context.nightFactor * 0.82)
            * (context.weather.id === 'rain' ? 0.7 : arcaneBoost);
        this.ambient.material.opacity += (targetAmbientOpacity - this.ambient.material.opacity) * Math.min(1, dt * 2.4);
        this.glow.material.opacity += (targetGlowOpacity - this.glow.material.opacity) * Math.min(1, dt * 2.8);
        this.ambient.material.size = (biome === BIOME_MOUNTAINS ? 0.115 : 0.15) * (reduced ? 0.85 : 1);
        this.glow.material.size = (biome === BIOME_FOREST ? 0.36 : 0.30) * (1 + context.nightFactor * 0.18);
        this.ambient.geometry.setDrawRange(0, reduced ? Math.floor(AMBIENT_COUNT * 0.48) : AMBIENT_COUNT);
        this.glow.geometry.setDrawRange(0, reduced ? Math.floor(GLOW_COUNT * 0.55) : GLOW_COUNT);

        const motionScale = reduced ? 0 : 1;
        this._updateCloud(this.ambient, this.ambientSpeed, this.ambientPhase, dt, elapsed, profile, context, false, motionScale);
        this._updateCloud(this.glow, this.glowSpeed, this.glowPhase, dt, elapsed, profile, context, true, motionScale);
        this._updateBursts(dt, reduced ? 0 : 1);
    }

    _updateCloud(points, speeds, phases, dt, elapsed, profile, context, glow, motionScale) {
        const positions = points.geometry.attributes.position.array;
        const count = speeds.length;
        const wind = context.weather.wind * profile.drift;
        for (let i = 0; i < count; i++) {
            const offset = i * 3;
            const speed = speeds[i];
            const phase = phases[i];
            const curlX = Math.sin(elapsed * (glow ? 0.8 : 0.42) + phase) * dt;
            const curlZ = Math.cos(elapsed * (glow ? 0.62 : 0.35) + phase * 1.3) * dt;
            positions[offset] += (curlX * (glow ? 0.33 : 0.18) + wind * dt) * motionScale;
            positions[offset + 2] += curlZ * (glow ? 0.28 : 0.14) * motionScale;

            if (glow) {
                positions[offset + 1] += Math.sin(elapsed * 1.15 + phase) * dt * 0.16 * motionScale;
            } else if (profile.motion === 'fall') {
                positions[offset + 1] -= speed * dt * 0.72 * motionScale;
            } else if (profile.motion === 'wind') {
                positions[offset] += speed * dt * 0.82 * motionScale;
                positions[offset + 1] += Math.sin(elapsed + phase) * dt * 0.09 * motionScale;
            } else {
                positions[offset + 1] += speed * dt * (profile.motion === 'spore' ? 0.13 : 0.08) * motionScale;
            }

            const dx = positions[offset] - this.camera.position.x;
            const dz = positions[offset + 2] - this.camera.position.z;
            const dy = positions[offset + 1] - this.camera.position.y;
            const radialSq = dx * dx + dz * dz;
            if (radialSq > FIELD_RADIUS * FIELD_RADIUS || dy < -5 || dy > (glow ? 8 : 15)) {
                this._reseedParticle(positions, offset, glow);
            }
        }
        points.geometry.attributes.position.needsUpdate = true;
    }

    _updateBursts(dt, motionScale) {
        for (const burst of this.bursts) {
            if (burst.life <= 0) continue;
            burst.life -= dt;
            if (burst.life <= 0) {
                burst.sprite.visible = false;
                burst.sprite.material.opacity = 0;
                continue;
            }
            burst.velocity.multiplyScalar(Math.exp(-1.35 * dt));
            burst.velocity.y += 0.18 * dt;
            burst.sprite.position.addScaledVector(burst.velocity, dt * motionScale);
            const progress = burst.life / burst.maxLife;
            const fadeIn = Math.min(1, (1 - progress) * 10);
            const fadeOut = Math.min(1, progress * 2.2);
            burst.sprite.material.opacity = fadeIn * fadeOut * 0.92;
            burst.sprite.scale.multiplyScalar(1 + dt * 0.26);
        }
    }
}
