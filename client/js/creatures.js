/**
 * Biome-aware voxel creatures with readable silhouettes and expressive states.
 * The server keeps the existing rabbit/wolf AI; this module turns each animal
 * into a local species adapted to its biome.
 */

import * as THREE from 'three';
import {
    BIOME_PLAINS, BIOME_FOREST, BIOME_HILLS, BIOME_MOUNTAINS, BIOME_DESERT,
} from './constants.js';

const SPECIES = {
    [BIOME_PLAINS]: {
        rabbitName: 'Lièvre solaire', wolfName: 'Chien du crépuscule',
        guardianName: 'Veilleur de l\'Aube', guardian: [0x605979, 0xd8bb78, 0xffd56a, 0x171120],
        rabbit: [0xd8c7a7, 0xf2d98b, 0xffc857, 0x1a1420],
        wolf: [0x4f4a58, 0x8a7f8e, 0xffb347, 0x17101e],
    },
    [BIOME_FOREST]: {
        rabbitName: 'Lièvre-mousse', wolfName: 'Loup des racines',
        guardianName: 'Gardien sylvestre', guardian: [0x294a3d, 0x739064, 0x57f6c7, 0x091812],
        rabbit: [0x526f4d, 0x8fb36a, 0x55f6c5, 0x101d18],
        wolf: [0x243d36, 0x466b55, 0x55f6c5, 0x081612],
    },
    [BIOME_HILLS]: {
        rabbitName: 'Bondisseur de brume', wolfName: 'Loup des vents',
        guardianName: 'Sentinelle des vents', guardian: [0x4d4468, 0x8d7aa8, 0xc18bff, 0x151021],
        rabbit: [0x8b779b, 0xc2add7, 0xc58aff, 0x1c1425],
        wolf: [0x34304c, 0x625a7e, 0xad7cff, 0x120d20],
    },
    [BIOME_MOUNTAINS]: {
        rabbitName: 'Lièvre de givre', wolfName: 'Loup de cristal',
        guardianName: 'Veilleur de l\'orage', guardian: [0x344d5b, 0x7898a7, 0x69ebff, 0x071923],
        rabbit: [0xc8dce2, 0xf2fbff, 0x77eaff, 0x122027],
        wolf: [0x40525d, 0x8197a3, 0x6ee8ff, 0x0b1b24],
    },
    [BIOME_DESERT]: {
        rabbitName: 'Gerboise de braise', wolfName: 'Chacal solaire',
        guardianName: 'Gardien solaire', guardian: [0x6d3d2c, 0xb77644, 0xff713d, 0x260c08],
        rabbit: [0xb87845, 0xe8b86f, 0xff713d, 0x2b130a],
        wolf: [0x633a28, 0xa8663f, 0xff6b32, 0x240d07],
    },
};

const RABBIT_VARIANT_TINTS = [0xffffff, 0xf5ead8, 0xdce6ea, 0xffe0e8];

function standardMaterial(color, emissive = 0x000000, emissiveIntensity = 0) {
    return new THREE.MeshStandardMaterial({
        color,
        roughness: 0.78,
        metalness: 0.04,
        emissive,
        emissiveIntensity,
    });
}

function addBox(parent, size, position, material, userData = null) {
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(...size), material);
    mesh.position.set(...position);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    if (userData) Object.assign(mesh.userData, userData);
    parent.add(mesh);
    return mesh;
}

function addCrystal(parent, position, material, scale = 1) {
    const crystal = addBox(parent, [0.09 * scale, 0.2 * scale, 0.09 * scale], position, material, { isGlow: true });
    crystal.rotation.set(0.18, 0.1, Math.PI / 4);
    return crystal;
}

export class CreatureManager {
    constructor(scene) {
        this.scene = scene;
        this.creatures = new Map();
        this.elapsed = 0;
        this.raycaster = new THREE.Raycaster();
        this.screenCenter = new THREE.Vector2(0, 0);
    }

    addCreature(id, type, x, y, z, yaw, colorVariant, biome = BIOME_PLAINS) {
        if (this.creatures.has(id)) return;
        const safeBiome = SPECIES[biome] ? biome : BIOME_PLAINS;
        const group = type === 'guardian'
            ? this._buildGuardianMesh(safeBiome)
            : type === 'wolf'
                ? this._buildWolfMesh(safeBiome)
                : this._buildRabbitMesh(safeBiome, colorVariant ?? 0);
        group.position.set(x, y, z);
        group.rotation.y = yaw || 0;
        const detailMeshes = [];
        group.traverse((child) => {
            if (child.isMesh) detailMeshes.push(child);
        });
        const farLod = this._buildFarLod(type, safeBiome);
        farLod.visible = false;
        group.add(farLod);
        this.scene.add(group);
        this.creatures.set(id, {
            group,
            type,
            biome: safeBiome,
            detailMeshes,
            farLod,
            usingFarLod: false,
            targetPos: new THREE.Vector3(x, y, z),
            targetYaw: yaw || 0,
            prevPos: new THREE.Vector3(x, y, z),
            motionPhase: Math.random() * Math.PI * 2,
            drowned: false,
            drownRoll: 0,
            state: 'idle',
            stateBlend: 0,
            bondedUntil: 0,
            rejectedUntil: 0,
        });
    }

    updateCreature(id, x, y, z, yaw, drowned, state) {
        const creature = this.creatures.get(id);
        if (!creature) return;
        creature.prevPos.copy(creature.targetPos);
        creature.targetPos.set(x, y, z);
        creature.targetYaw = yaw;
        creature.state = state || 'idle';
        if (drowned && !creature.drowned) creature.drowned = true;
    }

    removeCreature(id) {
        const creature = this.creatures.get(id);
        if (!creature) return;
        this.scene.remove(creature.group);
        const geometries = new Set();
        const materials = new Set();
        creature.group.traverse((child) => {
            if (child.geometry) geometries.add(child.geometry);
            if (child.material) materials.add(child.material);
        });
        geometries.forEach((geometry) => geometry.dispose());
        materials.forEach((material) => material.dispose());
        this.creatures.delete(id);
    }

    getCreaturePosition(id) {
        const creature = this.creatures.get(id);
        return creature ? creature.group.position.clone() : null;
    }

    getLookTarget(camera, maxDistance = 4.8) {
        this.raycaster.setFromCamera(this.screenCenter, camera);
        this.raycaster.far = maxDistance;
        let nearest = null;
        for (const [id, creature] of this.creatures) {
            if (creature.drowned) continue;
            const hit = this.raycaster.intersectObject(creature.group, true)[0];
            if (!hit || (nearest && hit.distance >= nearest.distance)) continue;
            nearest = {
                id,
                distance: hit.distance,
                name: creature.group.userData.speciesName || 'Créature arcanique',
                type: creature.type,
            };
        }
        return nearest;
    }

    markInteracted(id, accepted) {
        const creature = this.creatures.get(id);
        if (!creature) return;
        if (accepted) creature.bondedUntil = this.elapsed + 14;
        else creature.rejectedUntil = this.elapsed + 3;
    }

    animate(dt, nightFactor = 0, cameraPosition = null) {
        this.elapsed += dt;
        for (const [, creature] of this.creatures) {
            const { group } = creature;
            group.position.lerp(creature.targetPos, Math.min(1, 8 * dt));

            if (cameraPosition) {
                const distanceSq = group.position.distanceToSquared(cameraPosition);
                const farDistance = creature.type === 'guardian' ? 34 : 30;
                const nearDistance = creature.type === 'guardian' ? 29 : 26;
                const useFarLod = creature.usingFarLod
                    ? distanceSq > nearDistance * nearDistance
                    : distanceSq > farDistance * farDistance;
                if (useFarLod !== creature.usingFarLod) this._setCreatureLod(creature, useFarLod);
            }

            if (creature.drowned) {
                creature.drownRoll += (Math.PI / 2 - creature.drownRoll) * Math.min(1, 4 * dt);
                group.rotation.z = creature.drownRoll;
                group.userData.glowMaterials?.forEach((material) => { material.emissiveIntensity = 0.05; });
                continue;
            }

            let yawDiff = creature.targetYaw - group.rotation.y;
            while (yawDiff > Math.PI) yawDiff -= Math.PI * 2;
            while (yawDiff < -Math.PI) yawDiff += Math.PI * 2;
            group.rotation.y += yawDiff * Math.min(1, 8 * dt);

            if (creature.usingFarLod) {
                const pulse = Math.sin(this.elapsed * 1.5 + creature.motionPhase);
                creature.farLod.position.y = creature.farLod.userData.baseY + pulse * 0.025;
                creature.farLod.scale.y = 1 + pulse * 0.025;
                const awakened = creature.state === 'enchanted' || creature.state === 'blessing' || creature.state === 'howling';
                creature.farLod.material.emissiveIntensity = 0.12 + nightFactor * 0.22 + (awakened ? 0.16 : 0);
                continue;
            }

            const dx = creature.targetPos.x - creature.prevPos.x;
            const dz = creature.targetPos.z - creature.prevPos.z;
            const speed = Math.sqrt(dx * dx + dz * dz);
            const moving = speed > 0.01;
            const phaseSpeed = creature.type === 'guardian'
                ? 1.4
                : creature.type === 'wolf' ? (moving ? 10 : 2.1) : (moving ? 7.2 : 1.8);
            creature.motionPhase += dt * phaseSpeed;
            const phase = creature.motionPhase;
            const intenseState = creature.state === 'fleeing' || creature.state === 'aggressive'
                || creature.state === 'hunting' || creature.state === 'blessing'
                || creature.state === 'enchanted' || creature.state === 'howling';
            creature.stateBlend += ((intenseState ? 1 : 0) - creature.stateBlend) * Math.min(1, dt * 5);

            const bonded = creature.bondedUntil > this.elapsed ? 1 : 0;
            const rejected = creature.rejectedUntil > this.elapsed ? 1 : 0;

            const glow = 0.6 + nightFactor * 1.25 + creature.stateBlend * 0.6 + bonded * 1.0 + rejected * 0.8 + Math.sin(this.elapsed * 2.4 + phase) * 0.12;
            group.userData.glowMaterials?.forEach((material) => { material.emissiveIntensity = glow; });
            if (group.userData.glowLight) {
                group.userData.glowLight.intensity = 0.16 + nightFactor * 0.48 + creature.stateBlend * 0.25 + bonded * 0.35 + rejected * 0.2;
            }

            if (creature.type === 'guardian') this._animateGuardian(creature, phase, bonded);
            else if (creature.type === 'wolf') this._animateWolf(creature, moving, phase, bonded, rejected);
            else this._animateRabbit(creature, moving, phase, bonded);
        }
    }

    _setCreatureLod(creature, useFarLod) {
        creature.usingFarLod = useFarLod;
        creature.detailMeshes.forEach((mesh) => { mesh.visible = !useFarLod; });
        creature.farLod.visible = useFarLod;
        creature.farLod.position.y = creature.farLod.userData.baseY;
        creature.farLod.scale.set(1, 1, 1);
        creature.group.scale.set(1, 1, 1);
        if (creature.group.userData.glowLight) creature.group.userData.glowLight.visible = !useFarLod;
    }

    _buildFarLod(type, biome) {
        const profile = SPECIES[biome];
        const palette = type === 'guardian' ? profile.guardian : type === 'wolf' ? profile.wolf : profile.rabbit;
        const dimensions = type === 'guardian'
            ? [0.92, 1.82, 0.62]
            : type === 'wolf' ? [0.58, 0.66, 0.96] : [0.42, 0.46, 0.58];
        const baseY = type === 'guardian' ? 0.98 : type === 'wolf' ? 0.35 : 0.25;
        const material = new THREE.MeshLambertMaterial({
            color: palette[0],
            emissive: palette[2],
            emissiveIntensity: 0.14,
        });
        const silhouette = new THREE.Mesh(new THREE.BoxGeometry(...dimensions), material);
        silhouette.position.y = baseY;
        silhouette.castShadow = false;
        silhouette.receiveShadow = false;
        silhouette.userData.baseY = baseY;
        return silhouette;
    }

    _animateRabbit(creature, moving, phase, bonded = 0) {
        const { group } = creature;
        const ears = group.userData.ears || [];
        const legs = group.userData.legs || [];
        const tail = group.userData.tail;
        const head = group.userData.head;
        const body = group.userData.body;
        const fleeing = creature.state === 'fleeing';
        const resting = creature.state === 'resting';
        const grazing = creature.state === 'grazing';
        const socializing = creature.state === 'socializing';
        const enchanted = creature.state === 'enchanted';
        const hop = moving ? Math.abs(Math.sin(phase)) : 0;
        group.position.y += hop * (fleeing ? 0.16 : 0.11);
        if (resting) group.position.y -= 0.09;
        group.scale.y = (resting ? 0.78 : 1) + (moving ? Math.sin(phase * 2) * 0.035 : Math.sin(phase) * 0.015);
        group.scale.x = 1 - (group.scale.y - 1) * 0.45;
        group.scale.z = group.scale.x;
        if (body) body.rotation.x = resting ? 0.08 : moving ? -Math.sin(phase) * 0.045 : Math.sin(phase * 0.55) * 0.018;
        if (head) {
            const targetPitch = grazing ? -0.62 + Math.sin(phase * 0.7) * 0.08
                : resting ? 0.18 : fleeing ? 0.16 : enchanted ? -0.12 : socializing ? -0.08 : -0.04;
            head.rotation.x += (targetPitch - head.rotation.x) * 0.12;
            head.rotation.y = socializing ? Math.sin(phase * 0.45) * 0.12 : 0;
        }
        ears.forEach((ear, index) => {
            const target = fleeing ? (index ? -0.68 : 0.68)
                : resting ? 0.48 + index * 0.08
                    : enchanted ? Math.sin(phase * 1.8 + index) * 0.06
                        : Math.sin(phase + index * 0.7) * 0.11;
            ear.rotation.x += (target - ear.rotation.x) * 0.14;
            ear.rotation.z = ear.userData.restZ + Math.sin(phase * 0.65 + index) * 0.035;
        });
        legs.forEach((leg, index) => {
            leg.rotation.x = moving ? Math.sin(phase + (index < 2 ? 0 : Math.PI)) * 0.42 : 0;
        });
        if (tail) tail.rotation.z = Math.sin(phase * (bonded || enchanted ? 3.4 : 1.7)) * (fleeing ? 0.3 : bonded || enchanted ? 0.34 : 0.13);
    }

    _animateWolf(creature, moving, phase, bonded = 0, rejected = 0) {
        const { group } = creature;
        const legs = group.userData.legs || [];
        const head = group.userData.head;
        const tail = group.userData.tail;
        const body = group.userData.body;
        const eating = creature.state === 'eating';
        const aggressive = creature.state === 'aggressive' || creature.state === 'hunting';
        const howling = creature.state === 'howling';
        const resting = creature.state === 'resting';
        const watching = creature.state === 'watching';
        if (moving) group.position.y += Math.abs(Math.sin(phase)) * 0.055;
        if (resting) group.position.y -= 0.12;
        group.scale.y = (resting ? 0.78 : 1) - (aggressive ? 0.035 : 0) + (moving ? Math.sin(phase * 2) * 0.012 : 0);
        if (body) body.rotation.x = moving ? Math.sin(phase * 2) * 0.018 : 0;
        if (head) {
            const targetPitch = eating ? -0.72 + Math.sin(phase * 1.8) * 0.13
                : howling ? 0.48 + Math.sin(phase * 0.55) * 0.04
                    : resting ? -0.16 : rejected ? 0.24 : aggressive || watching ? 0.16 : bonded ? -0.12 : 0;
            head.rotation.x += (targetPitch - head.rotation.x) * 0.16;
        }
        legs.forEach((leg, index) => {
            const gait = index % 2 === 0 ? 0 : Math.PI;
            leg.rotation.x = moving ? Math.sin(phase + gait) * (aggressive ? 0.56 : 0.38) : (eating && index < 2 ? -0.18 : 0);
        });
        if (tail) {
            const wag = eating ? 0.38 : bonded ? 0.46 : howling ? 0.04 : watching ? 0.1 : aggressive ? 0.08 : 0.18;
            tail.rotation.z = Math.sin(phase * (eating ? 2.8 : 1.25)) * wag;
            tail.rotation.x = resting ? -0.72 : -0.42 + (aggressive || watching ? 0.36 : 0);
        }
    }

    _animateGuardian(creature, phase, bonded = 0) {
        const { group } = creature;
        const blessing = creature.state === 'blessing' || bonded;
        const arms = group.userData.arms || [];
        const crown = group.userData.crown;
        const core = group.userData.core;
        const orbiters = group.userData.orbiters;
        group.position.y += Math.sin(phase * 1.35) * 0.06;
        group.rotation.z = Math.sin(phase * 0.7) * 0.018;
        arms.forEach((arm, index) => {
            const spread = blessing ? 0.58 : 0.18;
            arm.rotation.z += (((index ? -1 : 1) * spread) - arm.rotation.z) * 0.08;
            arm.position.y = 1.13 + Math.sin(phase * 1.2 + index * Math.PI) * 0.08;
        });
        if (orbiters) {
            orbiters.rotation.y = phase * (blessing ? 2.4 : 0.75);
            orbiters.rotation.z = Math.sin(phase * 0.6) * 0.22;
            orbiters.scale.setScalar(blessing ? 1.24 : 1);
        }
        if (crown) crown.rotation.y = phase * 1.8;
        if (core) {
            const pulse = 1 + Math.sin(phase * 3.2) * 0.12 + (blessing ? 0.22 : 0);
            core.scale.setScalar(pulse);
        }
    }

    _buildRabbitMesh(biome, variant) {
        const profile = SPECIES[biome];
        const tint = new THREE.Color(RABBIT_VARIANT_TINTS[variant % RABBIT_VARIANT_TINTS.length]);
        const bodyColor = new THREE.Color(profile.rabbit[0]).multiply(tint);
        const bodyMaterial = standardMaterial(bodyColor);
        const accentMaterial = standardMaterial(profile.rabbit[1]);
        const glowMaterial = standardMaterial(profile.rabbit[2], profile.rabbit[2], 0.8);
        const darkMaterial = standardMaterial(profile.rabbit[3]);
        const group = new THREE.Group();
        group.name = profile.rabbitName;

        const body = addBox(group, [0.38, 0.30, 0.50], [0, 0.25, 0.02], bodyMaterial, { isBody: true });
        addBox(group, [0.30, 0.10, 0.34], [0, 0.15, -0.02], accentMaterial);
        const headPivot = new THREE.Group();
        headPivot.position.set(0, 0.43, -0.29);
        group.add(headPivot);
        addBox(headPivot, [0.29, 0.24, 0.28], [0, 0, -0.11], bodyMaterial);
        addBox(headPivot, [0.17, 0.10, 0.12], [0, -0.05, -0.28], accentMaterial);
        addBox(headPivot, [0.055, 0.055, 0.045], [-0.095, 0.045, -0.245], glowMaterial);
        addBox(headPivot, [0.055, 0.055, 0.045], [0.095, 0.045, -0.245], glowMaterial);
        addBox(headPivot, [0.045, 0.035, 0.035], [0, -0.07, -0.35], darkMaterial);

        const earHeight = biome === BIOME_DESERT ? 0.34 : biome === BIOME_MOUNTAINS ? 0.23 : 0.29;
        const ears = [];
        for (const [index, x] of [-0.075, 0.075].entries()) {
            const ear = addBox(headPivot, [0.065, earHeight, 0.07], [x, 0.18 + earHeight * 0.42, -0.08], accentMaterial, { isEar: true });
            ear.rotation.z = x < 0 ? -0.08 : 0.08;
            ear.userData.restZ = ear.rotation.z;
            ears.push(ear);
            addBox(ear, [0.026, earHeight * 0.68, 0.073], [0, 0.015, -0.002], glowMaterial);
        }

        const tail = addBox(group, biome === BIOME_DESERT ? [0.08, 0.09, 0.28] : [0.13, 0.13, 0.12], [0, 0.27, 0.32], accentMaterial, { isTail: true });
        if (biome === BIOME_DESERT) tail.rotation.x = -0.5;
        const legs = [];
        for (const [x, z] of [[-0.12, -0.14], [0.12, -0.14], [-0.13, 0.17], [0.13, 0.17]]) {
            legs.push(addBox(group, [0.09, 0.15, 0.11], [x, 0.075, z], bodyMaterial, { isLeg: true }));
        }

        if (biome === BIOME_FOREST) {
            for (const [x, z, rotation] of [[-0.13, 0.02, -0.45], [0, 0.07, 0], [0.13, 0.02, 0.45]]) {
                const leaf = addBox(group, [0.18, 0.035, 0.28], [x, 0.43, z], accentMaterial);
                leaf.rotation.y = rotation;
            }
        } else if (biome === BIOME_MOUNTAINS) {
            addCrystal(group, [-0.11, 0.49, 0.06], glowMaterial, 0.8);
            addCrystal(group, [0.02, 0.52, 0.09], glowMaterial, 1.0);
            addCrystal(group, [0.14, 0.47, 0.12], glowMaterial, 0.66);
        } else if (biome === BIOME_HILLS) {
            addCrystal(group, [0, 0.48, 0.11], glowMaterial, 0.72);
        } else if (biome === BIOME_PLAINS) {
            addBox(group, [0.24, 0.035, 0.16], [0, 0.42, 0.13], glowMaterial);
        }

        group.userData = {
            body, head: headPivot, ears, legs, tail,
            glowMaterials: [glowMaterial],
            speciesName: profile.rabbitName,
        };
        return group;
    }

    _buildWolfMesh(biome) {
        const profile = SPECIES[biome];
        const bodyMaterial = standardMaterial(profile.wolf[0]);
        const accentMaterial = standardMaterial(profile.wolf[1]);
        const glowMaterial = standardMaterial(profile.wolf[2], profile.wolf[2], 0.9);
        const darkMaterial = standardMaterial(profile.wolf[3]);
        const group = new THREE.Group();
        group.name = profile.wolfName;

        const body = addBox(group, [0.52, 0.40, 0.88], [0, 0.47, 0.04], bodyMaterial, { isBody: true });
        addBox(group, [0.46, 0.12, 0.65], [0, 0.30, -0.02], accentMaterial);
        addBox(group, [0.61, 0.45, 0.25], [0, 0.52, -0.25], accentMaterial);
        for (const x of [-0.29, 0.29]) addBox(group, [0.13, 0.18, 0.31], [x, 0.58, -0.18], bodyMaterial);

        const headPivot = new THREE.Group();
        headPivot.position.set(0, 0.61, -0.44);
        group.add(headPivot);
        addBox(headPivot, [0.39, 0.32, 0.40], [0, 0, -0.13], bodyMaterial);
        addBox(headPivot, [0.24, 0.15, 0.26], [0, -0.06, -0.42], accentMaterial);
        addBox(headPivot, [0.10, 0.07, 0.06], [0, -0.04, -0.57], darkMaterial);
        addBox(headPivot, [0.07, 0.07, 0.055], [-0.13, 0.07, -0.34], glowMaterial);
        addBox(headPivot, [0.07, 0.07, 0.055], [0.13, 0.07, -0.34], glowMaterial);
        for (const x of [-0.14, 0.14]) {
            const ear = addBox(headPivot, [0.11, 0.22, 0.10], [x, 0.24, -0.10], bodyMaterial);
            ear.rotation.z = x < 0 ? -0.24 : 0.24;
            addBox(ear, [0.05, 0.13, 0.105], [0, 0.01, 0], glowMaterial);
        }

        const legs = [];
        for (const [x, z] of [[-0.18, -0.28], [0.18, -0.28], [-0.18, 0.29], [0.18, 0.29]]) {
            const leg = addBox(group, [0.13, 0.34, 0.14], [x, 0.17, z], bodyMaterial, { isLeg: true });
            addBox(leg, [0.17, 0.08, 0.23], [0, -0.15, -0.035], darkMaterial);
            legs.push(leg);
        }

        const tailPivot = new THREE.Group();
        tailPivot.position.set(0, 0.58, 0.45);
        tailPivot.userData.isTail = true;
        group.add(tailPivot);
        const tailA = addBox(tailPivot, [0.18, 0.18, 0.34], [0, 0, 0.13], bodyMaterial);
        tailA.rotation.x = -0.42;
        const tailB = addBox(tailPivot, [0.15, 0.15, 0.30], [0, 0.13, 0.37], accentMaterial);
        tailB.rotation.x = -0.68;

        const crystalCount = biome === BIOME_MOUNTAINS ? 5 : biome === BIOME_FOREST ? 2 : 3;
        for (let i = 0; i < crystalCount; i++) {
            addCrystal(group, [(i - (crystalCount - 1) / 2) * 0.12, 0.76 + (i % 2) * 0.05, -0.08 + i * 0.11], glowMaterial, 0.8 + (i % 3) * 0.15);
        }
        if (biome === BIOME_DESERT) {
            addBox(group, [0.58, 0.06, 0.18], [0, 0.70, 0.24], glowMaterial);
        }

        const glowLight = new THREE.PointLight(profile.wolf[2], 0.3, 3.2, 2);
        glowLight.position.set(0, 0.69, -0.58);
        group.add(glowLight);
        group.userData = {
            body, head: headPivot, legs, tail: tailPivot,
            glowMaterials: [glowMaterial], glowLight,
            speciesName: profile.wolfName,
        };
        return group;
    }

    _buildGuardianMesh(biome) {
        const profile = SPECIES[biome];
        const stoneMaterial = standardMaterial(profile.guardian[0]);
        const plateMaterial = standardMaterial(profile.guardian[1]);
        const glowMaterial = standardMaterial(profile.guardian[2], profile.guardian[2], 1.15);
        const darkMaterial = standardMaterial(profile.guardian[3]);
        darkMaterial.metalness = 0.28;
        const group = new THREE.Group();
        group.name = profile.guardianName;

        const lower = addBox(group, [0.48, 0.32, 0.42], [0, 0.53, 0], darkMaterial);
        lower.rotation.y = Math.PI / 4;
        const body = addBox(group, [0.72, 0.92, 0.48], [0, 1.06, 0], stoneMaterial, { isBody: true });
        addBox(group, [0.82, 0.16, 0.56], [0, 1.39, 0], plateMaterial);
        addBox(group, [0.54, 0.12, 0.53], [0, 0.72, 0], plateMaterial);
        const core = addBox(group, [0.24, 0.34, 0.12], [0, 1.08, -0.29], glowMaterial, { isGlow: true });
        core.rotation.z = Math.PI / 4;

        const headPivot = new THREE.Group();
        headPivot.position.set(0, 1.72, -0.02);
        group.add(headPivot);
        addBox(headPivot, [0.46, 0.40, 0.42], [0, 0, 0], stoneMaterial);
        addBox(headPivot, [0.34, 0.08, 0.44], [0, 0.03, -0.03], plateMaterial);
        addBox(headPivot, [0.12, 0.075, 0.045], [0, 0.02, -0.225], glowMaterial);
        for (const x of [-0.15, 0.15]) addBox(headPivot, [0.055, 0.055, 0.04], [x, 0.02, -0.23], glowMaterial);
        const crown = addCrystal(headPivot, [0, 0.34, 0], glowMaterial, 1.65);
        addCrystal(headPivot, [-0.18, 0.25, 0.03], glowMaterial, 0.9);
        addCrystal(headPivot, [0.18, 0.25, 0.03], glowMaterial, 0.9);

        const arms = [];
        for (const [index, x] of [-0.56, 0.56].entries()) {
            const arm = new THREE.Group();
            arm.position.set(x, 1.13, 0);
            group.add(arm);
            addBox(arm, [0.28, 0.58, 0.34], [0, -0.12, 0], stoneMaterial);
            addBox(arm, [0.34, 0.16, 0.40], [0, 0.17, 0], plateMaterial);
            addCrystal(arm, [0, -0.48, -0.02], glowMaterial, 1.0);
            arm.rotation.z = index ? -0.18 : 0.18;
            arms.push(arm);
        }

        for (const [x, z, scale] of [[-0.24, 0.04, 0.9], [0.24, 0.04, 0.9], [0, 0.23, 0.72]]) {
            const shard = addCrystal(group, [x, 0.22, z], glowMaterial, scale);
            shard.rotation.z += x < 0 ? -0.35 : 0.35;
        }
        const orbiters = new THREE.Group();
        orbiters.position.y = 1.18;
        group.add(orbiters);
        for (let i = 0; i < 3; i++) {
            const angle = i * Math.PI * 2 / 3;
            addCrystal(orbiters, [Math.cos(angle) * 0.86, (i - 1) * 0.12, Math.sin(angle) * 0.86], glowMaterial, 0.72);
        }

        const glowLight = new THREE.PointLight(profile.guardian[2], 0.55, 5.4, 2);
        glowLight.position.set(0, 1.1, -0.36);
        group.add(glowLight);
        group.userData = {
            body, head: headPivot, arms, crown, core, orbiters,
            glowMaterials: [glowMaterial], glowLight,
            speciesName: profile.guardianName,
        };
        return group;
    }
}
