import * as THREE from 'three';

function toolMaterial(color, options = {}) {
    return new THREE.MeshStandardMaterial({
        color,
        roughness: options.roughness ?? 0.58,
        metalness: options.metalness ?? 0.18,
        emissive: options.emissive ?? 0x000000,
        emissiveIntensity: options.emissiveIntensity ?? 0,
        depthTest: false,
        depthWrite: false,
        fog: false,
    });
}

function addBox(parent, size, position, material, rotation = null) {
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(...size), material);
    mesh.position.set(...position);
    if (rotation) mesh.rotation.set(...rotation);
    mesh.renderOrder = 1000;
    mesh.frustumCulled = false;
    parent.add(mesh);
    return mesh;
}

/** Camera-attached voxel forge tool with action, charge and locomotion motion. */
export class FirstPersonTool {
    constructor(scene, camera) {
        this.scene = scene;
        this.camera = camera;
        this.elapsed = 0;
        this.action = '';
        this.actionAge = 1;
        this.actionDuration = 0.32;
        this.mode = 'creation';
        this.basePosition = new THREE.Vector3(0.50, -0.48, -0.88);
        this.targetPosition = new THREE.Vector3();
        this.targetRotation = new THREE.Euler();

        this.group = this._buildTool();
        this.group.position.copy(this.basePosition);
        this.group.rotation.set(-0.12, -0.12, -0.12);
        this.camera.add(this.group);
        if (!this.camera.parent) this.scene.add(this.camera);
    }

    _buildTool() {
        const group = new THREE.Group();
        group.name = 'Outil de forge arcanique';

        this.darkMaterial = toolMaterial(0x161321, { roughness: 0.72, metalness: 0.12 });
        this.metalMaterial = toolMaterial(0x4b465f, { roughness: 0.38, metalness: 0.72 });
        this.trimMaterial = toolMaterial(0x9c79d8, { roughness: 0.42, metalness: 0.44 });
        this.glowMaterial = toolMaterial(0x60eaff, {
            roughness: 0.22,
            metalness: 0.12,
            emissive: 0x30cce8,
            emissiveIntensity: 1.25,
        });
        this.portalBlueMaterial = toolMaterial(0x4de4ff, {
            roughness: 0.2,
            emissive: 0x159fd4,
            emissiveIntensity: 1.1,
        });
        this.portalOrangeMaterial = toolMaterial(0xff954d, {
            roughness: 0.2,
            emissive: 0xe84e16,
            emissiveIntensity: 1.1,
        });
        this.skinMaterial = toolMaterial(0x8c614d, { roughness: 0.86, metalness: 0 });

        // Hand and armored wrist anchor the object to the lower-right foreground.
        addBox(group, [0.22, 0.24, 0.28], [0.14, -0.12, 0.06], this.skinMaterial, [0.12, 0, -0.12]);
        addBox(group, [0.29, 0.30, 0.34], [0.05, 0.04, -0.04], this.darkMaterial, [0.08, 0, -0.08]);
        addBox(group, [0.34, 0.08, 0.39], [0.05, 0.11, -0.04], this.trimMaterial, [0.08, 0, -0.08]);

        const shaft = new THREE.Group();
        shaft.position.set(-0.03, 0.25, -0.03);
        shaft.rotation.set(-0.66, 0.08, -0.20);
        group.add(shaft);
        addBox(shaft, [0.13, 0.92, 0.14], [0, 0.36, 0], this.darkMaterial);
        for (const y of [0.02, 0.30, 0.58]) {
            const rune = addBox(shaft, [0.155, 0.075, 0.16], [0, y, -0.008], this.glowMaterial, [0, 0, Math.PI / 4]);
            rune.scale.set(0.62, 1, 0.62);
        }

        this.head = new THREE.Group();
        this.head.position.set(0, 0.88, 0);
        shaft.add(this.head);
        addBox(this.head, [0.58, 0.22, 0.25], [0, 0, 0], this.darkMaterial, [0, 0.06, 0]);
        addBox(this.head, [0.44, 0.12, 0.30], [0, 0.07, 0], this.metalMaterial, [0, 0.06, 0]);

        this.crystal = addBox(this.head, [0.24, 0.48, 0.24], [0, 0.31, -0.01], this.glowMaterial, [0.08, 0, Math.PI / 4]);
        addBox(this.crystal, [0.11, 0.31, 0.25], [0, 0.02, 0], this.glowMaterial, [0, 0, Math.PI / 4]);
        this.selectedGem = addBox(this.head, [0.12, 0.12, 0.12], [0, -0.01, -0.18], this.glowMaterial, [0, 0, Math.PI / 4]);

        this.portalProngs = new THREE.Group();
        this.portalProngs.visible = false;
        this.head.add(this.portalProngs);
        const blue = addBox(this.portalProngs, [0.12, 0.42, 0.12], [-0.23, 0.24, 0], this.portalBlueMaterial, [0.05, 0, -0.42]);
        const orange = addBox(this.portalProngs, [0.12, 0.42, 0.12], [0.23, 0.24, 0], this.portalOrangeMaterial, [0.05, 0, 0.42]);
        blue.userData.portalProng = true;
        orange.userData.portalProng = true;

        this.light = new THREE.PointLight(0x5deaff, 0.7, 3.6, 2);
        this.light.position.set(-0.10, 0.72, -0.42);
        group.add(this.light);
        group.traverse((child) => { child.frustumCulled = false; });
        return group;
    }

    setMode(mode) {
        this.mode = mode;
        const portal = mode === 'portal';
        this.portalProngs.visible = portal;
        this.crystal.visible = !portal;
        this.light.color.setHex(portal ? 0xb06cff : 0x5deaff);
        this.kick('mode', 1);
    }

    setAccent(color) {
        const safe = new THREE.Color(color ?? 0x5deaff);
        this.glowMaterial.color.copy(safe).lerp(new THREE.Color(0xffffff), 0.16);
        this.glowMaterial.emissive.copy(safe).multiplyScalar(0.72);
        this.selectedGem.material = this.glowMaterial;
    }

    kick(action, intensity = 1) {
        this.action = action;
        this.actionAge = 0;
        this.actionDuration = Math.max(0.18, 0.34 / Math.max(0.65, intensity));
    }

    update(dt, controller, charge = 0, resonance = 0) {
        this.elapsed += dt;
        this.actionAge += dt;
        this.group.visible = Boolean(document.pointerLockElement);
        if (!this.group.visible) return;

        const moving = Boolean(controller?.isMoving && controller?.onGround);
        const sprinting = Boolean(controller?.isSprinting);
        const walkPhase = controller?.bobPhase || this.elapsed * 1.4;
        const bobScale = moving ? (sprinting ? 0.040 : 0.025) : 0.008;
        const idle = Math.sin(this.elapsed * 1.7) * 0.008;
        this.targetPosition.copy(this.basePosition);
        this.targetPosition.x += Math.cos(walkPhase * 0.5) * bobScale * 0.7;
        this.targetPosition.y += Math.abs(Math.sin(walkPhase)) * bobScale + idle;
        this.targetPosition.y += (controller?.landingDip || 0) * 0.45;
        this.targetPosition.z -= charge * 0.08;

        this.targetRotation.set(
            -0.12 + Math.sin(walkPhase) * bobScale * 1.5 - charge * 0.16,
            -0.12 + Math.cos(walkPhase * 0.5) * bobScale,
            -0.12 + Math.cos(walkPhase) * bobScale * 1.6 - charge * 0.10,
        );

        const progress = Math.min(1, this.actionAge / this.actionDuration);
        const motion = Math.sin(progress * Math.PI);
        if (progress < 1) {
            if (this.action === 'break') {
                this.targetRotation.x -= motion * 0.62;
                this.targetRotation.z += motion * 0.32;
                this.targetPosition.z -= motion * 0.16;
            } else if (this.action === 'place') {
                this.targetPosition.z -= motion * 0.26;
                this.targetRotation.x += motion * 0.18;
            } else if (this.action === 'shoot' || this.action === 'portal') {
                this.targetPosition.z += motion * 0.18;
                this.targetRotation.x += motion * 0.24;
            } else if (this.action === 'inspect') {
                this.targetPosition.x -= motion * 0.18;
                this.targetPosition.y += motion * 0.22;
                this.targetRotation.z += motion * 0.22;
            } else if (this.action === 'select' || this.action === 'mode') {
                this.targetRotation.y += motion * 0.28;
            }
        }

        const follow = 1 - Math.exp(-dt * 15);
        this.group.position.lerp(this.targetPosition, follow);
        this.group.rotation.x += (this.targetRotation.x - this.group.rotation.x) * follow;
        this.group.rotation.y += (this.targetRotation.y - this.group.rotation.y) * follow;
        this.group.rotation.z += (this.targetRotation.z - this.group.rotation.z) * follow;

        const pulse = 1 + Math.sin(this.elapsed * (3.2 + charge * 5)) * 0.035 + charge * 0.22 + resonance * 0.08;
        this.crystal.scale.setScalar(pulse);
        this.portalProngs.scale.setScalar(1 + charge * 0.08);
        this.glowMaterial.emissiveIntensity = 1.15 + charge * 2.6 + resonance * 1.1;
        this.portalBlueMaterial.emissiveIntensity = 1.0 + charge * 2.1;
        this.portalOrangeMaterial.emissiveIntensity = 1.0 + charge * 2.1;
        this.light.intensity = 0.65 + charge * 1.6 + resonance * 0.8;
        this.light.distance = 3.4 + charge * 2.8 + resonance * 1.2;
    }
}
