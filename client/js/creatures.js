/**
 * Renders creatures (rabbits) as voxel meshes with animation.
 * Supports white color variants.
 */

import * as THREE from 'three';

// White color variants: [body, ear/tail highlight]
const RABBIT_COLORS = [
    [0xFFFFFF, 0xFFE8E8],  // pure white, pink highlight
    [0xF5F0E8, 0xFFF0DD],  // cream / off-white
    [0xE0DDD5, 0xEEEBE3],  // light grey
    [0xFFF0F0, 0xFFD8D8],  // pinkish white
];

export class CreatureManager {
    constructor(scene) {
        this.scene = scene;
        this.creatures = new Map(); // id -> { group, targetPos, targetYaw, ... }
    }

    addCreature(id, type, x, y, z, yaw, colorVariant) {
        if (this.creatures.has(id)) return;
        const variant = (colorVariant != null && colorVariant >= 0 && colorVariant < RABBIT_COLORS.length)
            ? colorVariant : 0;
        const group = this._buildRabbitMesh(variant);
        group.position.set(x, y, z);
        group.rotation.y = yaw || 0;
        this.scene.add(group);
        this.creatures.set(id, {
            group,
            type,
            targetPos: new THREE.Vector3(x, y, z),
            targetYaw: yaw || 0,
            prevPos: new THREE.Vector3(x, y, z),
            hopPhase: 0,
            drowned: false,
            drownRoll: 0,
        });
    }

    updateCreature(id, x, y, z, yaw, drowned) {
        const c = this.creatures.get(id);
        if (!c) return;
        c.prevPos.copy(c.targetPos);
        c.targetPos.set(x, y, z);
        c.targetYaw = yaw;
        if (drowned && !c.drowned) {
            c.drowned = true;
        }
    }

    removeCreature(id) {
        const c = this.creatures.get(id);
        if (!c) return;
        this.scene.remove(c.group);
        c.group.traverse((child) => {
            if (child.geometry) child.geometry.dispose();
            if (child.material) child.material.dispose();
        });
        this.creatures.delete(id);
    }

    getCreaturePosition(id) {
        const c = this.creatures.get(id);
        return c ? c.group.position.clone() : null;
    }

    animate(dt) {
        for (const [, c] of this.creatures) {
            // Smooth position interpolation
            c.group.position.lerp(c.targetPos, Math.min(1, 8 * dt));

            if (c.drowned) {
                // Drowned: smoothly roll onto side, no hop
                const targetRoll = Math.PI / 2;
                c.drownRoll += (targetRoll - c.drownRoll) * Math.min(1, 4 * dt);
                c.group.rotation.z = c.drownRoll;
                continue;
            }

            // Smooth yaw rotation
            let yawDiff = c.targetYaw - c.group.rotation.y;
            while (yawDiff > Math.PI) yawDiff -= Math.PI * 2;
            while (yawDiff < -Math.PI) yawDiff += Math.PI * 2;
            c.group.rotation.y += yawDiff * Math.min(1, 8 * dt);

            // Hop animation based on movement
            const dx = c.targetPos.x - c.prevPos.x;
            const dz = c.targetPos.z - c.prevPos.z;
            const speed = Math.sqrt(dx * dx + dz * dz);
            if (speed > 0.01) {
                c.hopPhase += dt * 6;
                const hop = Math.abs(Math.sin(c.hopPhase)) * 0.08;
                c.group.position.y += hop;
            }
        }
    }

    _buildRabbitMesh(variant = 0) {
        const group = new THREE.Group();
        const [bodyColor, earColor] = RABBIT_COLORS[variant] || RABBIT_COLORS[0];
        const mat = new THREE.MeshLambertMaterial({ color: bodyColor });
        const earMat = new THREE.MeshLambertMaterial({ color: earColor });

        // Body
        const body = new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.25, 0.4), mat);
        body.position.set(0, 0.2, 0);
        body.castShadow = true;
        group.add(body);

        // Head
        const head = new THREE.Mesh(new THREE.BoxGeometry(0.25, 0.2, 0.25), mat);
        head.position.set(0, 0.35, -0.25);
        head.castShadow = true;
        group.add(head);

        // Ears
        const earGeo = new THREE.BoxGeometry(0.06, 0.2, 0.06);
        const earL = new THREE.Mesh(earGeo, earMat);
        earL.position.set(-0.07, 0.55, -0.25);
        group.add(earL);
        const earR = new THREE.Mesh(earGeo, earMat);
        earR.position.set(0.07, 0.55, -0.25);
        group.add(earR);

        // Tail
        const tail = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.1, 0.08), earMat);
        tail.position.set(0, 0.22, 0.25);
        group.add(tail);

        // Legs (4 small boxes)
        const legGeo = new THREE.BoxGeometry(0.08, 0.12, 0.08);
        for (const [lx, lz] of [[-0.1, -0.12], [0.1, -0.12], [-0.1, 0.12], [0.1, 0.12]]) {
            const leg = new THREE.Mesh(legGeo, mat);
            leg.position.set(lx, 0.06, lz);
            group.add(leg);
        }

        return group;
    }
}
