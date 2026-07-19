import * as THREE from 'three';
import { clientWorld } from './world.js';
import {
    BLOCK_RUNE_STONE, BLOCK_ARCANE_CRYSTAL,
    BLOCK_MOONSTONE, BLOCK_LUMINOUS_BRICK,
    BIOME_PLAINS, BIOME_FOREST, BIOME_HILLS, BIOME_MOUNTAINS, BIOME_DESERT,
} from './constants.js';

const DISCOVERIES = {
    [BLOCK_ARCANE_CRYSTAL]: ['Résonance arcanique', 'Un bosquet de cristaux pulse dans les environs.'],
    [BLOCK_MOONSTONE]: ['Vestige lunaire', 'Les pierres d’un ancien sanctuaire répondent à votre présence.'],
    [BLOCK_LUMINOUS_BRICK]: ['Flamme ancienne', 'Une architecture oubliée éclaire encore le monde.'],
    [BLOCK_RUNE_STONE]: ['Runes éveillées', 'Des marques très anciennes affleurent dans le paysage.'],
};

const LORE = {
    [BLOCK_ARCANE_CRYSTAL]: 'Le cristal conserve une pulsation plus ancienne que la forge elle-m\u00eame.',
    [BLOCK_MOONSTONE]: 'La pierre refl\u00e8te un ciel disparu et indique la direction des anciens ateliers.',
    [BLOCK_LUMINOUS_BRICK]: 'Une chaleur sans flamme circule encore entre les briques scell\u00e9es.',
    [BLOCK_RUNE_STONE]: 'Les glyphes d\u00e9crivent un serment : cr\u00e9er, prot\u00e9ger, transmettre.',
};

const BIOME_RELICS = {
    [BIOME_PLAINS]: {
        title: 'Cercle des Veilleurs',
        lore: 'Ces pierres guidaient les voyageurs entre les ateliers de la Forge, bien avant les portails.',
    },
    [BIOME_FOREST]: {
        title: 'Sanctuaire verdoyant',
        lore: 'Les racines ont appris les glyphes et protègent encore la braise arcanique cachée sous la canopée.',
    },
    [BIOME_HILLS]: {
        title: 'Cairn des vents',
        lore: 'Chaque pierre dévie un souffle différent. Ensemble, elles murmurent la route des îles célestes.',
    },
    [BIOME_MOUNTAINS]: {
        title: 'Balise de l’orage',
        lore: 'La couronne cristalline capture la foudre froide et l’envoie aux forges enfouies dans la montagne.',
    },
    [BIOME_DESERT]: {
        title: 'Porte solaire',
        lore: 'À midi, son disque de lumière révèle les traces d’une cité ensevelie sous les dunes de braise.',
    },
};

const RELIC_COLORS = [0x4ee8ff, 0xa277ff, 0xffc66d];
const BIOME_PULSE_COLORS = {
    [BIOME_PLAINS]: 0xffd36a,
    [BIOME_FOREST]: 0x57f6c7,
    [BIOME_HILLS]: 0xb47cff,
    [BIOME_MOUNTAINS]: 0x68eaff,
    [BIOME_DESERT]: 0xff713d,
};

function glowTexture() {
    const canvas = document.createElement('canvas');
    canvas.width = 48;
    canvas.height = 48;
    const context = canvas.getContext('2d');
    const gradient = context.createRadialGradient(24, 24, 0, 24, 24, 23);
    gradient.addColorStop(0, 'rgba(255,255,255,1)');
    gradient.addColorStop(0.22, 'rgba(255,255,255,.82)');
    gradient.addColorStop(0.62, 'rgba(255,255,255,.18)');
    gradient.addColorStop(1, 'rgba(255,255,255,0)');
    context.fillStyle = gradient;
    context.fillRect(0, 0, 48, 48);
    const texture = new THREE.CanvasTexture(canvas);
    texture.colorSpace = THREE.SRGBColorSpace;
    return texture;
}

export class DiscoverySystem {
    constructor(scene, camera) {
        this.scene = scene;
        this.camera = camera;
        this.seen = new Set();
        this.nextScanAt = 0;
        this.hideTimer = null;
        this.banner = document.getElementById('discovery-banner');
        this.lights = [
            new THREE.PointLight(0x50bfff, 0, 18, 2),
            new THREE.PointLight(0x42dcff, 0, 16, 2),
            new THREE.PointLight(0xffb84d, 0, 16, 2),
        ];
        this.lightTargets = [0, 0, 0];
        this.lights.forEach((light) => scene.add(light));
        this.lanternLights = [
            new THREE.PointLight(0xffb657, 0, 14, 2),
            new THREE.PointLight(0xffc66d, 0, 13, 2),
        ];
        this.lanternTargets = [0, 0];
        this.lanternLights.forEach((light) => scene.add(light));
        this.glowTexture = glowTexture();
        this.auras = RELIC_COLORS.map((color, index) => this._createAura(color, index));
        this.pulse = this._createPulse();
        this.pulseAge = Infinity;
        this.lastElapsed = 0;
        this.resonanceUntil = 0;
        this.resonanceStrength = 0;
        this.resonanceStatus = document.getElementById('resonance-status');
        this.worldPulses = [];
        this.revealBeacons = [];
        this.auras.forEach((aura) => scene.add(aura));
        scene.add(this.pulse);
    }

    _createAura(color, salt) {
        const positions = new Float32Array(24 * 3);
        const phases = new Float32Array(24);
        for (let i = 0; i < 24; i++) {
            const phase = (i * 2.399963 + salt * 1.7) % (Math.PI * 2);
            const radius = 0.35 + ((i * 17 + salt * 5) % 13) / 13 * 1.45;
            positions[i * 3] = Math.cos(phase) * radius;
            positions[i * 3 + 1] = ((i * 11 + salt * 7) % 19) / 19 * 3.2 - 0.4;
            positions[i * 3 + 2] = Math.sin(phase) * radius;
            phases[i] = phase;
        }
        const geometry = new THREE.BufferGeometry();
        geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
        geometry.setAttribute('phase', new THREE.BufferAttribute(phases, 1));
        const material = new THREE.PointsMaterial({
            map: this.glowTexture,
            color,
            size: 0.28,
            transparent: true,
            opacity: 0,
            depthWrite: false,
            blending: THREE.AdditiveBlending,
        });
        const aura = new THREE.Points(geometry, material);
        aura.userData.basePositions = positions.slice();
        aura.frustumCulled = false;
        return aura;
    }

    _createPulse() {
        const group = new THREE.Group();
        for (let i = 0; i < 3; i++) {
            const ring = new THREE.Mesh(
                new THREE.RingGeometry(0.82 + i * 0.18, 0.91 + i * 0.18, 64),
                new THREE.MeshBasicMaterial({
                    color: RELIC_COLORS[i],
                    transparent: true,
                    opacity: 0,
                    depthWrite: false,
                    side: THREE.DoubleSide,
                    blending: THREE.AdditiveBlending,
                }),
            );
            ring.rotation.x = -Math.PI / 2;
            ring.position.y = 0.05 + i * 0.16;
            group.add(ring);
        }
        group.visible = false;
        return group;
    }

    update(elapsed, nightFactor = 0) {
        const dt = Math.min(0.05, Math.max(0, elapsed - this.lastElapsed));
        this.lastElapsed = elapsed;
        this._updateWorldEffects(dt, elapsed);
        const remaining = Math.max(0, this.resonanceUntil - elapsed);
        this.resonanceStrength = Math.min(1, remaining / 3);
        if (this.resonanceStatus) {
            this.resonanceStatus.hidden = remaining <= 0;
            if (remaining > 0) this.resonanceStatus.textContent = `\u25c8 Vision arcanique \u00b7 ${Math.ceil(remaining)} s`;
        }
        this.lights.forEach((light, index) => {
            light.intensity += (this.lightTargets[index] - light.intensity) * 0.06;
            const aura = this.auras[index];
            aura.material.opacity += ((this.lightTargets[index] > 0 ? 0.7 : 0) - aura.material.opacity) * 0.08;
            aura.rotation.y = elapsed * (0.16 + index * 0.04);
            const positions = aura.geometry.attributes.position.array;
            const base = aura.userData.basePositions;
            const phases = aura.geometry.attributes.phase.array;
            for (let i = 0; i < phases.length; i++) {
                const offset = i * 3;
                positions[offset] = base[offset] + Math.sin(elapsed * 0.9 + phases[i]) * 0.14;
                positions[offset + 1] = base[offset + 1] + Math.sin(elapsed * 1.4 + phases[i] * 1.7) * 0.2;
                positions[offset + 2] = base[offset + 2] + Math.cos(elapsed * 0.8 + phases[i]) * 0.14;
            }
            aura.geometry.attributes.position.needsUpdate = true;
        });
        this.lanternLights.forEach((light, index) => {
            const target = this.lanternTargets[index] * (0.48 + nightFactor * 0.52);
            light.intensity += (target - light.intensity) * 0.075;
        });
        if (this.pulseAge < 2.2) {
            this.pulseAge += dt;
            const progress = Math.min(1, this.pulseAge / 2.2);
            this.pulse.visible = true;
            this.pulse.scale.setScalar(0.7 + progress * 5.2);
            this.pulse.rotation.y = elapsed * 0.7;
            this.pulse.children.forEach((ring, index) => {
                ring.material.opacity = Math.sin(progress * Math.PI) * (0.72 - index * 0.12);
                ring.rotation.z = elapsed * (index % 2 ? -0.5 : 0.42);
            });
        } else {
            this.pulse.visible = false;
        }
        if (!this.banner || elapsed < this.nextScanAt) return;
        this.nextScanAt = elapsed + 1.4;
        const cx = Math.floor(this.camera.position.x);
        const cy = Math.floor(this.camera.position.y);
        const cz = Math.floor(this.camera.position.z);
        const found = new Set();
        const nearest = [null, null, null];
        const warmCandidates = [];
        for (let y = cy - 5; y <= cy + 9; y++) {
            for (let z = cz - 11; z <= cz + 11; z++) {
                for (let x = cx - 11; x <= cx + 11; x++) {
                    const block = clientWorld.getBlock(x, y, z);
                    if (!DISCOVERIES[block]) continue;
                    found.add(block);
                    const lightIndex = block === BLOCK_ARCANE_CRYSTAL ? 0 : block === BLOCK_LUMINOUS_BRICK ? 2 : 1;
                    const distance = (x - cx) ** 2 + (y - cy) ** 2 + (z - cz) ** 2;
                    if (block === BLOCK_LUMINOUS_BRICK) warmCandidates.push({ x, y, z, distance });
                    if (!nearest[lightIndex] || distance < nearest[lightIndex].distance) {
                        nearest[lightIndex] = { x, y, z, distance };
                    }
                }
            }
        }
        nearest.forEach((position, index) => {
            this.lightTargets[index] = position ? Math.max(2.4, 7.2 - Math.sqrt(position.distance) * 0.22) : 0;
            if (position) {
                this.lights[index].position.set(position.x + 0.5, position.y + 0.7, position.z + 0.5);
                this.auras[index].position.copy(this.lights[index].position);
            }
        });
        const warmClusters = [];
        warmCandidates.sort((a, b) => a.distance - b.distance);
        for (const candidate of warmCandidates) {
            if (warmClusters.some((other) => (
                (candidate.x - other.x) ** 2 + (candidate.y - other.y) ** 2 + (candidate.z - other.z) ** 2 < 25
            ))) continue;
            warmClusters.push(candidate);
            if (warmClusters.length >= this.lanternLights.length + 1) break;
        }
        const auxiliaryWarm = warmClusters.slice(1);
        this.lanternLights.forEach((light, index) => {
            const position = auxiliaryWarm[index];
            this.lanternTargets[index] = position ? Math.max(1.8, 5.4 - Math.sqrt(position.distance) * 0.18) : 0;
            if (position) light.position.set(position.x + 0.5, position.y + 0.6, position.z + 0.5);
        });
        const next = [...found].find((block) => !this.seen.has(block));
        if (next) this.show(next);
    }

    castPulse(data, revealSites = false) {
        const color = BIOME_PULSE_COLORS[data.biome] || 0x62e7ff;
        const group = new THREE.Group();
        group.position.set(data.x, data.y, data.z);
        for (let i = 0; i < 3; i++) {
            const ring = new THREE.Mesh(
                new THREE.RingGeometry(0.88 + i * 0.20, 1.02 + i * 0.20, 96),
                new THREE.MeshBasicMaterial({
                    color,
                    transparent: true,
                    opacity: 0.82 - i * 0.14,
                    depthWrite: false,
                    side: THREE.DoubleSide,
                    blending: THREE.AdditiveBlending,
                }),
            );
            ring.rotation.x = -Math.PI / 2;
            ring.position.y = 0.08 + i * 0.12;
            group.add(ring);
        }
        const dome = new THREE.Mesh(
            new THREE.SphereGeometry(1, 24, 12, 0, Math.PI * 2, 0, Math.PI / 2),
            new THREE.MeshBasicMaterial({
                color,
                wireframe: true,
                transparent: true,
                opacity: 0.20,
                depthWrite: false,
                blending: THREE.AdditiveBlending,
            }),
        );
        dome.scale.y = 0.38;
        group.add(dome);
        this.scene.add(group);
        this.worldPulses.push({ group, age: 0, duration: 2.6, radius: data.radius || 28 });
        this.resonanceUntil = Math.max(this.resonanceUntil, this.lastElapsed + 8);
        if (revealSites) this._revealRelicSites(data, color);
    }

    _revealRelicSites(origin, color) {
        this._clearRevealBeacons();
        const radius = Math.min(32, Math.max(8, origin.radius || 28));
        const minY = Math.max(1, Math.floor(origin.y) - 14);
        const maxY = Math.min(126, Math.floor(origin.y) + 28);
        const found = new Map();
        for (let z = Math.floor(origin.z - radius); z <= Math.ceil(origin.z + radius); z++) {
            for (let x = Math.floor(origin.x - radius); x <= Math.ceil(origin.x + radius); x++) {
                const distanceSq = (x - origin.x) ** 2 + (z - origin.z) ** 2;
                if (distanceSq > radius * radius) continue;
                const siteKey = `${Math.floor(x / 16)},${Math.floor(z / 16)}`;
                if (found.has(siteKey)) continue;
                for (let y = maxY; y >= minY; y--) {
                    if (!DISCOVERIES[clientWorld.getBlock(x, y, z)]) continue;
                    found.set(siteKey, { x, y, z, distanceSq });
                    break;
                }
            }
        }

        const nearest = [...found.values()].sort((a, b) => a.distanceSq - b.distanceSq).slice(0, 8);
        nearest.forEach((position, index) => {
            const group = new THREE.Group();
            const beamMaterial = new THREE.MeshBasicMaterial({
                color,
                transparent: true,
                opacity: 0.28,
                depthWrite: false,
                blending: THREE.AdditiveBlending,
            });
            const beam = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.17, 5.2, 8, 1, true), beamMaterial);
            beam.position.y = 2.6;
            group.add(beam);
            const ring = new THREE.Mesh(
                new THREE.RingGeometry(0.65, 0.77, 48),
                new THREE.MeshBasicMaterial({
                    color,
                    transparent: true,
                    opacity: 0.72,
                    depthWrite: false,
                    side: THREE.DoubleSide,
                    blending: THREE.AdditiveBlending,
                }),
            );
            ring.rotation.x = -Math.PI / 2;
            ring.position.y = 0.08;
            group.add(ring);
            const sprite = new THREE.Sprite(new THREE.SpriteMaterial({
                map: this.glowTexture,
                color,
                transparent: true,
                opacity: 0.92,
                depthWrite: false,
                blending: THREE.AdditiveBlending,
            }));
            sprite.position.y = 5.25;
            sprite.scale.setScalar(0.75 + index * 0.03);
            group.add(sprite);
            if (index < 3) {
                const light = new THREE.PointLight(color, 0.9, 8, 2);
                light.position.y = 1.5;
                group.add(light);
            }
            group.position.set(position.x + 0.5, position.y + 0.52, position.z + 0.5);
            this.scene.add(group);
            this.revealBeacons.push({ group, age: 0, duration: 8.5, ring, beam, sprite, phase: index * 0.8 });
        });
    }

    _updateWorldEffects(dt, elapsed) {
        for (let i = this.worldPulses.length - 1; i >= 0; i--) {
            const pulse = this.worldPulses[i];
            pulse.age += dt;
            const progress = Math.min(1, pulse.age / pulse.duration);
            const eased = 1 - (1 - progress) ** 3;
            pulse.group.scale.setScalar(0.7 + eased * pulse.radius);
            pulse.group.children.forEach((child, index) => {
                child.material.opacity = Math.sin(progress * Math.PI) * (index === 3 ? 0.18 : 0.76 - index * 0.12);
                child.rotation.z += dt * (index % 2 ? -0.22 : 0.18);
            });
            if (progress >= 1) {
                this._removeEffectGroup(pulse.group);
                this.worldPulses.splice(i, 1);
            }
        }
        for (let i = this.revealBeacons.length - 1; i >= 0; i--) {
            const beacon = this.revealBeacons[i];
            beacon.age += dt;
            const remaining = Math.max(0, beacon.duration - beacon.age);
            const fade = Math.min(1, remaining / 1.5);
            beacon.ring.rotation.z = elapsed * 0.55 + beacon.phase;
            beacon.ring.scale.setScalar(1 + Math.sin(elapsed * 2.2 + beacon.phase) * 0.12);
            beacon.ring.material.opacity = 0.68 * fade;
            beacon.beam.material.opacity = (0.20 + Math.sin(elapsed * 2 + beacon.phase) * 0.06) * fade;
            beacon.sprite.material.opacity = 0.88 * fade;
            beacon.sprite.position.y = 5.15 + Math.sin(elapsed * 1.7 + beacon.phase) * 0.22;
            if (remaining <= 0) {
                this._removeEffectGroup(beacon.group);
                this.revealBeacons.splice(i, 1);
            }
        }
    }

    _clearRevealBeacons() {
        this.revealBeacons.forEach((beacon) => this._removeEffectGroup(beacon.group));
        this.revealBeacons.length = 0;
    }

    _removeEffectGroup(group) {
        this.scene.remove(group);
        group.traverse((child) => {
            child.geometry?.dispose?.();
            child.material?.dispose?.();
        });
    }

    show(blockType) {
        this.seen.add(blockType);
        const [title, description] = DISCOVERIES[blockType];
        this.banner.querySelector('strong').textContent = title;
        this.banner.querySelector('span').textContent = description;
        this.banner.hidden = false;
        this.banner.classList.remove('leaving');
        clearTimeout(this.hideTimer);
        this.hideTimer = setTimeout(() => {
            this.banner.classList.add('leaving');
            setTimeout(() => { this.banner.hidden = true; }, 450);
        }, 4800);
    }

    announce(kicker, title, description, duration = 4200) {
        if (!this.banner) return;
        this.banner.querySelector('small').textContent = kicker;
        this.banner.querySelector('strong').textContent = title;
        this.banner.querySelector('span').textContent = description;
        this.banner.hidden = false;
        this.banner.classList.remove('leaving');
        clearTimeout(this.hideTimer);
        this.hideTimer = setTimeout(() => {
            this.banner.classList.add('leaving');
            setTimeout(() => { this.banner.hidden = true; }, 450);
        }, duration);
    }

    inspect(blockType, position) {
        if (!DISCOVERIES[blockType]) return false;
        const lightIndex = blockType === BLOCK_ARCANE_CRYSTAL ? 0 : blockType === BLOCK_LUMINOUS_BRICK ? 2 : 1;
        this.lights[lightIndex].position.set(position.x + 0.5, position.y + 0.7, position.z + 0.5);
        this.lightTargets[lightIndex] = 10;
        this.auras[lightIndex].position.copy(this.lights[lightIndex].position);
        this.pulse.position.set(position.x + 0.5, position.y + 0.53, position.z + 0.5);
        this.pulse.children.forEach((ring) => ring.material.color.setHex(RELIC_COLORS[lightIndex]));
        this.pulseAge = 0;
        this.resonanceUntil = Math.max(this.resonanceUntil, this.lastElapsed + 18);
        const biome = clientWorld.getBiome(position.x, position.z);
        const relic = BIOME_RELICS[biome];
        const [fallbackTitle] = DISCOVERIES[blockType];
        this.seen.add(blockType);
        this.banner.querySelector('small').textContent = 'R\u00e9sonance r\u00e9v\u00e9l\u00e9e';
        this.banner.querySelector('strong').textContent = relic?.title || fallbackTitle;
        this.banner.querySelector('span').textContent = relic?.lore || LORE[blockType];
        this.banner.hidden = false;
        this.banner.classList.remove('leaving');
        clearTimeout(this.hideTimer);
        this.hideTimer = setTimeout(() => {
            this.banner.classList.add('leaving');
            setTimeout(() => { this.banner.hidden = true; }, 450);
        }, 5200);
        return true;
    }
}
