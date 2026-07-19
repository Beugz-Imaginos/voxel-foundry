/**
 * Block interaction: DDA voxel raycasting, break/place blocks, highlight.
 */

import * as THREE from 'three';
import { REACH_DISTANCE, BLOCK_AIR, BLOCK_WATER, BLOCK_DIAMOND, PLACEABLE_BLOCKS, PLAYER_HEIGHT, PLAYER_WIDTH } from './constants.js';
import { clientWorld } from './world.js';
import { network } from './network.js';

export class BlockInteraction {
    constructor(camera, scene, controller = null) {
        this.camera = camera;
        this.scene = scene;
        this.controller = controller;
        this.selectedIndex = 0; // index into PLACEABLE_BLOCKS
        this.selectedBlock = PLACEABLE_BLOCKS[0];

        // Game mode: 'creation' or 'portal'
        this.gameMode = 'creation';

        // Block highlight wireframe (white for visibility)
        this.highlightMesh = new THREE.LineSegments(
            new THREE.EdgesGeometry(new THREE.BoxGeometry(1.01, 1.01, 1.01)),
            new THREE.LineBasicMaterial({ color: 0xffffff, linewidth: 2, transparent: true, opacity: 0.6 })
        );
        this.highlightMesh.visible = false;
        scene.add(this.highlightMesh);

        this.targetBlock = null;  // { x, y, z }
        this.placementPos = null; // { x, y, z }
        this._highlightTime = 0;

        // Callbacks set by main.js for effects
        this.onBreak = null;  // (x, y, z, blockType)
        this.onPlace = null;  // (x, y, z, blockType)
        this.onSelect = null; // ()
        this.onInspect = null; // (x, y, z, blockType)
        this.onInteract = null; // () => true when a contextual interaction consumed E
        this.onTargetChange = null; // (target, blockType)
        this._lastTargetKey = '';
        this.onPortalShoot = null; // (color) — 'blue' or 'orange'

        this._setupInput();
    }

    _setupInput() {
        document.addEventListener('mousedown', (e) => {
            if (!document.pointerLockElement) return;
            if (this.gameMode === 'portal') {
                if (e.button === 0) this.onPortalShoot?.('blue');
                else if (e.button === 2) this.onPortalShoot?.('orange');
                return;
            }
            if (e.button === 0) this._breakBlock();       // Left click
            else if (e.button === 2) this._placeBlock();   // Right click
        });

        document.addEventListener('contextmenu', (e) => e.preventDefault());

        // Number keys for block selection (supports AZERTY via e.code)
        document.addEventListener('keydown', (e) => {
            if (e.target.tagName === 'INPUT') return;
            let num = parseInt(e.key);
            if (isNaN(num)) {
                const m = e.code.match(/^Digit(\d)$/);
                if (m) num = parseInt(m[1]);
            }
            if (num >= 1 && num <= PLACEABLE_BLOCKS.length) {
                this.selectedIndex = num - 1;
                this.selectedBlock = PLACEABLE_BLOCKS[this.selectedIndex];
                this._updateSelector();
                this.onSelect?.();
            }
            if (e.code === 'KeyE' && document.pointerLockElement) {
                if (this.onInteract?.()) return;
                if (this.targetBlock) {
                    const { x, y, z } = this.targetBlock;
                    this.onInspect?.(x, y, z, clientWorld.getBlock(x, y, z));
                }
            }
        });

        // Scroll wheel for block selection
        document.addEventListener('wheel', (e) => {
            if (!document.pointerLockElement) return;
            if (e.deltaY > 0) {
                this.selectedIndex = (this.selectedIndex + 1) % PLACEABLE_BLOCKS.length;
            } else {
                this.selectedIndex = (this.selectedIndex - 1 + PLACEABLE_BLOCKS.length) % PLACEABLE_BLOCKS.length;
            }
            this.selectedBlock = PLACEABLE_BLOCKS[this.selectedIndex];
            this._updateSelector();
            this.onSelect?.();
        });
    }

    update() {
        this.targetBlock = null;
        this.placementPos = null;

        // Ray from camera center
        const dir = new THREE.Vector3(0, 0, -1);
        dir.applyQuaternion(this.camera.quaternion);

        const origin = this.camera.position.clone();
        const result = this._raycast(origin, dir, REACH_DISTANCE);

        if (result) {
            this.targetBlock = result.block;
            this.placementPos = result.placement;
            this.highlightMesh.position.set(
                result.block.x + 0.5,
                result.block.y + 0.5,
                result.block.z + 0.5
            );
            this.highlightMesh.visible = true;

            // Pulsing highlight
            this._highlightTime += 0.05;
            const pulse = 1.0 + Math.sin(this._highlightTime) * 0.015;
            this.highlightMesh.scale.setScalar(pulse);
            this.highlightMesh.material.opacity = 0.45 + Math.sin(this._highlightTime * 1.5) * 0.2;
        } else {
            this.highlightMesh.visible = false;
            this._highlightTime = 0;
        }
        const nextKey = this.targetBlock
            ? `${this.targetBlock.x},${this.targetBlock.y},${this.targetBlock.z}`
            : '';
        if (nextKey !== this._lastTargetKey) {
            this._lastTargetKey = nextKey;
            const type = this.targetBlock
                ? clientWorld.getBlock(this.targetBlock.x, this.targetBlock.y, this.targetBlock.z)
                : BLOCK_AIR;
            this.onTargetChange?.(this.targetBlock, type);
        }
    }

    /**
     * DDA voxel traversal (Amanatides & Woo algorithm).
     */
    _raycast(origin, direction, maxDist) {
        let x = Math.floor(origin.x);
        let y = Math.floor(origin.y);
        let z = Math.floor(origin.z);

        const stepX = direction.x >= 0 ? 1 : -1;
        const stepY = direction.y >= 0 ? 1 : -1;
        const stepZ = direction.z >= 0 ? 1 : -1;

        const tDeltaX = direction.x !== 0 ? Math.abs(1 / direction.x) : Infinity;
        const tDeltaY = direction.y !== 0 ? Math.abs(1 / direction.y) : Infinity;
        const tDeltaZ = direction.z !== 0 ? Math.abs(1 / direction.z) : Infinity;

        let tMaxX = direction.x !== 0
            ? ((stepX > 0 ? (x + 1 - origin.x) : (origin.x - x)) * tDeltaX)
            : Infinity;
        let tMaxY = direction.y !== 0
            ? ((stepY > 0 ? (y + 1 - origin.y) : (origin.y - y)) * tDeltaY)
            : Infinity;
        let tMaxZ = direction.z !== 0
            ? ((stepZ > 0 ? (z + 1 - origin.z) : (origin.z - z)) * tDeltaZ)
            : Infinity;

        let prevX = x, prevY = y, prevZ = z;
        let dist = 0;

        while (dist < maxDist) {
            const block = clientWorld.getBlock(x, y, z);
            if (block !== BLOCK_AIR && block !== BLOCK_WATER) {
                return {
                    block: { x, y, z },
                    placement: { x: prevX, y: prevY, z: prevZ },
                };
            }

            prevX = x;
            prevY = y;
            prevZ = z;

            if (tMaxX < tMaxY) {
                if (tMaxX < tMaxZ) {
                    dist = tMaxX;
                    tMaxX += tDeltaX;
                    x += stepX;
                } else {
                    dist = tMaxZ;
                    tMaxZ += tDeltaZ;
                    z += stepZ;
                }
            } else {
                if (tMaxY < tMaxZ) {
                    dist = tMaxY;
                    tMaxY += tDeltaY;
                    y += stepY;
                } else {
                    dist = tMaxZ;
                    tMaxZ += tDeltaZ;
                    z += stepZ;
                }
            }
        }

        return null;
    }

    _breakBlock() {
        if (this.targetBlock) {
            const bt = clientWorld.getBlock(this.targetBlock.x, this.targetBlock.y, this.targetBlock.z);
            network.sendBlockBreak(this.targetBlock.x, this.targetBlock.y, this.targetBlock.z);
            this.onBreak?.(this.targetBlock.x, this.targetBlock.y, this.targetBlock.z, bt);
        }
    }

    _placeBlock() {
        if (this.placementPos) {
            // Place the block
            network.sendBlockPlace(
                this.placementPos.x, this.placementPos.y, this.placementPos.z,
                this.selectedBlock
            );
            this.onPlace?.(this.placementPos.x, this.placementPos.y, this.placementPos.z, this.selectedBlock);
            
            // Push player up if block overlaps with them
            if (this.controller && this._wouldOverlapPlayer(this.placementPos)) {
                this.controller.position.y = this.placementPos.y + 1.001;
                this.controller.velocity.y = 0;
                this.controller.onGround = true;
            }
        }
    }

    _wouldOverlapPlayer(blockPos) {
        const pos = this.controller.position;
        const halfW = PLAYER_WIDTH / 2;
        
        // Player AABB
        const pMinX = pos.x - halfW;
        const pMaxX = pos.x + halfW;
        const pMinY = pos.y;
        const pMaxY = pos.y + PLAYER_HEIGHT;
        const pMinZ = pos.z - halfW;
        const pMaxZ = pos.z + halfW;
        
        // Block AABB
        const bMinX = blockPos.x;
        const bMaxX = blockPos.x + 1;
        const bMinY = blockPos.y;
        const bMaxY = blockPos.y + 1;
        const bMinZ = blockPos.z;
        const bMaxZ = blockPos.z + 1;
        
        // Check AABB intersection
        return pMinX < bMaxX && pMaxX > bMinX &&
               pMinY < bMaxY && pMaxY > bMinY &&
               pMinZ < bMaxZ && pMaxZ > bMinZ;
    }

    _updateSelector() {
        // Update UI (called from main.js buildBlockSelector)
        const slots = document.querySelectorAll('.block-slot');
        slots.forEach((slot, i) => {
            slot.classList.toggle('selected', i === this.selectedIndex);
        });
    }

    setSelectedBlock(blockType) {
        const idx = PLACEABLE_BLOCKS.indexOf(blockType);
        if (idx >= 0) {
            this.selectedIndex = idx;
            this.selectedBlock = blockType;
            this._updateSelector();
        }
    }
}
