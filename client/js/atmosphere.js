import * as THREE from 'three';

function seededRandom(seed = 94721) {
    let value = seed >>> 0;
    return () => {
        value = (value * 1664525 + 1013904223) >>> 0;
        return value / 4294967296;
    };
}

function radialTexture() {
    const canvas = document.createElement('canvas');
    canvas.width = 64;
    canvas.height = 64;
    const context = canvas.getContext('2d');
    const gradient = context.createRadialGradient(32, 32, 0, 32, 32, 31);
    gradient.addColorStop(0, 'rgba(255,255,255,1)');
    gradient.addColorStop(0.18, 'rgba(180,238,255,.9)');
    gradient.addColorStop(0.48, 'rgba(100,180,255,.3)');
    gradient.addColorStop(1, 'rgba(0,0,0,0)');
    context.fillStyle = gradient;
    context.fillRect(0, 0, 64, 64);
    const texture = new THREE.CanvasTexture(canvas);
    texture.colorSpace = THREE.SRGBColorSpace;
    return texture;
}

function moonTexture() {
    const canvas = document.createElement('canvas');
    canvas.width = 512;
    canvas.height = 512;
    const context = canvas.getContext('2d');
    const body = context.createRadialGradient(210, 185, 20, 256, 256, 236);
    body.addColorStop(0, '#ffffff');
    body.addColorStop(0.42, '#d9edff');
    body.addColorStop(0.78, '#94b9e6');
    body.addColorStop(1, 'rgba(45,68,130,0)');
    context.fillStyle = body;
    context.beginPath();
    context.arc(256, 256, 236, 0, Math.PI * 2);
    context.fill();

    const craters = [
        [178, 172, 42, 0.12], [312, 151, 29, 0.1], [354, 278, 51, 0.13],
        [221, 326, 35, 0.11], [145, 278, 22, 0.1], [287, 365, 18, 0.09],
        [252, 222, 15, 0.08], [390, 202, 13, 0.08],
    ];
    for (const [x, y, radius, opacity] of craters) {
        const crater = context.createRadialGradient(x - radius * 0.25, y - radius * 0.25, 2, x, y, radius);
        crater.addColorStop(0, `rgba(255,255,255,${opacity * 0.55})`);
        crater.addColorStop(0.56, `rgba(67,83,142,${opacity})`);
        crater.addColorStop(1, 'rgba(70,95,160,0)');
        context.fillStyle = crater;
        context.beginPath();
        context.arc(x, y, radius, 0, Math.PI * 2);
        context.fill();
    }
    const texture = new THREE.CanvasTexture(canvas);
    texture.colorSpace = THREE.SRGBColorSpace;
    return texture;
}

function hazeTexture() {
    const canvas = document.createElement('canvas');
    canvas.width = 256;
    canvas.height = 96;
    const context = canvas.getContext('2d');
    const gradient = context.createRadialGradient(128, 55, 4, 128, 52, 122);
    gradient.addColorStop(0, 'rgba(214,225,255,.72)');
    gradient.addColorStop(0.38, 'rgba(126,150,229,.31)');
    gradient.addColorStop(1, 'rgba(30,38,90,0)');
    context.fillStyle = gradient;
    context.fillRect(0, 0, 256, 96);
    const texture = new THREE.CanvasTexture(canvas);
    texture.colorSpace = THREE.SRGBColorSpace;
    return texture;
}

/** Fantasy sky dome, star field and local drifting magic motes. */
export class ArcaneAtmosphere {
    constructor(scene, camera, renderer) {
        this.scene = scene;
        this.camera = camera;
        this.renderer = renderer;
        this.random = seededRandom();
        this.glowTexture = radialTexture();
        this.biome = -1;
        this.moteColorTarget = new THREE.Color(0xffcf72);
        this.hazeColorTarget = new THREE.Color(0x6d91ca);
        this.moonDirection = new THREE.Vector3();
        this.aurora = this._createAurora();
        this.stars = this._createStars();
        this.motes = this._createMotes();
        this.celestials = this._createCelestials();
        this.haze = this._createHaze();
        this.scene.add(this.aurora, this.stars, this.celestials, this.haze, this.motes);
    }

    setBiome(biome) {
        if (biome === this.biome) return;
        this.biome = biome;
        const colors = {
            0: 0xffcf72, // dawn plains
            1: 0x72ffd2, // ancient forest
            2: 0xc39aff, // whispering hills
            3: 0x75eaff, // crystal peaks
            4: 0xffa65c, // ember dunes
        };
        const hazeColors = {
            0: 0x7798bd,
            1: 0x397f73,
            2: 0x7663a5,
            3: 0x83bbd1,
            4: 0xb47a54,
        };
        this.moteColorTarget.setHex(colors[biome] || colors[0]);
        this.hazeColorTarget.setHex(hazeColors[biome] || hazeColors[0]);
    }

    _createAurora() {
        const material = new THREE.MeshBasicMaterial({
            color: 0xffffff,
            side: THREE.BackSide,
            transparent: true,
            opacity: 0,
            depthWrite: false,
            blending: THREE.AdditiveBlending,
            fog: false,
        });
        new THREE.TextureLoader().load('/assets/arcane-aurora-panorama.png', (texture) => {
            texture.colorSpace = THREE.SRGBColorSpace;
            texture.wrapS = THREE.RepeatWrapping;
            texture.repeat.x = 2;
            material.map = texture;
            material.needsUpdate = true;
        });
        const mesh = new THREE.Mesh(new THREE.SphereGeometry(270, 64, 32), material);
        mesh.rotation.set(0.18, 0, 0.03);
        mesh.renderOrder = -20;
        return mesh;
    }

    _createStars() {
        const positions = [];
        const colors = [];
        for (let i = 0; i < 1100; i++) {
            const theta = this.random() * Math.PI * 2;
            const phi = Math.acos(1 - this.random() * 1.7);
            const radius = 245 + this.random() * 8;
            positions.push(
                Math.sin(phi) * Math.cos(theta) * radius,
                Math.cos(phi) * radius,
                Math.sin(phi) * Math.sin(theta) * radius,
            );
            const violet = this.random() > 0.82;
            colors.push(violet ? 0.70 : 0.72, violet ? 0.55 : 0.86, 1);
        }
        const geometry = new THREE.BufferGeometry();
        geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
        geometry.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
        const material = new THREE.PointsMaterial({
            map: this.glowTexture, vertexColors: true, size: 1.15,
            transparent: true, opacity: 0, depthWrite: false,
            blending: THREE.AdditiveBlending, fog: false,
        });
        return new THREE.Points(geometry, material);
    }

    _createMotes() {
        const positions = [];
        const seeds = [];
        for (let i = 0; i < 90; i++) {
            positions.push(
                (this.random() - 0.5) * 54,
                this.random() * 18 - 4,
                (this.random() - 0.5) * 54,
            );
            seeds.push(this.random() * Math.PI * 2);
        }
        const geometry = new THREE.BufferGeometry();
        geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
        geometry.setAttribute('seed', new THREE.Float32BufferAttribute(seeds, 1));
        const material = new THREE.PointsMaterial({
            map: this.glowTexture, color: 0xffcf72, size: 0.42,
            transparent: true, opacity: 0.22, depthWrite: false,
            blending: THREE.AdditiveBlending,
        });
        return new THREE.Points(geometry, material);
    }

    _createCelestials() {
        const group = new THREE.Group();
        const glow = new THREE.Sprite(new THREE.SpriteMaterial({
            map: this.glowTexture,
            color: 0x7ab7ff,
            transparent: true,
            opacity: 0,
            depthWrite: false,
            blending: THREE.AdditiveBlending,
            fog: false,
        }));
        glow.scale.set(58, 58, 1);
        const moon = new THREE.Sprite(new THREE.SpriteMaterial({
            map: moonTexture(),
            color: 0xeaf5ff,
            transparent: true,
            opacity: 0,
            depthWrite: false,
            fog: false,
        }));
        moon.scale.set(25, 25, 1);
        moon.position.z = 0.2;
        group.add(glow, moon);
        group.userData.glow = glow;
        group.userData.moon = moon;
        group.renderOrder = -8;
        return group;
    }

    _createHaze() {
        const group = new THREE.Group();
        const texture = hazeTexture();
        for (let i = 0; i < 18; i++) {
            const sprite = new THREE.Sprite(new THREE.SpriteMaterial({
                map: texture,
                color: i % 3 === 0 ? 0x815fc4 : 0x6d91ca,
                transparent: true,
                opacity: 0,
                depthWrite: false,
                depthTest: false,
                blending: THREE.AdditiveBlending,
                fog: false,
            }));
            const angle = (i / 18) * Math.PI * 2;
            const radius = 92 + (i % 5) * 17;
            sprite.position.set(Math.cos(angle) * radius, -13 + (i % 4) * 4.5, Math.sin(angle) * radius);
            sprite.scale.set(66 + (i % 4) * 16, 19 + (i % 3) * 6, 1);
            group.add(sprite);
        }
        group.renderOrder = 2;
        return group;
    }

    update(dt, elapsed, nightFactor, worldTime = 0.5) {
        const night = THREE.MathUtils.smoothstep(nightFactor, 0.05, 1);
        this.aurora.position.copy(this.camera.position);
        this.stars.position.copy(this.camera.position);
        this.aurora.rotation.y += dt * 0.0035;
        this.stars.rotation.y -= dt * 0.0018;
        this.aurora.material.opacity = night * 0.34;
        this.stars.material.opacity = night * (0.62 + Math.sin(elapsed * 0.3) * 0.05);
        this.renderer.toneMappingExposure = 0.97 + night * 0.29;

        const moonAngle = (worldTime - 0.02) * Math.PI * 2;
        const moonDirection = this.moonDirection.set(
            Math.cos(moonAngle) * 0.64,
            0.54 + Math.cos(worldTime * Math.PI * 2) * 0.16,
            -0.66,
        ).normalize();
        this.celestials.position.copy(this.camera.position).addScaledVector(moonDirection, 205);
        this.celestials.userData.moon.material.opacity = night * 0.95;
        this.celestials.userData.glow.material.opacity = night * (0.34 + Math.sin(elapsed * 0.22) * 0.025);
        this.celestials.rotation.z = Math.sin(elapsed * 0.03) * 0.025;

        this.haze.position.set(this.camera.position.x, this.camera.position.y - 2, this.camera.position.z);
        this.haze.rotation.y += dt * 0.003;
        this.haze.children.forEach((sprite, index) => {
            sprite.material.color.lerp(this.hazeColorTarget, Math.min(1, dt * 0.28));
            sprite.material.opacity = (0.018 + night * 0.075) * (0.78 + Math.sin(elapsed * 0.08 + index) * 0.18);
        });

        this.motes.position.set(this.camera.position.x, this.camera.position.y - 2, this.camera.position.z);
        this.motes.material.color.lerp(this.moteColorTarget, Math.min(1, dt * 0.9));
        this.motes.material.opacity = 0.14 + night * 0.24;
        const positions = this.motes.geometry.attributes.position.array;
        const seeds = this.motes.geometry.attributes.seed.array;
        for (let i = 0; i < seeds.length; i++) {
            const offset = i * 3;
            positions[offset] += Math.sin(elapsed * 0.42 + seeds[i]) * dt * 0.12;
            positions[offset + 1] += dt * (0.08 + (i % 7) * 0.007);
            positions[offset + 2] += Math.cos(elapsed * 0.36 + seeds[i]) * dt * 0.1;
            if (positions[offset + 1] > 15) positions[offset + 1] = -4;
        }
        this.motes.geometry.attributes.position.needsUpdate = true;
    }
}
