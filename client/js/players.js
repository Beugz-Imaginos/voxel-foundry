/**
 * Renders other connected players as box figures with random skins,
 * arms, legs, name labels, and walking animation.
 */

import * as THREE from 'three';

// Skin tone palette
const SKIN_TONES = [0xFFCC99, 0xF5C08B, 0xD4A76A, 0xC68642, 0x8D5524, 0xFFDBAC];

export class PlayerManager {
    constructor(scene) {
        this.scene = scene;
        this.players = new Map(); // id -> { group, targetPos, targetYaw, ... }
    }

    addPlayer(id, name, x, y, z) {
        if (this.players.has(id)) return;

        const isBot = name.startsWith('[BOT]');
        const group = new THREE.Group();

        // Generate deterministic skin from player ID
        const hash = this._hashId(id);
        const skinTone = isBot ? 0xFFDDAA : SKIN_TONES[hash % SKIN_TONES.length];
        const shirtColor = isBot ? 0x5588FF : new THREE.Color().setHSL(
            ((hash * 7) % 1000) / 1000, 0.65, 0.45
        );
        const pantsColor = isBot ? 0x334499 : new THREE.Color().setHSL(
            ((hash * 13 + 500) % 1000) / 1000, 0.50, 0.35
        );

        // Body (torso)
        const bodyGeo = new THREE.BoxGeometry(0.5, 0.7, 0.3);
        const bodyMat = new THREE.MeshLambertMaterial({ color: shirtColor });
        const body = new THREE.Mesh(bodyGeo, bodyMat);
        body.position.y = 0.95;
        body.castShadow = true;
        group.add(body);

        // Head
        const headGeo = new THREE.BoxGeometry(0.4, 0.4, 0.4);
        const headMat = new THREE.MeshLambertMaterial({ color: skinTone });
        const head = new THREE.Mesh(headGeo, headMat);
        head.position.y = 1.5;
        head.castShadow = true;
        group.add(head);

        // Bot face: eyes + mouth (face is on -Z side, the forward direction)
        if (isBot) {
            const eyeMat = new THREE.MeshLambertMaterial({ color: 0x222222 });
            const pupilMat = new THREE.MeshLambertMaterial({ color: 0x44BBFF });
            // Left eye
            const eyeGeo = new THREE.BoxGeometry(0.08, 0.08, 0.02);
            const eyeL = new THREE.Mesh(eyeGeo, pupilMat);
            eyeL.position.set(-0.09, 1.54, -0.2);
            group.add(eyeL);
            // Right eye
            const eyeR = new THREE.Mesh(eyeGeo, pupilMat);
            eyeR.position.set(0.09, 1.54, -0.2);
            group.add(eyeR);
            // Pupils (smaller, darker)
            const pupilGeo = new THREE.BoxGeometry(0.04, 0.04, 0.02);
            const pupilL = new THREE.Mesh(pupilGeo, eyeMat);
            pupilL.position.set(-0.09, 1.54, -0.21);
            group.add(pupilL);
            const pupilR = new THREE.Mesh(pupilGeo, eyeMat);
            pupilR.position.set(0.09, 1.54, -0.21);
            group.add(pupilR);
            // Smile
            const smileGeo = new THREE.BoxGeometry(0.14, 0.03, 0.02);
            const smileMat = new THREE.MeshLambertMaterial({ color: 0xCC4444 });
            const smile = new THREE.Mesh(smileGeo, smileMat);
            smile.position.set(0, 1.42, -0.21);
            group.add(smile);
        }

        // Arms (2)
        const armGeo = new THREE.BoxGeometry(0.18, 0.65, 0.22);
        const armMat = new THREE.MeshLambertMaterial({ color: shirtColor });
        const armL = new THREE.Mesh(armGeo, armMat);
        armL.position.set(-0.34, 0.95, 0);
        armL.castShadow = true;
        group.add(armL);
        const armR = new THREE.Mesh(armGeo, armMat);
        armR.position.set(0.34, 0.95, 0);
        armR.castShadow = true;
        group.add(armR);

        // Legs (2)
        const legGeo = new THREE.BoxGeometry(0.22, 0.6, 0.25);
        const legMat = new THREE.MeshLambertMaterial({ color: pantsColor });
        const legL = new THREE.Mesh(legGeo, legMat);
        legL.position.set(-0.14, 0.3, 0);
        legL.castShadow = true;
        group.add(legL);
        const legR = new THREE.Mesh(legGeo, legMat);
        legR.position.set(0.14, 0.3, 0);
        legR.castShadow = true;
        group.add(legR);

        // Name sprite
        const nameSprite = this._createNameSprite(name, isBot);
        nameSprite.position.y = 2.0;
        group.add(nameSprite);

        // Torch light (visible at night)
        const torchLight = new THREE.PointLight(0xffaa55, 0.8, 12);
        torchLight.position.set(0, 1.2, 0);
        group.add(torchLight);

        group.position.set(x, y, z);
        this.scene.add(group);

        this.players.set(id, {
            group,
            name,
            isBot,
            targetPos: new THREE.Vector3(x, y, z),
            targetYaw: 0,
            torchLight,
            armL,
            armR,
            legL,
            legR,
            walkPhase: 0,
        });

        this._updatePlayerList();
    }

    updatePlayer(id, x, y, z, yaw, pitch) {
        const p = this.players.get(id);
        if (!p) return;
        p.targetPos.set(x, y, z);
        p.targetYaw = yaw;
    }

    removePlayer(id) {
        const p = this.players.get(id);
        if (!p) return;
        this.scene.remove(p.group);
        // Dispose geometries
        p.group.traverse((child) => {
            if (child.geometry) child.geometry.dispose();
            if (child.material) {
                if (child.material.map) child.material.map.dispose();
                child.material.dispose();
            }
        });
        this.players.delete(id);
        this._updatePlayerList();
    }

    animate(deltaTime) {
        for (const [id, p] of this.players) {
            const prevPos = p.group.position.clone();
            p.group.position.lerp(p.targetPos, Math.min(1, 10 * deltaTime));
            p.group.rotation.y = p.targetYaw;

            // Walking animation: swing arms and legs
            const dx = p.group.position.x - prevPos.x;
            const dz = p.group.position.z - prevPos.z;
            const speed = Math.sqrt(dx * dx + dz * dz) / Math.max(deltaTime, 0.001);
            if (speed > 0.5) {
                p.walkPhase += deltaTime * 8;
                const swing = Math.sin(p.walkPhase) * 0.5;
                if (p.armL) p.armL.rotation.x = swing;
                if (p.armR) p.armR.rotation.x = -swing;
                if (p.legL) p.legL.rotation.x = -swing;
                if (p.legR) p.legR.rotation.x = swing;
            } else {
                // Smoothly return to rest
                if (p.armL) p.armL.rotation.x *= 0.85;
                if (p.armR) p.armR.rotation.x *= 0.85;
                if (p.legL) p.legL.rotation.x *= 0.85;
                if (p.legR) p.legR.rotation.x *= 0.85;
            }
        }
    }

    _hashId(id) {
        let hash = 0;
        for (let i = 0; i < id.length; i++) {
            hash = ((hash << 5) - hash) + id.charCodeAt(i);
            hash |= 0;
        }
        return Math.abs(hash);
    }

    _createNameSprite(name, isBot = false) {
        const canvas = document.createElement('canvas');
        canvas.width = 256;
        canvas.height = 64;
        const ctx = canvas.getContext('2d');
        ctx.font = 'bold 28px sans-serif';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';

        // Outline
        ctx.strokeStyle = 'black';
        ctx.lineWidth = 4;
        ctx.strokeText(name, 128, 32);

        // Fill: gold for bot, white for players
        ctx.fillStyle = isBot ? '#FFD700' : 'white';
        ctx.fillText(name, 128, 32);

        const texture = new THREE.CanvasTexture(canvas);
        texture.minFilter = THREE.LinearFilter;
        const spriteMat = new THREE.SpriteMaterial({ map: texture, transparent: true });
        const sprite = new THREE.Sprite(spriteMat);
        sprite.scale.set(2, 0.5, 1);
        return sprite;
    }

    _updatePlayerList() {
        const el = document.getElementById('player-list');
        if (!el) return;
        const entries = [];
        for (const [, p] of this.players) {
            const cls = p.isBot ? 'player-entry bot-entry' : 'player-entry';
            entries.push(`<div class="${cls}">${this._escapeHtml(p.name)}</div>`);
        }
        el.innerHTML = entries.join('');
    }

    _escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    }
}
