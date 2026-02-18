/**
 * Block particle effects — colored fragments fly out on break/place.
 * Uses a pool of small box meshes for voxel-style particles.
 */

import * as THREE from 'three';

const MAX_PARTICLES = 200;
const PARTICLE_SIZE = 0.1;
const GRAVITY = 14;

const _geo = new THREE.BoxGeometry(PARTICLE_SIZE, PARTICLE_SIZE, PARTICLE_SIZE);

class Particle {
    constructor(scene) {
        this.mat = new THREE.MeshLambertMaterial({ color: 0xffffff });
        this.mesh = new THREE.Mesh(_geo, this.mat);
        this.mesh.visible = false;
        this.mesh.castShadow = false;
        this.mesh.receiveShadow = false;
        scene.add(this.mesh);
        this.vel = new THREE.Vector3();
        this.life = 0;
        this.maxLife = 0;
        this.active = false;
    }
}

export class ParticleSystem {
    constructor(scene) {
        this.pool = [];
        for (let i = 0; i < MAX_PARTICLES; i++) {
            this.pool.push(new Particle(scene));
        }
    }

    /** Spawn break particles — many fast fragments */
    spawnBreak(x, y, z, hexColor) {
        const count = 12 + Math.floor(Math.random() * 6);
        for (let i = 0; i < count; i++) {
            this._emit(
                x + 0.5 + (Math.random() - 0.5) * 0.6,
                y + 0.5 + (Math.random() - 0.5) * 0.6,
                z + 0.5 + (Math.random() - 0.5) * 0.6,
                hexColor,
                2.0 + Math.random() * 3.0,
                0.5 + Math.random() * 0.5,
            );
        }
    }

    /** Spawn blood particles — red splatter on creature death */
    spawnBlood(x, y, z) {
        const bloodColors = [0x8B0000, 0xCC0000, 0x660000, 0xAA0000, 0x990000];
        const count = 20 + Math.floor(Math.random() * 10);
        for (let i = 0; i < count; i++) {
            const color = bloodColors[Math.floor(Math.random() * bloodColors.length)];
            this._emit(
                x + (Math.random() - 0.5) * 0.5,
                y + 0.2 + Math.random() * 0.3,
                z + (Math.random() - 0.5) * 0.5,
                color,
                1.5 + Math.random() * 3.5,
                0.5 + Math.random() * 0.7,
            );
        }
    }

    /** Spawn place particles — subtle dust puff */
    spawnPlace(x, y, z, hexColor) {
        const count = 5 + Math.floor(Math.random() * 3);
        for (let i = 0; i < count; i++) {
            this._emit(
                x + 0.5 + (Math.random() - 0.5) * 0.4,
                y + Math.random() * 0.3,
                z + 0.5 + (Math.random() - 0.5) * 0.4,
                hexColor,
                0.8 + Math.random() * 1.2,
                0.25 + Math.random() * 0.25,
            );
        }
    }

    _emit(x, y, z, hexColor, speed, life) {
        const p = this.pool.find(p => !p.active);
        if (!p) return;

        p.active = true;
        p.life = life;
        p.maxLife = life;
        p.mesh.position.set(x, y, z);
        p.mesh.visible = true;
        p.mat.color.setHex(hexColor);
        p.mesh.scale.setScalar(0.6 + Math.random() * 0.8);

        const angle = Math.random() * Math.PI * 2;
        const upBias = 0.4 + Math.random() * 0.6;
        p.vel.set(
            Math.cos(angle) * speed * 0.6,
            upBias * speed,
            Math.sin(angle) * speed * 0.6,
        );

        p.mesh.rotation.set(
            Math.random() * Math.PI,
            Math.random() * Math.PI,
            Math.random() * Math.PI,
        );
    }

    update(dt) {
        for (const p of this.pool) {
            if (!p.active) continue;

            p.life -= dt;
            if (p.life <= 0) {
                p.active = false;
                p.mesh.visible = false;
                continue;
            }

            p.vel.y -= GRAVITY * dt;

            p.mesh.position.x += p.vel.x * dt;
            p.mesh.position.y += p.vel.y * dt;
            p.mesh.position.z += p.vel.z * dt;

            // Spin
            p.mesh.rotation.x += p.vel.x * 3 * dt;
            p.mesh.rotation.z += p.vel.z * 3 * dt;

            // Shrink toward end of life
            const t = p.life / p.maxLife;
            p.mesh.scale.setScalar((t * 0.7 + 0.3) * (0.6 + Math.random() * 0.05));
        }
    }
}
