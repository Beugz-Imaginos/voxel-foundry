/**
 * Portal system — client-side rendering, placement preview, and state management.
 * Renders animated 2x3 portal rectangles attached to surfaces with swirl shader.
 */

import * as THREE from 'three';

const PORTAL_WIDTH = 3;
const PORTAL_HEIGHT = 3;

// ---- Portal Shader (animated swirl / noise) ----

const portalVertexShader = `
varying vec2 vUv;
void main() {
    vUv = uv;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}
`;

const portalFragmentShader = `
uniform float uTime;
uniform vec3 uColor;
uniform float uOpacity;
varying vec2 vUv;

// Simple noise function
float hash(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453123);
}

float noise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    float a = hash(i);
    float b = hash(i + vec2(1.0, 0.0));
    float c = hash(i + vec2(0.0, 1.0));
    float d = hash(i + vec2(1.0, 1.0));
    return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
}

float fbm(vec2 p) {
    float v = 0.0;
    float a = 0.5;
    for (int i = 0; i < 4; i++) {
        v += a * noise(p);
        p *= 2.0;
        a *= 0.5;
    }
    return v;
}

void main() {
    vec2 uv = vUv - 0.5;
    float dist = length(uv);
    
    // Swirl distortion
    float angle = atan(uv.y, uv.x);
    float swirl = angle + uTime * 2.0 + dist * 6.0;
    vec2 swirlUv = vec2(cos(swirl), sin(swirl)) * dist + 0.5;
    
    // Noise layers
    float n1 = fbm(swirlUv * 3.0 + uTime * 0.5);
    float n2 = fbm(vUv * 5.0 - uTime * 0.3);
    float n = mix(n1, n2, 0.5);
    
    // Edge glow
    vec2 edgeDist = abs(vUv - 0.5) * 2.0;
    float edge = max(edgeDist.x, edgeDist.y);
    float edgeGlow = smoothstep(0.7, 1.0, edge) * 1.5;
    
    // Portal center vortex
    float vortex = smoothstep(0.5, 0.0, dist) * 0.6;
    
    // Combine
    vec3 col = uColor * (0.4 + n * 0.6 + vortex);
    col += uColor * edgeGlow * 0.8;
    
    // Pulsing
    float pulse = 0.9 + 0.1 * sin(uTime * 3.0);
    col *= pulse;
    
    // Alpha: solid center, softer edges
    float alpha = uOpacity * (0.6 + n * 0.3) * smoothstep(1.05, 0.85, edge);
    alpha = max(alpha, edgeGlow * 0.5 * uOpacity);
    
    gl_FragColor = vec4(col, alpha);
}
`;

// ---- Portal Edge Particles ----

class PortalParticles {
    constructor(scene, color) {
        this.scene = scene;
        this.particles = [];
        this.color = color;

        // Small glowing dots around portal edges
        const geo = new THREE.SphereGeometry(0.04, 4, 4);
        this.material = new THREE.MeshBasicMaterial({
            color: color,
            transparent: true,
            opacity: 0.8,
        });
        this.geometry = geo;
        this.group = new THREE.Group();
        scene.add(this.group);

        // Create particle pool
        for (let i = 0; i < 24; i++) {
            const mesh = new THREE.Mesh(geo, this.material.clone());
            mesh.visible = false;
            this.group.add(mesh);
            this.particles.push({
                mesh,
                life: 0,
                maxLife: 0,
                vel: new THREE.Vector3(),
                active: false,
            });
        }
    }

    emit(center, normal, right, up, width, height) {
        const p = this.particles.find(p => !p.active);
        if (!p) return;

        // Random position along portal edge
        const side = Math.random();
        let lr, lu;
        if (side < 0.25) {
            lr = -width / 2;
            lu = (Math.random() - 0.5) * height;
        } else if (side < 0.5) {
            lr = width / 2;
            lu = (Math.random() - 0.5) * height;
        } else if (side < 0.75) {
            lr = (Math.random() - 0.5) * width;
            lu = -height / 2;
        } else {
            lr = (Math.random() - 0.5) * width;
            lu = height / 2;
        }

        const px = center.x + right.x * lr + up.x * lu + normal.x * 0.05;
        const py = center.y + right.y * lr + up.y * lu + normal.y * 0.05;
        const pz = center.z + right.z * lr + up.z * lu + normal.z * 0.05;

        p.mesh.position.set(px, py, pz);
        p.mesh.visible = true;
        p.active = true;
        p.life = 0.5 + Math.random() * 0.5;
        p.maxLife = p.life;

        // Drift outward + along edge
        const spread = 0.5;
        p.vel.set(
            normal.x * spread + (Math.random() - 0.5) * 0.3,
            normal.y * spread + (Math.random() - 0.5) * 0.3 + 0.2,
            normal.z * spread + (Math.random() - 0.5) * 0.3,
        );
    }

    update(dt) {
        for (const p of this.particles) {
            if (!p.active) continue;
            p.life -= dt;
            if (p.life <= 0) {
                p.active = false;
                p.mesh.visible = false;
                continue;
            }
            p.mesh.position.x += p.vel.x * dt;
            p.mesh.position.y += p.vel.y * dt;
            p.mesh.position.z += p.vel.z * dt;
            const t = p.life / p.maxLife;
            p.mesh.material.opacity = t * 0.8;
            p.mesh.scale.setScalar(t * 0.8 + 0.2);
        }
    }

    dispose() {
        this.scene.remove(this.group);
        for (const p of this.particles) {
            p.mesh.geometry?.dispose();
            p.mesh.material?.dispose();
        }
    }
}


// ---- Portal Visual ----

class PortalVisual {
    constructor(scene, portalData) {
        this.scene = scene;
        this.data = portalData;
        this.id = portalData.id;
        this.color = portalData.color;

        const isBlue = this.color === 'blue';
        const baseColor = isBlue ? new THREE.Color(0.1, 0.4, 1.0) : new THREE.Color(1.0, 0.5, 0.05);
        const hexColor = isBlue ? 0x3388ff : 0xff8822;
        const darkHex = isBlue ? 0x0a1a3a : 0x3a1a05;

        const normal = new THREE.Vector3(...portalData.normal);
        const right = new THREE.Vector3(...portalData.right_axis);
        const up = new THREE.Vector3(...portalData.up_axis);

        this.normal = normal;
        this.right = right;
        this.up = up;
        this.center = new THREE.Vector3(portalData.x, portalData.y, portalData.z);

        // ---- Group: everything is in local space ----
        this.group = new THREE.Group();
        this.group.position.copy(this.center);

        // Orient group so local X=right, Y=up, Z=normal
        const rotMat = new THREE.Matrix4();
        rotMat.makeBasis(right, up, normal);
        this.group.quaternion.setFromRotationMatrix(rotMat);

        // ---- 3D Portal box (like blocks with depth) ----
        const DEPTH = 0.25;

        // Shader material for the front face (+Z)
        this.shaderMat = new THREE.ShaderMaterial({
            uniforms: {
                uTime: { value: 0 },
                uColor: { value: baseColor },
                uOpacity: { value: 0.9 },
            },
            vertexShader: portalVertexShader,
            fragmentShader: portalFragmentShader,
            transparent: true,
            depthWrite: false,
        });

        // Side material (translucent colored)
        const sideMat = new THREE.MeshBasicMaterial({
            color: hexColor,
            transparent: true,
            opacity: 0.35,
            side: THREE.FrontSide,
        });

        // Back material (dark)
        const backMat = new THREE.MeshBasicMaterial({
            color: darkHex,
            transparent: true,
            opacity: 0.6,
        });

        // BoxGeometry with 6 material groups: [+X, -X, +Y, -Y, +Z, -Z]
        const boxGeo = new THREE.BoxGeometry(PORTAL_WIDTH, PORTAL_HEIGHT, DEPTH);

        const materials = [
            sideMat.clone(),   // +X (right side)
            sideMat.clone(),   // -X (left side)
            sideMat.clone(),   // +Y (top side)
            sideMat.clone(),   // -Y (bottom side)
            this.shaderMat,    // +Z (FRONT — the animated portal surface)
            backMat,           // -Z (back — against the wall)
        ];

        this.boxMesh = new THREE.Mesh(boxGeo, materials);
        // Position so the back face sits flush with the block surface (z=0 is the surface)
        this.boxMesh.position.z = DEPTH / 2 + 0.005;
        this.group.add(this.boxMesh);

        // ---- Block grid lines on the front face ----
        const gridPoints = [];
        const gz = DEPTH + 0.01; // slightly in front of the box

        // Vertical dividers (between columns)
        for (let r = 1; r < PORTAL_WIDTH; r++) {
            const x = r - PORTAL_WIDTH / 2;
            gridPoints.push(x, -PORTAL_HEIGHT / 2, gz, x, PORTAL_HEIGHT / 2, gz);
        }
        // Horizontal dividers (between rows)
        for (let u = 1; u < PORTAL_HEIGHT; u++) {
            const y = u - PORTAL_HEIGHT / 2;
            gridPoints.push(-PORTAL_WIDTH / 2, y, gz, PORTAL_WIDTH / 2, y, gz);
        }

        if (gridPoints.length > 0) {
            const gridGeo = new THREE.BufferGeometry();
            gridGeo.setAttribute('position', new THREE.Float32BufferAttribute(gridPoints, 3));
            this.gridMesh = new THREE.LineSegments(gridGeo, new THREE.LineBasicMaterial({
                color: hexColor,
                transparent: true,
                opacity: 0.45,
            }));
            this.group.add(this.gridMesh);
        }

        // ---- Outer border (edges of the box) ----
        const edgesGeo = new THREE.EdgesGeometry(boxGeo);
        this.borderMesh = new THREE.LineSegments(edgesGeo, new THREE.LineBasicMaterial({
            color: hexColor,
            transparent: true,
            opacity: 0.8,
            linewidth: 2,
        }));
        this.borderMesh.position.copy(this.boxMesh.position);
        this.group.add(this.borderMesh);

        // ---- Point light for ambient glow ----
        this.light = new THREE.PointLight(hexColor, 1.5, 10);
        this.light.position.set(0, 0, 0.6);
        this.group.add(this.light);

        scene.add(this.group);

        // ---- Edge particles ----
        this.particles = new PortalParticles(scene, hexColor);
        this._particleTimer = 0;

        // ---- Opening animation ----
        this._openTime = 0;
        this.group.scale.set(0.01, 0.01, 0.01);
    }

    update(dt) {
        // Opening animation (scale in)
        if (this._openTime < 0.4) {
            this._openTime += dt;
            const t = Math.min(this._openTime / 0.4, 1);
            const ease = 1 - Math.pow(1 - t, 3); // ease-out cubic
            this.group.scale.set(ease, ease, ease);
        }

        // Shader time
        this.shaderMat.uniforms.uTime.value += dt;

        // Pulsing light
        const time = this.shaderMat.uniforms.uTime.value;
        const pulse = 1.0 + 0.3 * Math.sin(time * 2.5);
        this.light.intensity = pulse * 1.5;

        // Pulsing border
        this.borderMesh.material.opacity = 0.5 + 0.3 * Math.sin(time * 3);

        // Pulsing side opacity
        const sidePulse = 0.25 + 0.15 * Math.sin(time * 2);
        // Materials [0..3] are side materials
        const mats = this.boxMesh.material;
        for (let i = 0; i < 4; i++) {
            if (mats[i] && mats[i] !== this.shaderMat) {
                mats[i].opacity = sidePulse;
            }
        }

        // Spawn edge particles periodically
        this._particleTimer += dt;
        if (this._particleTimer > 0.08) {
            this._particleTimer = 0;
            this.particles.emit(
                this.center, this.normal, this.right, this.up,
                PORTAL_WIDTH, PORTAL_HEIGHT
            );
        }
        this.particles.update(dt);
    }

    dispose() {
        this.scene.remove(this.group);
        // Dispose box materials
        const mats = this.boxMesh.material;
        for (const m of mats) {
            if (m) m.dispose();
        }
        this.boxMesh.geometry.dispose();
        if (this.gridMesh) {
            this.gridMesh.geometry.dispose();
            this.gridMesh.material.dispose();
        }
        this.borderMesh.geometry.dispose();
        this.borderMesh.material.dispose();
        this.light.dispose();
        this.particles.dispose();
    }
}


// ---- Portal Manager (client side) ----

export class PortalSystem {
    constructor(scene) {
        this.scene = scene;
        this.portals = new Map(); // portal_id -> PortalVisual
    }

    addPortal(data) {
        // Remove existing portal with same id
        this.removePortal(data.id);

        // Also remove previous portal of same color+owner
        for (const [id, vis] of this.portals) {
            if (vis.data.owner_id === data.owner_id && vis.color === data.color) {
                vis.dispose();
                this.portals.delete(id);
                break;
            }
        }

        const visual = new PortalVisual(this.scene, data);
        this.portals.set(data.id, visual);
    }

    removePortal(portalId) {
        const vis = this.portals.get(portalId);
        if (vis) {
            vis.dispose();
            this.portals.delete(portalId);
        }
    }

    removePlayerPortals(ownerId) {
        for (const [id, vis] of this.portals) {
            if (vis.data.owner_id === ownerId) {
                vis.dispose();
                this.portals.delete(id);
            }
        }
    }

    update(dt) {
        for (const [, vis] of this.portals) {
            vis.update(dt);
        }
    }

    dispose() {
        for (const [, vis] of this.portals) {
            vis.dispose();
        }
        this.portals.clear();
    }
}
