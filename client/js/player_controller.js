/**
 * First-person player controller with WASD, mouse look, gravity, AABB collision,
 * sprint, head bobbing, camera tilt, and landing effects.
 */

import * as THREE from 'three';
import {
    PLAYER_HEIGHT, PLAYER_EYE_HEIGHT, PLAYER_WIDTH,
    PLAYER_SPEED, JUMP_VELOCITY, GRAVITY, FLY_SPEED,
    BLOCK_AIR, BLOCK_WATER, CHUNK_WIDTH, CHUNK_DEPTH,
} from './constants.js';
import { clientWorld } from './world.js';

const SPRINT_MULTIPLIER = 1.65;
const BASE_FOV = 70;
const SPRINT_FOV = 79;

export class PlayerController {
    constructor(camera) {
        this.camera = camera;
        this.position = new THREE.Vector3(0, 30, 0);
        this.velocity = new THREE.Vector3(0, 0, 0);
        this.yaw = 0;
        this.pitch = 0;
        this.onGround = false;
        this.pointerLocked = false;

        // Double jump
        this.jumpCount = 0;
        this.maxJumps = 2;
        this._jumpReleased = true;  // must release space between jumps

        // Sprint & movement state
        this.isSprinting = false;
        this.isMoving = false;

        // Fly mode (toggle with ALT)
        this.flyMode = false;

        // Game mode toggle callback (set by main.js)
        this.onModeToggle = null; // () -> called when TAB pressed

        // Head bob
        this.bobPhase = 0;
        this.bobOffsetY = 0;
        this.bobOffsetX = 0;

        // Camera tilt when strafing
        this.roll = 0;

        // Landing camera dip
        this.landingDip = 0;
        this._wasOnGround = true;
        this._lastLandTime = 0;

        // FOV smoothing
        this.currentFOV = BASE_FOV;
        this.baseFOV = Number(localStorage.getItem('voxelFov')) || BASE_FOV;
        this.currentFOV = this.baseFOV;
        this.sensitivity = Number(localStorage.getItem('voxelSensitivity')) || 1;

        // Step tracking for footstep sounds
        this.stepDistance = 0;

        // Callbacks — set by main.js
        this.onStep = null;
        this.onJump = null;
        this.onLand = null;

        // Shooting callback — set by main.js
        this.onShoot = null;

        // Charge shot state
        this._shootCharging = false;
        this._shootChargeStart = 0;
        this.shootCharge = 0; // 0-1, exposed for UI

        this.keys = {
            forward: false,
            backward: false,
            left: false,
            right: false,
            jump: false,
            sprint: false,
        };

        this._setupPointerLock();
        this._setupKeyboard();
    }

    _setupPointerLock() {
        const canvas = document.querySelector('canvas');
        if (!canvas) return;

        canvas.addEventListener('click', () => {
            if (!this.pointerLocked) {
                try {
                    const request = canvas.requestPointerLock();
                    request?.catch?.(() => {});
                } catch (_) {
                    // Embedded browsers may intentionally deny pointer lock.
                }
            }
        });

        document.addEventListener('pointerlockchange', () => {
            this.pointerLocked = !!document.pointerLockElement;
        });

        document.addEventListener('mousemove', (e) => {
            if (!this.pointerLocked) return;

            const sensitivity = 0.002 * this.sensitivity;
            this.yaw -= e.movementX * sensitivity;
            this.pitch -= e.movementY * sensitivity;

            const limit = Math.PI / 2 - 0.01;
            this.pitch = Math.max(-limit, Math.min(limit, this.pitch));
        });
    }

    _setupKeyboard() {
        document.addEventListener('keydown', (e) => {
            if (e.target.tagName === 'INPUT') return;
            // Prevent ALT from opening browser menus
            if (e.code === 'AltLeft' || e.code === 'AltRight') e.preventDefault();
            // Prevent TAB from switching focus
            if (e.code === 'Tab') e.preventDefault();
            this._setKey(e.code, true);
        });

        document.addEventListener('keyup', (e) => {
            if (e.code === 'AltLeft' || e.code === 'AltRight') e.preventDefault();
            this._setKey(e.code, false);
        });
    }

    _setKey(code, pressed) {
        switch (code) {
            case 'KeyW': this.keys.forward = pressed; break;
            case 'KeyS': this.keys.backward = pressed; break;
            case 'KeyA': this.keys.left = pressed; break;
            case 'KeyD': this.keys.right = pressed; break;
            case 'Space': this.keys.jump = pressed; break;
            case 'ShiftLeft':
            case 'ShiftRight': this.keys.sprint = pressed; break;
            case 'KeyF':
                if (pressed && !this._shootCharging) {
                    this._shootCharging = true;
                    this._shootChargeStart = performance.now();
                } else if (!pressed && this._shootCharging) {
                    const holdTime = (performance.now() - this._shootChargeStart) / 1000;
                    const charge = Math.min(Math.max((holdTime - 0.1) / 1.5, 0), 1);
                    this.onShoot?.(charge);
                    this._shootCharging = false;
                    this.shootCharge = 0;
                }
                break;
            case 'AltLeft':
            case 'AltRight':
                if (pressed) this.flyMode = !this.flyMode;
                break;
            case 'Tab':
                if (pressed) {
                    this.onModeToggle?.();
                }
                break;
        }
    }

    update(dt) {
        if (!this.pointerLocked) return;

        // Movement direction
        const forward = new THREE.Vector3(-Math.sin(this.yaw), 0, -Math.cos(this.yaw));
        const right = new THREE.Vector3(Math.cos(this.yaw), 0, -Math.sin(this.yaw));

        const moveDir = new THREE.Vector3(0, 0, 0);
        if (this.keys.forward) moveDir.add(forward);
        if (this.keys.backward) moveDir.sub(forward);
        if (this.keys.right) moveDir.add(right);
        if (this.keys.left) moveDir.sub(right);
        if (moveDir.lengthSq() > 0) moveDir.normalize();

        this.isMoving = moveDir.lengthSq() > 0;

        // Charge tracking for UI
        if (this._shootCharging) {
            const holdTime = (performance.now() - this._shootChargeStart) / 1000;
            this.shootCharge = Math.min(Math.max((holdTime - 0.1) / 1.5, 0), 1);
        }

        if (this.flyMode) {
            // ---- Fly mode: forward follows look direction (pitch included) ----
            const flySpeed = this.keys.sprint ? FLY_SPEED * 2 : FLY_SPEED;
            const flyForward = new THREE.Vector3(
                -Math.sin(this.yaw) * Math.cos(this.pitch),
                Math.sin(this.pitch),
                -Math.cos(this.yaw) * Math.cos(this.pitch)
            );
            const flyRight = new THREE.Vector3(Math.cos(this.yaw), 0, -Math.sin(this.yaw));

            const flyDir = new THREE.Vector3(0, 0, 0);
            if (this.keys.forward) flyDir.add(flyForward);
            if (this.keys.backward) flyDir.sub(flyForward);
            if (this.keys.right) flyDir.add(flyRight);
            if (this.keys.left) flyDir.sub(flyRight);
            if (flyDir.lengthSq() > 0) flyDir.normalize();

            this.velocity.copy(flyDir).multiplyScalar(flySpeed);
            if (this.keys.jump) this.velocity.y += flySpeed;
            if (this.keys.sprint && !this.isMoving) this.velocity.y = -flySpeed;

            // Apply movement with collision detection
            const halfW = PLAYER_WIDTH / 2;

            this.position.x += this.velocity.x * dt;
            if (this._checkCollision(halfW)) {
                this.position.x -= this.velocity.x * dt;
                this.velocity.x = 0;
            }

            this.position.y += this.velocity.y * dt;
            if (this._checkCollision(halfW)) {
                this.position.y -= this.velocity.y * dt;
                this.velocity.y = 0;
            }

            this.position.z += this.velocity.z * dt;
            if (this._checkCollision(halfW)) {
                this.position.z -= this.velocity.z * dt;
                this.velocity.z = 0;
            }

            this.onGround = false;
            this.isSprinting = false;
        } else {
            // ---- Normal mode ----
            // Sprint: starts on ground, continues in air if keys held
            if (this.onGround) {
                this.isSprinting = this.keys.sprint && this.keys.forward && this.isMoving;
            } else if (!this.keys.sprint || !this.keys.forward) {
                this.isSprinting = false;
            }
            const speed = this.isSprinting ? PLAYER_SPEED * SPRINT_MULTIPLIER : PLAYER_SPEED;

            this.velocity.x = moveDir.x * speed;
            this.velocity.z = moveDir.z * speed;

            if (!this.onGround) {
                this.velocity.y -= GRAVITY * dt;
            }

            if (this.keys.jump && this._jumpReleased && this.jumpCount < this.maxJumps) {
                // Second jump is slightly weaker
                const jumpPower = this.jumpCount === 0 ? JUMP_VELOCITY : JUMP_VELOCITY * 0.8;
                this.velocity.y = jumpPower;
                // Sprint jump: extra forward boost (first jump only)
                if (this.isSprinting && this.jumpCount === 0) {
                    this.velocity.x *= 1.2;
                    this.velocity.z *= 1.2;
                }
                this.jumpCount++;
                this._jumpReleased = false;
                this.onGround = false;
                this.onJump?.();
            }
            // Track space release for double-jump gating
            if (!this.keys.jump) {
                this._jumpReleased = true;
            }

            this._moveWithCollision(dt);
        }

        // Landing detection (debounced to avoid repeated sounds)
        if (this.onGround && !this._wasOnGround) {
            const now = performance.now();
            if (now - this._lastLandTime > 100) {
                this.landingDip = -0.13;
                this.onLand?.();
                this._lastLandTime = now;
            }
        }
        this._wasOnGround = this.onGround;

        // Landing dip recovery (spring)
        this.landingDip *= Math.exp(-12 * dt);
        if (Math.abs(this.landingDip) < 0.001) this.landingDip = 0;

        // Head bob
        if (this.isMoving && this.onGround) {
            const bobSpeed = this.isSprinting ? 14 : 10;
            this.bobPhase += bobSpeed * dt;
            const bobAmount = this.isSprinting ? 0.06 : 0.035;
            this.bobOffsetY = Math.sin(this.bobPhase) * bobAmount;
            this.bobOffsetX = Math.cos(this.bobPhase * 0.5) * bobAmount * 0.4;

            // Footstep tracking
            const hSpeed = Math.sqrt(this.velocity.x ** 2 + this.velocity.z ** 2);
            this.stepDistance += hSpeed * dt;
            const stepLen = this.isSprinting ? 2.8 : 2.2;
            if (this.stepDistance >= stepLen) {
                this.stepDistance -= stepLen;
                this.onStep?.();
            }
        } else {
            // Smoothly return to zero
            this.bobPhase = 0;
            this.bobOffsetY *= 0.85;
            this.bobOffsetX *= 0.85;
            this.stepDistance = 0;
        }

        // Camera roll tilt when strafing
        let targetRoll = 0;
        if (this.keys.left && !this.keys.right) targetRoll = 0.018;
        if (this.keys.right && !this.keys.left) targetRoll = -0.018;
        this.roll += (targetRoll - this.roll) * (1 - Math.exp(-10 * dt));

        // Smooth FOV transition
        const targetFOV = this.isSprinting ? this.baseFOV + (SPRINT_FOV - BASE_FOV) : this.baseFOV;
        this.currentFOV += (targetFOV - this.currentFOV) * (1 - Math.exp(-8 * dt));
        this.camera.fov = this.currentFOV;
        this.camera.updateProjectionMatrix();

        this.syncCamera();
    }

    syncCamera() {
        // Keep the camera at the server spawn even before pointer lock is granted.
        this.camera.position.set(
            this.position.x + this.bobOffsetX,
            this.position.y + PLAYER_EYE_HEIGHT + this.bobOffsetY + this.landingDip,
            this.position.z,
        );
        const euler = new THREE.Euler(this.pitch, this.yaw, this.roll, 'YXZ');
        this.camera.quaternion.setFromEuler(euler);
    }

    setFOV(value) {
        this.baseFOV = Math.max(60, Math.min(90, Number(value) || BASE_FOV));
        if (!this.isSprinting) this.currentFOV = this.baseFOV;
        this.camera.fov = this.currentFOV;
        this.camera.updateProjectionMatrix();
    }

    setSensitivity(value) {
        this.sensitivity = Math.max(0.5, Math.min(2, Number(value) || 1));
    }

    _moveWithCollision(dt) {
        const halfW = PLAYER_WIDTH / 2;

        this.position.x += this.velocity.x * dt;
        if (this._checkCollision(halfW)) {
            this.position.x -= this.velocity.x * dt;
            this.velocity.x = 0;
        }

        this.position.y += this.velocity.y * dt;
        if (this._checkCollision(halfW)) {
            // Undo movement first
            this.position.y -= this.velocity.y * dt;
            if (this.velocity.y < 0) {
                // Snap to ground level
                this.position.y = Math.floor(this.position.y + 0.001);
            }
            this.velocity.y = 0;
        }
        
        // Check if standing on solid ground (probe slightly below feet)
        const groundProbe = 0.05;
        const feetY = this.position.y - groundProbe;
        this.onGround = this._isSolid(Math.floor(this.position.x), Math.floor(feetY), Math.floor(this.position.z));

        // Reset double-jump counter when landing
        if (this.onGround) {
            this.jumpCount = 0;
        }

        this.position.z += this.velocity.z * dt;
        if (this._checkCollision(halfW)) {
            this.position.z -= this.velocity.z * dt;
            this.velocity.z = 0;
        }
    }

    _checkCollision(halfW) {
        const minX = Math.floor(this.position.x - halfW);
        const maxX = Math.floor(this.position.x + halfW);
        const minY = Math.floor(this.position.y);
        const maxY = Math.floor(this.position.y + PLAYER_HEIGHT - 0.01);
        const minZ = Math.floor(this.position.z - halfW);
        const maxZ = Math.floor(this.position.z + halfW);

        for (let bx = minX; bx <= maxX; bx++) {
            for (let by = minY; by <= maxY; by++) {
                for (let bz = minZ; bz <= maxZ; bz++) {
                    if (this._isSolid(bx, by, bz)) return true;
                }
            }
        }
        return false;
    }

    _isSolid(wx, wy, wz) {
        // Treat unloaded chunks as solid to prevent falling through on spawn
        const cx = Math.floor(wx / CHUNK_WIDTH);
        const cz = Math.floor(wz / CHUNK_DEPTH);
        if (!clientWorld.hasChunk(cx, cz)) return true;
        const block = clientWorld.getBlock(wx, wy, wz);
        return block !== BLOCK_AIR && block !== BLOCK_WATER;
    }

    initPointerLock() {
        this._setupPointerLock();
    }
}
