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

// Wolf color: dark grey body, lighter belly, red eyes
const WOLF_BODY_COLOR = 0x505050;
const WOLF_BELLY_COLOR = 0x808080;
const WOLF_EYE_COLOR = 0xFF2222;

export class CreatureManager {
    constructor(scene) {
        this.scene = scene;
        this.creatures = new Map(); // id -> { group, targetPos, targetYaw, ... }
    }

    addCreature(id, type, x, y, z, yaw, colorVariant) {
        if (this.creatures.has(id)) return;
        let group;
        if (type === 'wolf') {
            group = this._buildWolfMesh();
        } else {
            const variant = (colorVariant != null && colorVariant >= 0 && colorVariant < RABBIT_COLORS.length)
                ? colorVariant : 0;
            group = this._buildRabbitMesh(variant);
        }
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
            state: null,
            eatPhase: 0,
        });
    }

    updateCreature(id, x, y, z, yaw, drowned, state) {
        const c = this.creatures.get(id);
        if (!c) return;
        c.prevPos.copy(c.targetPos);
        c.targetPos.set(x, y, z);
        c.targetYaw = yaw;
        c.state = state || null;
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

            // Movement animation
            const dx = c.targetPos.x - c.prevPos.x;
            const dz = c.targetPos.z - c.prevPos.z;
            const speed = Math.sqrt(dx * dx + dz * dz);
            // Wolf eating animation: head dips down + slight body crouch + tail wag
            if (c.type === 'wolf' && c.state === 'eating') {
                c.eatPhase += dt * 6;
                // Head pivot dips down toward the ground (negative X = forward/down)
                const headPivot = c.group.children.find(ch => ch.userData && ch.userData.isHead);
                if (headPivot) {
                    // Smooth nod: base lean down + oscillating bite motion
                    headPivot.rotation.x = -0.6 + Math.sin(c.eatPhase) * 0.15;
                }
                // Front legs bend slightly (crouching)
                const legs = c.group.children.filter(ch => ch.userData && ch.userData.isLeg);
                for (let i = 0; i < legs.length; i++) {
                    if (i < 2) {
                        // Front legs: slight bend forward
                        legs[i].rotation.x = -0.2;
                    } else {
                        legs[i].rotation.x = 0;
                    }
                }
                // Tail wag
                const tail = c.group.children.find(ch => ch.userData && ch.userData.isTail);
                if (tail) {
                    tail.rotation.z = Math.sin(c.eatPhase * 2.5) * 0.3;
                }
            } else if (c.type === 'wolf') {
                c.eatPhase = 0;
                // Reset tail
                const tail = c.group.children.find(ch => ch.userData && ch.userData.isTail);
                if (tail) tail.rotation.z = 0;
            }

            if (speed > 0.01) {
                c.hopPhase += dt * (c.type === 'wolf' ? 10 : 6);
                if (c.type === 'wolf') {
                    // Wolf trot: subtle body bob + leg swing
                    const bob = Math.abs(Math.sin(c.hopPhase)) * 0.04;
                    c.group.position.y += bob;
                    const legAngle = Math.sin(c.hopPhase) * 0.4;
                    const legs = c.group.children.filter(ch => ch.userData && ch.userData.isLeg);
                    for (let i = 0; i < legs.length; i++) {
                        legs[i].rotation.x = (i % 2 === 0 ? 1 : -1) * legAngle;
                    }
                    // Reset head when moving
                    const head = c.group.children.find(ch => ch.userData && ch.userData.isHead);
                    if (head) head.rotation.x = 0;
                } else {
                    const hop = Math.abs(Math.sin(c.hopPhase)) * 0.08;
                    c.group.position.y += hop;
                }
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

    _buildWolfMesh() {
        const group = new THREE.Group();
        const bodyMat = new THREE.MeshLambertMaterial({ color: WOLF_BODY_COLOR });
        const bellyMat = new THREE.MeshLambertMaterial({ color: WOLF_BELLY_COLOR });
        const eyeMat = new THREE.MeshLambertMaterial({ color: WOLF_EYE_COLOR, emissive: WOLF_EYE_COLOR, emissiveIntensity: 0.6 });

        // Body (longer than rabbit)
        const body = new THREE.Mesh(new THREE.BoxGeometry(0.35, 0.3, 0.7), bodyMat);
        body.position.set(0, 0.35, 0);
        body.castShadow = true;
        group.add(body);

        // Belly underside
        const belly = new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.08, 0.55), bellyMat);
        belly.position.set(0, 0.22, 0);
        group.add(belly);

        // Head pivot (rotation origin at neck joint)
        const headPivot = new THREE.Group();
        headPivot.position.set(0, 0.45, -0.27);
        headPivot.userData = { isHead: true };

        const head = new THREE.Mesh(new THREE.BoxGeometry(0.28, 0.25, 0.3), bodyMat);
        head.position.set(0, 0, -0.15);
        head.castShadow = true;
        headPivot.add(head);

        // Snout (child of headPivot)
        const snout = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.12, 0.18), bellyMat);
        snout.position.set(0, -0.05, -0.33);
        headPivot.add(snout);

        // Eyes (child of headPivot)
        const eyeGeo = new THREE.BoxGeometry(0.05, 0.05, 0.05);
        const eyeL = new THREE.Mesh(eyeGeo, eyeMat);
        eyeL.position.set(-0.1, 0.05, -0.28);
        headPivot.add(eyeL);
        const eyeR = new THREE.Mesh(eyeGeo, eyeMat);
        eyeR.position.set(0.1, 0.05, -0.28);
        headPivot.add(eyeR);

        group.add(headPivot);

        // Ears (child of headPivot, pointed)
        const earGeo = new THREE.BoxGeometry(0.08, 0.14, 0.06);
        const earL = new THREE.Mesh(earGeo, bodyMat);
        earL.position.set(-0.1, 0.17, -0.11);
        earL.rotation.z = -0.2;
        headPivot.add(earL);
        const earR = new THREE.Mesh(earGeo, bodyMat);
        earR.position.set(0.1, 0.17, -0.11);
        earR.rotation.z = 0.2;
        headPivot.add(earR);

        // Tail (bushy, angled up)
        const tail = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.1, 0.25), bodyMat);
        tail.position.set(0, 0.45, 0.42);
        tail.rotation.x = -0.4;
        tail.userData = { isTail: true };
        group.add(tail);

        // Legs (4 sturdy legs)
        const legGeo = new THREE.BoxGeometry(0.1, 0.2, 0.1);
        for (const [lx, lz] of [[-0.12, -0.22], [0.12, -0.22], [-0.12, 0.22], [0.12, 0.22]]) {
            const leg = new THREE.Mesh(legGeo, bodyMat);
            leg.position.set(lx, 0.1, lz);
            leg.userData = { isLeg: true };
            group.add(leg);
        }

        return group;
    }
}
