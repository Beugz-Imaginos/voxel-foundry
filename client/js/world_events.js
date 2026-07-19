/** Lightweight biome encounter renderer. The server owns gameplay state. */

import * as THREE from 'three';
import {
    BIOME_PLAINS, BIOME_FOREST, BIOME_HILLS, BIOME_MOUNTAINS, BIOME_DESERT,
} from './constants.js';

const STYLES = {
    [BIOME_PLAINS]: { color: 0xffd36a, accent: 0xfff0b0, speed: 0.42, scale: [1.15, 0.92, 1.15] },
    [BIOME_FOREST]: { color: 0x57f6c7, accent: 0xb0ffd9, speed: 0.58, scale: [0.88, 1.18, 0.88] },
    [BIOME_HILLS]: { color: 0xb47cff, accent: 0xead4ff, speed: 0.76, scale: [1.35, 0.62, 1.35] },
    [BIOME_MOUNTAINS]: { color: 0x68eaff, accent: 0xd9fbff, speed: 0.34, scale: [0.78, 1.42, 0.78] },
    [BIOME_DESERT]: { color: 0xff713d, accent: 0xffd08c, speed: 0.68, scale: [1.18, 0.78, 1.18] },
};

function createGlowTexture() {
    const canvas = document.createElement('canvas');
    canvas.width = 48;
    canvas.height = 48;
    const context = canvas.getContext('2d');
    const gradient = context.createRadialGradient(24, 24, 1, 24, 24, 23);
    gradient.addColorStop(0, 'rgba(255,255,255,1)');
    gradient.addColorStop(0.28, 'rgba(255,255,255,.78)');
    gradient.addColorStop(0.66, 'rgba(255,255,255,.16)');
    gradient.addColorStop(1, 'rgba(255,255,255,0)');
    context.fillStyle = gradient;
    context.fillRect(0, 0, 48, 48);
    const texture = new THREE.CanvasTexture(canvas);
    texture.colorSpace = THREE.SRGBColorSpace;
    return texture;
}

export class WorldEventSystem {
    constructor(scene) {
        this.scene = scene;
        this.events = new Map();
        this.detail = 1;
        this.maxDistance = 96;
        this.glowTexture = createGlowTexture();
        this.ringGeometry = new THREE.RingGeometry(2.15, 2.28, 56);
        this.orbitGeometry = new THREE.TorusGeometry(1.45, 0.035, 6, 48);
        this.beamGeometry = new THREE.CylinderGeometry(0.10, 0.55, 5.8, 10, 1, true);
        this.coreGeometry = new THREE.OctahedronGeometry(0.34, 0);
        this.moteGeometry = this._createMoteGeometry();
    }

    _createMoteGeometry() {
        const count = 24;
        const positions = new Float32Array(count * 3);
        for (let index = 0; index < count; index++) {
            const angle = index * 2.399963;
            const radius = 0.72 + (index % 7) * 0.23;
            positions[index * 3] = Math.cos(angle) * radius;
            positions[index * 3 + 1] = 0.3 + ((index * 11) % 23) / 23 * 4.8;
            positions[index * 3 + 2] = Math.sin(angle) * radius;
        }
        const geometry = new THREE.BufferGeometry();
        geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
        geometry.setDrawRange(0, 16);
        return geometry;
    }

    setQuality(detail = 1, maxDistance = 96) {
        this.detail = Math.max(0, Math.min(2, Math.round(Number(detail) || 0)));
        this.maxDistance = Math.max(52, Math.min(132, Number(maxDistance) || 96));
        const motes = [10, 16, 24][this.detail];
        this.moteGeometry.setDrawRange(0, motes);
        for (const event of this.events.values()) {
            event.beam.visible = this.detail > 0;
            event.orbit.visible = this.detail > 0;
        }
    }

    spawn(data) {
        if (!data?.id || this.events.has(data.id)) return;
        while (this.events.size >= 2) this._remove(this.events.keys().next().value);
        const style = STYLES[data.biome] || STYLES[BIOME_PLAINS];
        const group = new THREE.Group();
        group.position.set(Number(data.x), Number(data.y), Number(data.z));

        const ringMaterial = new THREE.MeshBasicMaterial({
            color: style.color, transparent: true, opacity: 0.58,
            depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending,
        });
        const ring = new THREE.Mesh(this.ringGeometry, ringMaterial);
        ring.rotation.x = -Math.PI / 2;
        ring.position.y = 0.08;
        group.add(ring);

        const orbitMaterial = new THREE.MeshBasicMaterial({
            color: style.accent, transparent: true, opacity: 0.42,
            depthWrite: false, blending: THREE.AdditiveBlending,
        });
        const orbit = new THREE.Mesh(this.orbitGeometry, orbitMaterial);
        orbit.position.y = 1.7;
        orbit.rotation.x = Math.PI * 0.38;
        orbit.visible = this.detail > 0;
        group.add(orbit);

        const beamMaterial = new THREE.MeshBasicMaterial({
            color: style.color, transparent: true, opacity: 0.13,
            depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending,
        });
        const beam = new THREE.Mesh(this.beamGeometry, beamMaterial);
        beam.position.y = 2.9;
        beam.visible = this.detail > 0;
        group.add(beam);

        const coreMaterial = new THREE.MeshBasicMaterial({
            color: style.accent, transparent: true, opacity: 0.9,
            depthWrite: false, blending: THREE.AdditiveBlending,
        });
        const core = new THREE.Mesh(this.coreGeometry, coreMaterial);
        core.position.y = 1.15;
        group.add(core);

        const moteMaterial = new THREE.PointsMaterial({
            map: this.glowTexture, color: style.color, size: 0.28,
            transparent: true, opacity: 0.82, depthWrite: false,
            blending: THREE.AdditiveBlending,
        });
        const motes = new THREE.Points(this.moteGeometry, moteMaterial);
        motes.scale.set(...style.scale);
        group.add(motes);

        const materials = [ringMaterial, orbitMaterial, beamMaterial, coreMaterial, moteMaterial];
        materials.forEach((material) => { material.userData.baseOpacity = material.opacity; });
        this.scene.add(group);
        this.events.set(data.id, {
            id: data.id,
            data: { ...data },
            group,
            ring,
            orbit,
            beam,
            core,
            motes,
            materials,
            style,
            phase: Math.random() * Math.PI * 2,
            remaining: Math.max(1, Number(data.remaining) || 95),
            state: 'active',
            stateAge: 0,
        });
    }

    snapshot(events = []) {
        const liveIds = new Set(events.map((event) => event.id));
        for (const id of this.events.keys()) {
            if (!liveIds.has(id)) this._remove(id);
        }
        events.forEach((event) => this.spawn(event));
    }

    resolve(data) {
        if (!this.events.has(data.id)) this.spawn({ ...data, remaining: 4 });
        const event = this.events.get(data.id);
        if (!event) return;
        event.state = 'resolved';
        event.stateAge = 0;
        event.data = { ...event.data, ...data };
        event.group.visible = true;
    }

    end(id) {
        const event = this.events.get(id);
        if (!event || event.state !== 'active') return;
        event.state = 'fading';
        event.stateAge = 0;
    }

    nearest(position, maxDistance = 18) {
        if (!position) return null;
        let nearest = null;
        let nearestSq = maxDistance * maxDistance;
        for (const event of this.events.values()) {
            if (event.state !== 'active') continue;
            const dx = event.group.position.x - position.x;
            const dy = event.group.position.y - position.y;
            const dz = event.group.position.z - position.z;
            const distanceSq = dx * dx + dy * dy + dz * dz;
            if (distanceSq >= nearestSq) continue;
            nearestSq = distanceSq;
            nearest = { ...event.data, distance: Math.sqrt(distanceSq) };
        }
        return nearest;
    }

    update(dt, elapsed, cameraPosition, reducedMotion = false) {
        for (const event of [...this.events.values()]) {
            event.remaining -= dt;
            event.stateAge += dt;
            if (event.remaining <= 0 && event.state === 'active') {
                event.state = 'fading';
                event.stateAge = 0;
            }
            const distanceSq = cameraPosition
                ? event.group.position.distanceToSquared(cameraPosition)
                : 0;
            event.group.visible = event.state !== 'resolved' || event.stateAge < 3.2;
            event.group.visible = event.group.visible && distanceSq <= this.maxDistance * this.maxDistance;
            if (!event.group.visible && event.state === 'active') continue;

            const speed = reducedMotion ? 0.25 : 1;
            const pulse = 1 + Math.sin(elapsed * 1.8 + event.phase) * 0.10 * speed;
            event.ring.rotation.z = elapsed * event.style.speed * speed + event.phase;
            event.ring.scale.setScalar(pulse);
            event.orbit.rotation.y = elapsed * event.style.speed * 1.7 * speed;
            event.orbit.rotation.z = Math.sin(elapsed * 0.7 + event.phase) * 0.38 * speed;
            event.core.rotation.x = elapsed * 0.54 * speed;
            event.core.rotation.y = elapsed * 0.82 * speed;
            event.core.position.y = 1.15 + Math.sin(elapsed * 1.5 + event.phase) * 0.16 * speed;
            event.motes.rotation.y = -elapsed * event.style.speed * 0.72 * speed;
            event.motes.position.y = Math.sin(elapsed * 0.9 + event.phase) * 0.12 * speed;

            if (event.state === 'resolved') {
                const progress = Math.min(1, event.stateAge / 3.2);
                const fade = 1 - progress;
                event.group.scale.setScalar(1 + progress * 4.5);
                event.materials.forEach((material) => {
                    material.opacity = material.userData.baseOpacity * fade;
                });
                if (progress >= 1) this._remove(event.id);
            } else if (event.state === 'fading') {
                const fade = Math.max(0, 1 - event.stateAge / 1.4);
                event.group.scale.setScalar(0.85 + fade * 0.15);
                event.materials.forEach((material) => {
                    material.opacity = material.userData.baseOpacity * fade;
                });
                if (fade <= 0) this._remove(event.id);
            }
        }
    }

    _remove(id) {
        const event = this.events.get(id);
        if (!event) return;
        this.scene.remove(event.group);
        event.materials.forEach((material) => material.dispose());
        this.events.delete(id);
    }
}
