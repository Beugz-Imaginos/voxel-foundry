import * as THREE from 'three';

const PREVIEW_COLORS = [0x63e6ff, 0x9b7cff, 0x70f7d2, 0xffd27a];
const BUILD_COLOR = new THREE.Color(0xffc96b);

/**
 * Arcane construction projection.
 *
 * The two instanced voxel layers keep large plans inexpensive while the
 * surrounding grid, scan plane and pylons make the preview readable at a
 * distance. During construction the already placed instances disappear, so
 * the projection visibly turns into the real building.
 */
export class BuildPreview {
    constructor(scene) {
        this.scene = scene;
        this.group = null;
        this.jobId = null;
        this.blocks = [];
        this.blockColors = [];
        this.fillMesh = null;
        this.wireMesh = null;
        this.boundsFrame = null;
        this.grid = null;
        this.runeRing = null;
        this.scanPlane = null;
        this.pylons = null;
        this.crystals = null;
        this.light = null;
        this.bounds = null;
        this.phase = 'idle';
        this.placed = 0;
        this.total = 0;
        this.fade = 1;
        this.finishStartedAt = 0;
        this.lastUpdateTime = 0;
        this._matrix = new THREE.Matrix4();
        this._color = new THREE.Color();
    }

    show(jobId, blocks) {
        this.clear();
        if (!Array.isArray(blocks) || blocks.length === 0) return;

        this.jobId = jobId;
        this.blocks = blocks.map(block => [...block]);
        this.blockColors = this.blocks.map(block => PREVIEW_COLORS[Math.abs(Number(block[3]) || 0) % PREVIEW_COLORS.length]);
        this.total = this.blocks.length;
        this.phase = 'preview';
        this.fade = 1;
        this.placed = 0;
        this.group = new THREE.Group();
        this.group.name = `arcane-build-preview-${jobId}`;
        this.group.renderOrder = 4;

        this.bounds = this._computeBounds(this.blocks);
        this._createVoxelLayers();
        this._createProjectionRig();
        this.scene.add(this.group);
    }

    beginBuild(jobId) {
        if (!this.group || jobId !== this.jobId) return;
        this.phase = 'building';
        this.fillMesh.material.opacity = 0.16;
        this.wireMesh.material.color.copy(BUILD_COLOR);
        this.boundsFrame.material.color.copy(BUILD_COLOR);
        this.scanPlane.material.color.copy(BUILD_COLOR);
        this.light.color.copy(BUILD_COLOR);
    }

    /** Update real construction progress and return the latest impact point. */
    setProgress(jobId, placed, total = this.total) {
        if (!this.group || jobId !== this.jobId) return null;
        this.beginBuild(jobId);
        this.total = Math.max(1, Math.min(Number(total) || this.blocks.length, this.blocks.length));
        this.placed = Math.max(0, Math.min(Number(placed) || 0, this.total));
        this._writeRemainingInstances(this.placed);

        const ratio = this.placed / this.total;
        const height = this.bounds.size.y;
        this.scanPlane.position.y = this.bounds.min.y + 0.04 + height * ratio;
        if (this.placed >= this.total) this.finish(jobId);

        const block = this.blocks[Math.max(0, Math.min(this.placed - 1, this.blocks.length - 1))];
        return block ? { x: block[0], y: block[1], z: block[2] } : null;
    }

    finish(jobId) {
        if (!this.group || jobId !== this.jobId || this.phase === 'finishing') return;
        this.phase = 'finishing';
        this.finishStartedAt = this.lastUpdateTime || performance.now() / 1000;
    }

    clear(jobId = null) {
        if (jobId && jobId !== this.jobId) return;
        if (this.group) {
            this.scene.remove(this.group);
            this.group.traverse(object => {
                object.geometry?.dispose?.();
                if (Array.isArray(object.material)) {
                    object.material.forEach(material => material?.dispose?.());
                } else {
                    object.material?.dispose?.();
                }
            });
        }
        this.group = null;
        this.jobId = null;
        this.blocks = [];
        this.blockColors = [];
        this.fillMesh = null;
        this.wireMesh = null;
        this.boundsFrame = null;
        this.grid = null;
        this.runeRing = null;
        this.scanPlane = null;
        this.pylons = null;
        this.crystals = null;
        this.light = null;
        this.bounds = null;
        this.phase = 'idle';
        this.placed = 0;
        this.total = 0;
        this.fade = 1;
    }

    update(timeSeconds) {
        if (!this.group) return;
        this.lastUpdateTime = timeSeconds;
        const pulse = 0.5 + Math.sin(timeSeconds * 2.7) * 0.5;
        const fastPulse = 0.5 + Math.sin(timeSeconds * 5.4) * 0.5;

        if (this.phase === 'preview') {
            this.fillMesh.material.opacity = (0.105 + pulse * 0.055) * this.fade;
            this.wireMesh.material.opacity = (0.31 + fastPulse * 0.12) * this.fade;
            const scanRatio = (timeSeconds * 0.22) % 1;
            this.scanPlane.position.y = this.bounds.min.y + 0.04 + this.bounds.size.y * scanRatio;
        } else {
            this.fillMesh.material.opacity = (0.09 + pulse * 0.05) * this.fade;
            this.wireMesh.material.opacity = (0.23 + fastPulse * 0.11) * this.fade;
        }

        this.scanPlane.material.opacity = (0.075 + fastPulse * 0.055) * this.fade;
        this.boundsFrame.material.opacity = (0.37 + pulse * 0.22) * this.fade;
        this.pylons.material.opacity = (0.4 + fastPulse * 0.3) * this.fade;
        this.crystals.material.opacity = (0.58 + pulse * 0.35) * this.fade;
        this.grid.material.opacity = 0.19 * this.fade;
        this.runeRing.material.opacity = (0.16 + pulse * 0.08) * this.fade;
        this.runeRing.rotation.z = timeSeconds * 0.08;
        this.light.intensity = (0.65 + pulse * 0.65) * this.fade;

        if (this.phase === 'finishing') {
            const elapsed = Math.max(0, timeSeconds - this.finishStartedAt);
            this.fade = Math.max(0, 1 - elapsed / 1.05);
            this.group.position.y = Math.sin(Math.min(1, elapsed) * Math.PI) * 0.18;
            if (this.fade <= 0) this.clear();
        }
    }

    _createVoxelLayers() {
        const geometry = new THREE.BoxGeometry(1.018, 1.018, 1.018);
        const fillMaterial = new THREE.MeshBasicMaterial({
            color: 0xffffff,
            transparent: true,
            opacity: 0.14,
            depthWrite: false,
            blending: THREE.AdditiveBlending,
            toneMapped: false,
        });
        this.fillMesh = new THREE.InstancedMesh(geometry, fillMaterial, this.blocks.length);
        this.fillMesh.frustumCulled = false;
        this.fillMesh.renderOrder = 4;

        const wireMaterial = new THREE.MeshBasicMaterial({
            color: 0x75e9ff,
            transparent: true,
            opacity: 0.38,
            depthWrite: false,
            wireframe: true,
            blending: THREE.AdditiveBlending,
            toneMapped: false,
        });
        this.wireMesh = new THREE.InstancedMesh(new THREE.BoxGeometry(1.035, 1.035, 1.035), wireMaterial, this.blocks.length);
        this.wireMesh.frustumCulled = false;
        this.wireMesh.renderOrder = 5;

        this._writeRemainingInstances(0);
        this.group.add(this.fillMesh, this.wireMesh);
    }

    _createProjectionRig() {
        const { min, max, center, size } = this.bounds;
        const longestSide = Math.max(size.x, size.z);

        const boundsGeometry = new THREE.EdgesGeometry(new THREE.BoxGeometry(1, 1, 1));
        const boundsMaterial = new THREE.LineBasicMaterial({
            color: 0x7cecff,
            transparent: true,
            opacity: 0.5,
            depthWrite: false,
            blending: THREE.AdditiveBlending,
            toneMapped: false,
        });
        this.boundsFrame = new THREE.LineSegments(boundsGeometry, boundsMaterial);
        this.boundsFrame.position.copy(center);
        this.boundsFrame.scale.copy(size).addScalar(0.25);
        this.boundsFrame.renderOrder = 6;
        this.group.add(this.boundsFrame);

        const gridSize = Math.max(4, Math.ceil(longestSide + 2));
        const divisions = Math.max(4, Math.min(32, gridSize * 2));
        this.grid = new THREE.GridHelper(gridSize, divisions, 0x62e9ff, 0x7659d6);
        this.grid.position.set(center.x, min.y + 0.025, center.z);
        this.grid.material.transparent = true;
        this.grid.material.opacity = 0.19;
        this.grid.material.depthWrite = false;
        this.grid.material.blending = THREE.AdditiveBlending;
        this.grid.renderOrder = 3;
        this.group.add(this.grid);

        const ringOuter = Math.max(2.2, longestSide * 0.68);
        const ringInner = Math.max(1.7, ringOuter - 0.09);
        const ringMaterial = new THREE.MeshBasicMaterial({
            color: 0x9b7cff,
            transparent: true,
            opacity: 0.2,
            side: THREE.DoubleSide,
            depthWrite: false,
            blending: THREE.AdditiveBlending,
            toneMapped: false,
        });
        this.runeRing = new THREE.Mesh(new THREE.RingGeometry(ringInner, ringOuter, 64, 1), ringMaterial);
        this.runeRing.position.set(center.x, min.y + 0.04, center.z);
        this.runeRing.rotation.x = -Math.PI / 2;
        this.runeRing.renderOrder = 4;
        this.group.add(this.runeRing);

        const scanMaterial = new THREE.MeshBasicMaterial({
            color: 0x63e6ff,
            transparent: true,
            opacity: 0.11,
            side: THREE.DoubleSide,
            depthWrite: false,
            blending: THREE.AdditiveBlending,
            toneMapped: false,
        });
        this.scanPlane = new THREE.Mesh(new THREE.PlaneGeometry(size.x + 0.45, size.z + 0.45), scanMaterial);
        this.scanPlane.position.set(center.x, min.y + 0.05, center.z);
        this.scanPlane.rotation.x = -Math.PI / 2;
        this.scanPlane.renderOrder = 7;
        this.group.add(this.scanPlane);

        const pylonPoints = [];
        const pad = 0.34;
        const corners = [
            [min.x - pad, min.z - pad], [max.x + pad, min.z - pad],
            [max.x + pad, max.z + pad], [min.x - pad, max.z + pad],
        ];
        for (const [x, z] of corners) {
            pylonPoints.push(
                x, min.y, z, x, max.y + 0.65, z,
                x - 0.22, min.y, z, x + 0.22, min.y, z,
                x, min.y, z - 0.22, x, min.y, z + 0.22,
                x, max.y + 0.65, z, x, max.y + 0.25, z,
            );
        }
        const pylonGeometry = new THREE.BufferGeometry();
        pylonGeometry.setAttribute('position', new THREE.Float32BufferAttribute(pylonPoints, 3));
        const pylonMaterial = new THREE.LineBasicMaterial({
            color: 0x7cecff,
            transparent: true,
            opacity: 0.65,
            depthWrite: false,
            blending: THREE.AdditiveBlending,
            toneMapped: false,
        });
        this.pylons = new THREE.LineSegments(pylonGeometry, pylonMaterial);
        this.pylons.renderOrder = 6;
        this.group.add(this.pylons);

        const crystalMaterial = new THREE.MeshBasicMaterial({
            color: 0xb18aff,
            transparent: true,
            opacity: 0.82,
            depthWrite: false,
            blending: THREE.AdditiveBlending,
            toneMapped: false,
        });
        this.crystals = new THREE.InstancedMesh(new THREE.OctahedronGeometry(0.16, 0), crystalMaterial, corners.length);
        corners.forEach(([x, z], index) => {
            this._matrix.makeTranslation(x, max.y + 0.65, z);
            this.crystals.setMatrixAt(index, this._matrix);
        });
        this.crystals.instanceMatrix.needsUpdate = true;
        this.crystals.renderOrder = 7;
        this.group.add(this.crystals);

        this.light = new THREE.PointLight(0x63e6ff, 1.1, Math.max(8, longestSide * 2.4), 2);
        this.light.position.set(center.x, center.y, center.z);
        this.group.add(this.light);
    }

    _writeRemainingInstances(startIndex) {
        if (!this.fillMesh || !this.wireMesh) return;
        const remaining = Math.max(0, this.blocks.length - startIndex);
        for (let targetIndex = 0; targetIndex < remaining; targetIndex++) {
            const sourceIndex = startIndex + targetIndex;
            const block = this.blocks[sourceIndex];
            this._matrix.makeTranslation(block[0] + 0.5, block[1] + 0.5, block[2] + 0.5);
            this.fillMesh.setMatrixAt(targetIndex, this._matrix);
            this.wireMesh.setMatrixAt(targetIndex, this._matrix);
            this._color.setHex(this.blockColors[sourceIndex]);
            this.fillMesh.setColorAt(targetIndex, this._color);
        }
        this.fillMesh.count = remaining;
        this.wireMesh.count = remaining;
        this.fillMesh.instanceMatrix.needsUpdate = true;
        this.wireMesh.instanceMatrix.needsUpdate = true;
        if (this.fillMesh.instanceColor) this.fillMesh.instanceColor.needsUpdate = true;
    }

    _computeBounds(blocks) {
        const min = new THREE.Vector3(Infinity, Infinity, Infinity);
        const max = new THREE.Vector3(-Infinity, -Infinity, -Infinity);
        for (const [x, y, z] of blocks) {
            min.min(new THREE.Vector3(x, y, z));
            max.max(new THREE.Vector3(x + 1, y + 1, z + 1));
        }
        const size = max.clone().sub(min);
        const center = min.clone().add(max).multiplyScalar(0.5);
        return { min, max, size, center };
    }
}
