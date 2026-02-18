/**
 * Client-side shooting system: projectile rendering, effects, cooldown.
 * Optimized: pooled lights (max 3), shared material, scale-based pulse.
 */

import * as THREE from 'three';
import { SHOOT_COOLDOWN, PROJECTILE_SPEED } from './constants.js';

const MAX_LIGHTS = 3;

export class ShootingSystem {
    constructor(scene, camera, network, particles, audioSystem) {
        this.scene = scene;
        this.camera = camera;
        this.network = network;
        this.particles = particles;
        this.audio = audioSystem;

        this.projectiles = new Map(); // id -> { mesh, dx, dy, dz, speed, trail }
        this.cooldownTimer = 0;

        // Recoil state
        this.recoilAmount = 0;

        // Shared geometry/material for ALL projectiles (never cloned)
        this._projGeom = new THREE.SphereGeometry(0.12, 6, 6);
        this._projMat = new THREE.MeshBasicMaterial({
            color: 0xffdd44,
            transparent: true,
            opacity: 0.9,
        });
        this._projMatCharged = new THREE.MeshBasicMaterial({
            color: 0xff4411,
            transparent: true,
            opacity: 0.9,
        });

        // Light pool: only MAX_LIGHTS PointLights ever exist
        this._lightPool = [];
        this._lightInUse = new Map(); // projId -> light
        for (let i = 0; i < MAX_LIGHTS; i++) {
            const light = new THREE.PointLight(0xffdd44, 2, 12);
            light.visible = false;
            this.scene.add(light);
            this._lightPool.push(light);
        }
    }

    shoot(charge = 0) {
        if (this.cooldownTimer > 0) return false;

        this.cooldownTimer = SHOOT_COOLDOWN + charge * 0.3;
        this.network.sendShoot(charge);

        // Visual recoil (stronger with charge)
        this.recoilAmount = 0.08 + charge * 0.15;

        return true;
    }

    _acquireLight(projId, charge) {
        if (this._lightPool.length === 0) return null;
        const light = this._lightPool.pop();
        light.color.set(charge > 0.3 ? 0xff6622 : 0xffdd44);
        light.intensity = 1 + charge * 3;
        light.distance = 8 + charge * 12;
        light.visible = true;
        this._lightInUse.set(projId, light);
        return light;
    }

    _releaseLight(projId) {
        const light = this._lightInUse.get(projId);
        if (light) {
            light.visible = false;
            this._lightInUse.delete(projId);
            this._lightPool.push(light);
        }
    }

    onProjectileSpawn(data) {
        const charge = data.charge || 0;
        const scale = 1 + charge * 4;  // Much bigger with charge

        // Per-projectile geometry sized by charge for real proportional feel
        const radius = 0.12 + charge * 0.35;  // 0.12 -> 0.47
        const segments = charge > 0.5 ? 10 : 6;
        const geom = new THREE.SphereGeometry(radius, segments, segments);

        // Color gradient: yellow -> orange -> red based on charge
        const r = 1.0;
        const g = Math.max(0.15, 0.87 - charge * 0.75);
        const b = Math.max(0.05, 0.27 - charge * 0.25);
        const mat = new THREE.MeshBasicMaterial({
            color: new THREE.Color(r, g, b),
            transparent: true,
            opacity: 0.85 + charge * 0.15,
        });

        const mesh = new THREE.Mesh(geom, mat);
        mesh.position.set(data.x, data.y, data.z);
        mesh.scale.setScalar(scale);
        this.scene.add(mesh);

        // Glow aura for charged shots
        let aura = null;
        if (charge > 0.2) {
            const auraGeom = new THREE.SphereGeometry(radius * 2.5, 8, 8);
            const auraMat = new THREE.MeshBasicMaterial({
                color: new THREE.Color(1.0, g * 0.5, 0.0),
                transparent: true,
                opacity: 0.15 + charge * 0.15,
                side: THREE.BackSide,
            });
            aura = new THREE.Mesh(auraGeom, auraMat);
            mesh.add(aura);
        }

        // Try to acquire a pooled light
        const light = this._acquireLight(data.id, charge);
        if (light) light.position.copy(mesh.position);

        this.projectiles.set(data.id, {
            mesh,
            light,
            aura,
            dx: data.dx,
            dy: data.dy,
            dz: data.dz,
            speed: data.speed,
            charge,
            time: 0,
            baseScale: scale,
        });
    }

    onProjectileHit(data) {
        const proj = this.projectiles.get(data.id);
        if (proj) {
            this._removeProjectile(data.id, proj);
        }

        // Spawn impact particles
        if (this.particles) {
            const color = data.hit_type === 'player' ? 0xff4444 : 0xaaaaaa;
            this.particles.spawnBreak(data.x, data.y, data.z, color);
        }
    }

    onProjectileTeleport(data) {
        const proj = this.projectiles.get(data.id);
        if (proj) {
            proj.mesh.position.set(data.x, data.y, data.z);
            if (proj.light) proj.light.position.set(data.x, data.y, data.z);
            proj.dx = data.dx;
            proj.dy = data.dy;
            proj.dz = data.dz;
        }
    }

    update(dt) {
        // Cooldown
        if (this.cooldownTimer > 0) {
            this.cooldownTimer -= dt;
        }

        // Recoil recovery
        if (this.recoilAmount > 0.001) {
            this.recoilAmount *= Math.exp(-12 * dt);
        } else {
            this.recoilAmount = 0;
        }

        // Update projectile positions (client-side interpolation)
        const toRemove = [];
        for (const [id, proj] of this.projectiles) {
            proj.time += dt;
            proj.mesh.position.x += proj.dx * proj.speed * dt;
            proj.mesh.position.y += proj.dy * proj.speed * dt;
            proj.mesh.position.z += proj.dz * proj.speed * dt;
            if (proj.light) proj.light.position.copy(proj.mesh.position);

            // Scale-based pulse (cheaper than opacity changes)
            const pulse = 1 + 0.15 * Math.sin(proj.time * 20);
            proj.mesh.scale.setScalar(proj.baseScale * pulse);

            // Timeout cleanup (safety)
            if (proj.time > 4) {
                toRemove.push(id);
            }
        }
        // Remove expired projectiles after iteration
        for (const id of toRemove) {
            const proj = this.projectiles.get(id);
            if (proj) this._removeProjectile(id, proj);
        }
    }

    getRecoilOffset() {
        return this.recoilAmount;
    }

    _removeProjectile(id, proj) {
        this.scene.remove(proj.mesh);
        this._releaseLight(id);
        // Dispose per-projectile geometry and material
        if (proj.mesh.geometry) proj.mesh.geometry.dispose();
        if (proj.mesh.material) proj.mesh.material.dispose();
        if (proj.aura) {
            if (proj.aura.geometry) proj.aura.geometry.dispose();
            if (proj.aura.material) proj.aura.material.dispose();
        }
        this.projectiles.delete(id);
    }
}
