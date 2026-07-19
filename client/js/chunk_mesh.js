/**
 * Converts chunk block data into a Three.js mesh with face culling.
 * Includes basic ambient occlusion for more depth.
 * Supports optional texture atlas (procedurally generated).
 */

import * as THREE from 'three';
import {
    CHUNK_WIDTH, CHUNK_DEPTH, CHUNK_HEIGHT,
    BLOCK_AIR, BLOCK_WATER, BLOCK_GRASS, BLOCK_SAND, BLOCK_LEAVES, BLOCK_DIAMOND, BLOCK_COLORS,
    BLOCK_RUNE_STONE, BLOCK_ARCANE_CRYSTAL, BLOCK_LUMINOUS_BRICK,
    BIOME_PLAINS, BIOME_FOREST, BIOME_HILLS, BIOME_MOUNTAINS, BIOME_DESERT,
} from './constants.js';
import { clientWorld } from './world.js';
import { chunkKey, blockIndex } from './utils.js';
import {
    createTextureAtlas, createVegetationAtlas, getUVForFace, getVegetationUV,
    UV_TILE_W, UV_TILE_H,
} from './texture_atlas.js';

// 6 faces with correct winding order (CCW when viewed from outside)
const FACES = [
    { dir: [0, 1, 0], name: 'top', corners: [
        [0, 1, 1], [1, 1, 1], [1, 1, 0], [0, 1, 0]
    ]},
    { dir: [0, -1, 0], name: 'bottom', corners: [
        [0, 0, 0], [1, 0, 0], [1, 0, 1], [0, 0, 1]
    ]},
    { dir: [1, 0, 0], name: 'side', corners: [
        [1, 0, 0], [1, 1, 0], [1, 1, 1], [1, 0, 1]
    ]},
    { dir: [-1, 0, 0], name: 'side', corners: [
        [0, 0, 1], [0, 1, 1], [0, 1, 0], [0, 0, 0]
    ]},
    { dir: [0, 0, 1], name: 'side', corners: [
        [1, 0, 1], [1, 1, 1], [0, 1, 1], [0, 0, 1]
    ]},
    { dir: [0, 0, -1], name: 'side', corners: [
        [0, 0, 0], [0, 1, 0], [1, 1, 0], [1, 0, 0]
    ]},
];

// ---- Materials ----

// Flat-color materials (default)
const flatMaterial = new THREE.MeshLambertMaterial({ vertexColors: true });
const biomePropMaterial = new THREE.MeshStandardMaterial({
    vertexColors: true,
    roughness: 0.76,
    metalness: 0.06,
});
const biomeGlowPropMaterial = new THREE.MeshBasicMaterial({
    vertexColors: true,
    transparent: true,
    opacity: 0.88,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
});

// Shared time uniform for water animation
const waterTime = { value: 0.0 };
const vegetationDynamics = {
    playerPosition: { value: new THREE.Vector3() },
    playerSpeed: { value: 0 },
    weatherWind: { value: 0.34 },
    pulseOrigin: { value: new THREE.Vector3(0, -1000, 0) },
    pulseRadius: { value: 0 },
    pulseStrength: { value: 0 },
};
let vegetationPulse = null;

function addWaterWaves(material) {
    material.onBeforeCompile = (shader) => {
        shader.uniforms.uTime = waterTime;
        shader.vertexShader = shader.vertexShader.replace(
            'void main() {',
            `uniform float uTime;
             varying float vIsSource;
             void main() {`
        );
        // Use vertex color red channel to detect source blocks (0.5 = source, 1.0 = flowing)
        // Source blocks get amplified, faster waves (geyser/bubble effect)
        shader.vertexShader = shader.vertexShader.replace(
            '#include <begin_vertex>',
            `#include <begin_vertex>
             float isSource = step(0.6, 1.0 - color.r); // color.r=0.5 -> source, 1.0 -> flowing
             vIsSource = isSource;
             float waveAmp = mix(0.04, 0.09, isSource);
             float waveSpeed = mix(1.8, 4.0, isSource);
             float waveSpeed2 = mix(1.3, 3.5, isSource);
             transformed.y += sin(position.x * 2.5 + uTime * waveSpeed) * waveAmp
                            + sin(position.z * 3.0 + uTime * waveSpeed2) * waveAmp;
             // Source: extra bubble ripple
             if (isSource > 0.5) {
                 transformed.y += sin(position.x * 8.0 + uTime * 6.0) * 0.02
                                + cos(position.z * 7.0 + uTime * 5.0) * 0.02;
             }`
        );
        // Slightly brighter tint for source blocks in fragment shader
        shader.fragmentShader = shader.fragmentShader.replace(
            'void main() {',
            `uniform float uTime;
             varying float vIsSource;
             void main() {`
        );
        shader.fragmentShader = shader.fragmentShader.replace(
            '#include <dithering_fragment>',
            `#include <dithering_fragment>
             if (vIsSource > 0.5) {
                 gl_FragColor.rgb += vec3(0.05, 0.08, 0.12);
             }
             float glint = pow(max(0.0, sin(gl_FragCoord.x * 0.11 + gl_FragCoord.y * 0.07 + uTime * 2.1)), 28.0);
             gl_FragColor.rgb += vec3(0.16, 0.28, 0.36) * glint * 0.32;`
        );
    };
}

function addGrassWind(material) {
    material.onBeforeCompile = (shader) => {
        shader.uniforms.uTime = waterTime; // reuse same time uniform
        shader.uniforms.uPlayerPosition = vegetationDynamics.playerPosition;
        shader.uniforms.uPlayerSpeed = vegetationDynamics.playerSpeed;
        shader.uniforms.uWeatherWind = vegetationDynamics.weatherWind;
        shader.uniforms.uPulseOrigin = vegetationDynamics.pulseOrigin;
        shader.uniforms.uPulseRadius = vegetationDynamics.pulseRadius;
        shader.uniforms.uPulseStrength = vegetationDynamics.pulseStrength;
        shader.vertexShader = shader.vertexShader.replace(
            'void main() {',
            `uniform float uTime;
             uniform vec3 uPlayerPosition;
             uniform float uPlayerSpeed;
             uniform float uWeatherWind;
             uniform vec3 uPulseOrigin;
             uniform float uPulseRadius;
             uniform float uPulseStrength;
             void main() {`
        );
        // Sway only tip vertices (fract(y) > 0 means non-integer = tip)
        shader.vertexShader = shader.vertexShader.replace(
            '#include <begin_vertex>',
            `#include <begin_vertex>
             float sway = step(0.01, fract(position.y));
             if (sway > 0.01) {
                 vec3 worldStem = (modelMatrix * vec4(position, 1.0)).xyz;
                 float phase = position.x * 1.3 + position.z * 0.9;
                 float windForce = 0.045 + uWeatherWind * 0.065;
                 transformed.x += sin(uTime * (1.25 + uWeatherWind * 0.55) + phase) * windForce * sway;
                 transformed.z += cos(uTime * 1.1 + phase * 0.7) * windForce * 0.72 * sway;

                 vec2 playerDelta = worldStem.xz - uPlayerPosition.xz;
                 float playerDistance = length(playerDelta);
                 float wake = (1.0 - smoothstep(0.45, 3.4, playerDistance))
                    * clamp(uPlayerSpeed / 6.0, 0.0, 1.0);
                 vec2 wakeDirection = playerDelta / max(playerDistance, 0.001);
                 transformed.xz += wakeDirection * wake * 0.30 * sway;
                 transformed.y -= wake * 0.055 * sway;

                 vec2 pulseDelta = worldStem.xz - uPulseOrigin.xz;
                 float pulseDistance = length(pulseDelta);
                 float pulseBand = exp(-pow((pulseDistance - uPulseRadius) / 1.55, 2.0)) * uPulseStrength;
                 vec2 pulseDirection = pulseDelta / max(pulseDistance, 0.001);
                 transformed.xz += pulseDirection * pulseBand * 0.46 * sway;
                 transformed.y += pulseBand * 0.13 * sway;
             }`
        );
    };
}

export function triggerVegetationPulse(origin, radius = 28, startedAt = waterTime.value) {
    vegetationPulse = {
        origin: new THREE.Vector3(origin.x, origin.y || 0, origin.z),
        radius: Math.max(4, Number(radius) || 28),
        startedAt,
        duration: 2.35,
    };
    vegetationDynamics.pulseOrigin.value.copy(vegetationPulse.origin);
}

export function updateVegetationDynamics(time, playerPosition, playerVelocity, weatherWind = 0.34, reducedMotion = false) {
    vegetationDynamics.playerPosition.value.copy(playerPosition);
    const horizontalSpeed = Math.hypot(playerVelocity?.x || 0, playerVelocity?.z || 0);
    vegetationDynamics.playerSpeed.value = reducedMotion ? horizontalSpeed * 0.28 : horizontalSpeed;
    vegetationDynamics.weatherWind.value = reducedMotion ? weatherWind * 0.25 : weatherWind;
    if (!vegetationPulse) {
        vegetationDynamics.pulseStrength.value = 0;
        return;
    }
    const age = Math.max(0, time - vegetationPulse.startedAt);
    const progress = Math.min(1, age / vegetationPulse.duration);
    vegetationDynamics.pulseRadius.value = progress * vegetationPulse.radius;
    vegetationDynamics.pulseStrength.value = reducedMotion ? 0 : Math.sin(progress * Math.PI);
    if (progress >= 1) {
        vegetationPulse = null;
        vegetationDynamics.pulseStrength.value = 0;
    }
}

const flatWaterMaterial = new THREE.MeshPhongMaterial({
    vertexColors: true,
    transparent: true,
    opacity: 0.64,
    shininess: 95,
    specular: 0x91ddff,
    depthWrite: false,
    side: THREE.DoubleSide,
});
addWaterWaves(flatWaterMaterial);

// Texture state
let texturesEnabled = false;
let texturedMaterial = null;
let texturedWaterMaterial = null;
let texturedVegetationMaterial = null;

function createGlowTexture() {
    const canvas = document.createElement('canvas');
    canvas.width = 64;
    canvas.height = 64;
    const context = canvas.getContext('2d');
    const gradient = context.createRadialGradient(32, 32, 0, 32, 32, 32);
    gradient.addColorStop(0, 'rgba(255,255,255,1)');
    gradient.addColorStop(0.16, 'rgba(255,255,255,.8)');
    gradient.addColorStop(0.5, 'rgba(110,210,255,.22)');
    gradient.addColorStop(1, 'rgba(0,0,0,0)');
    context.fillStyle = gradient;
    context.fillRect(0, 0, 64, 64);
    return new THREE.CanvasTexture(canvas);
}

const magicGlowMaterial = new THREE.PointsMaterial({
    map: createGlowTexture(), vertexColors: true, size: 2.35,
    transparent: true, opacity: 0.48, depthWrite: false,
    blending: THREE.AdditiveBlending, fog: true,
});

const magicHaloMaterial = new THREE.PointsMaterial({
    map: magicGlowMaterial.map,
    vertexColors: true,
    size: 5.7,
    transparent: true,
    opacity: 0.12,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    fog: true,
});

export function updateMagicGlow(time, nightFactor = 0) {
    magicGlowMaterial.opacity = 0.38 + nightFactor * 0.34 + Math.sin(time * 1.7) * 0.055;
    magicGlowMaterial.size = 2.25 + Math.sin(time * 1.35) * 0.18;
    magicHaloMaterial.opacity = 0.08 + nightFactor * 0.16 + Math.sin(time * 1.15 + 0.7) * 0.018;
    magicHaloMaterial.size = 5.5 + Math.sin(time * 0.82) * 0.42;
    biomeGlowPropMaterial.opacity = 0.72 + nightFactor * 0.20 + Math.sin(time * 1.9) * 0.055;
}

/**
 * Enable textured rendering. Creates the atlas and materials.
 * Called once from main.js when the server reports textures are on.
 */
export function enableTextures() {
    texturesEnabled = true;
    const atlas = createTextureAtlas();

    texturedMaterial = new THREE.MeshLambertMaterial({
        map: atlas,
        vertexColors: true,
    });
    // Blood stain tinting for textured solid blocks
    texturedMaterial.onBeforeCompile = (shader) => {
        shader.vertexShader = shader.vertexShader.replace(
            'void main() {',
            `varying float vBlood;
             void main() {`
        );
        // Use green channel < 0.5 as blood indicator
        shader.vertexShader = shader.vertexShader.replace(
            '#include <color_vertex>',
            `#include <color_vertex>
             vBlood = step(0.5, 1.0 - color.g);`
        );
        shader.fragmentShader = shader.fragmentShader.replace(
            'void main() {',
            `varying float vBlood;
             void main() {`
        );
        shader.fragmentShader = shader.fragmentShader.replace(
            '#include <dithering_fragment>',
            `#include <dithering_fragment>
             if (vBlood > 0.5) {
                 vec3 bloodTint = vec3(0.28, 0.06, 0.04);
                 gl_FragColor.rgb = mix(gl_FragColor.rgb, bloodTint, 0.35);
             }`
        );
    };
    texturedWaterMaterial = new THREE.MeshPhongMaterial({
        map: atlas,
        vertexColors: true,
        transparent: true,
        opacity: 0.64,
        shininess: 95,
        specular: 0x91ddff,
        depthWrite: false,
        side: THREE.DoubleSide,
    });
    addWaterWaves(texturedWaterMaterial);
    texturedVegetationMaterial = new THREE.MeshLambertMaterial({
        map: createVegetationAtlas(),
        vertexColors: true,
        color: 0xffffff,
        alphaTest: 0.35,
        side: THREE.DoubleSide,
        depthWrite: true,
    });
    addGrassWind(texturedVegetationMaterial);
}

/**
 * Update water animation time. Call each frame with elapsed seconds.
 */
export function updateWaterTime(t) {
    waterTime.value = t;
}

// ---- UV corners for each face (maps face.corners order to UV quad) ----
// Corners order: 0=BL, 1=BR, 2=TR, 3=TL of the UV tile
const UV_OFFSETS = [
    [0, 0],
    [UV_TILE_W, 0],
    [UV_TILE_W, UV_TILE_H],
    [0, UV_TILE_H],
];

// ---- Main mesh builder ----

export function buildChunkMesh(cx, cz) {
    const key = chunkKey(cx, cz);
    const chunk = clientWorld.chunks.get(key);
    if (!chunk) return null;

    const solid = { positions: [], normals: [], colors: [], uvs: [], indices: [], vertexCount: 0 };
    const water = { positions: [], normals: [], colors: [], uvs: [], indices: [], vertexCount: 0 };
    const vegetation = { positions: [], normals: [], colors: [], uvs: [], indices: [], vertexCount: 0 };
    const props = { positions: [], normals: [], colors: [], uvs: [], indices: [], vertexCount: 0 };
    const glowProps = { positions: [], normals: [], colors: [], uvs: [], indices: [], vertexCount: 0 };
    const magicGlowPositions = [];
    const magicGlowColors = [];

    for (let y = 0; y < CHUNK_HEIGHT; y++) {
        for (let z = 0; z < CHUNK_DEPTH; z++) {
            for (let x = 0; x < CHUNK_WIDTH; x++) {
                const blockType = chunk.blocks[blockIndex(x, y, z)];
                if (blockType === BLOCK_AIR) continue;

                const wx = cx * CHUNK_WIDTH + x;
                const wz = cz * CHUNK_DEPTH + z;
                const isWater = blockType === BLOCK_WATER;
                const target = isWater ? water : solid;

                if (blockType === BLOCK_RUNE_STONE || blockType === BLOCK_ARCANE_CRYSTAL || blockType === BLOCK_LUMINOUS_BRICK) {
                    const exposed = (
                        clientWorld.getBlock(wx + 1, y, wz) === BLOCK_AIR
                        || clientWorld.getBlock(wx - 1, y, wz) === BLOCK_AIR
                        || clientWorld.getBlock(wx, y + 1, wz) === BLOCK_AIR
                        || clientWorld.getBlock(wx, y, wz + 1) === BLOCK_AIR
                        || clientWorld.getBlock(wx, y, wz - 1) === BLOCK_AIR
                    );
                    const runeGlowSample = blockType !== BLOCK_RUNE_STONE
                        || (((wx * 73856093) ^ (y * 19349663) ^ (wz * 83492791)) & 0x3) === 0;
                    if (exposed && runeGlowSample) {
                        magicGlowPositions.push(x + 0.5, y + 0.55, z + 0.5);
                        if (blockType === BLOCK_ARCANE_CRYSTAL) magicGlowColors.push(0.38, 0.78, 1.0);
                        else if (blockType === BLOCK_LUMINOUS_BRICK) magicGlowColors.push(1.0, 0.66, 0.24);
                        else magicGlowColors.push(0.16, 0.76, 1.0);
                    }
                }

                // Water level for variable height rendering
                let waterHeight = 0.875;
                let waterLevel = 7;
                let waterIsSource = false;
                if (isWater) {
                    waterLevel = clientWorld.getWaterLevel(wx, y, wz);
                    if (waterLevel <= 0) waterLevel = 7; // fallback for legacy data
                    waterHeight = waterLevel / 8;
                    waterIsSource = clientWorld.isWaterSource(wx, y, wz);
                }

                for (const face of FACES) {
                    const nx = wx + face.dir[0];
                    const ny = y + face.dir[1];
                    const nz = wz + face.dir[2];

                    const neighbor = clientWorld.getBlock(nx, ny, nz);

                    // Face culling
                    if (isWater) {
                        if (face.name === 'top') {
                            // Show top if above is air, or water with strictly lower level
                            if (neighbor === BLOCK_WATER) {
                                const nLevel = clientWorld.getWaterLevel(nx, ny, nz);
                                if (nLevel >= waterLevel) continue;
                            } else if (neighbor !== BLOCK_AIR) {
                                continue;
                            }
                        } else if (face.name === 'bottom') {
                            if (neighbor !== BLOCK_AIR) continue;
                        } else {
                            // Side faces
                            if (neighbor === BLOCK_WATER) {
                                const nLevel = clientWorld.getWaterLevel(nx, ny, nz);
                                if (nLevel >= waterLevel) continue;
                            } else if (neighbor !== BLOCK_AIR) {
                                continue;
                            }
                        }
                    } else {
                        if (neighbor !== BLOCK_AIR && neighbor !== BLOCK_WATER) continue;
                    }

                    const colorSet = BLOCK_COLORS[blockType];
                    if (!colorSet) continue;

                    let hexColor;
                    if (face.name === 'top') hexColor = colorSet.top;
                    else if (face.name === 'bottom') hexColor = colorSet.bottom;
                    else hexColor = colorSet.side;

                    let r = ((hexColor >> 16) & 0xFF) / 255;
                    let g = ((hexColor >> 8) & 0xFF) / 255;
                    let b = (hexColor & 0xFF) / 255;
                    const biome = clientWorld.getBiome(wx, wz);
                    const biomeTint = getBiomeTint(blockType, biome);
                    r *= biomeTint[0];
                    g *= biomeTint[1];
                    b *= biomeTint[2];

                    // Blood stain: tint block surface dark red
                    const isBloody = clientWorld.hasBloodStain(wx, y, wz);

                    // Diamond crack level: 0 = pristine, 1-5 = progressive damage
                    let diamondCrack = 0;
                    if (blockType === BLOCK_DIAMOND) {
                        diamondCrack = clientWorld.getDiamondDamage(wx, y, wz);
                    }

                    // UV origin for this block face (only computed if textures on)
                    // Use position hash to select texture variant (0 or 1)
                    let uvBase;
                    if (texturesEnabled) {
                        const posHash = ((wx * 73856093) ^ ((y * 19349663) | 0) ^ (wz * 83492791)) & 0x7FFFFFFF;
                        const variant = (posHash % 3 === 0) ? 1 : 0;  // ~33% get variant
                        uvBase = getUVForFace(blockType, face.name, variant);
                    }

                    // Emit 4 corner vertices
                    for (let ci = 0; ci < 4; ci++) {
                        const corner = face.corners[ci];

                        // For water: adjust Y of top corners to waterHeight
                        let cornerY = y + corner[1];
                        if (isWater && corner[1] === 1) {
                            cornerY = y + waterHeight;
                        }

                        const ao = isWater ? 0 : computeAO(wx, y, wz, corner, face.dir);
                        const aoFactor = 1.0 - ao * 0.12;

                        target.positions.push(x + corner[0], cornerY, z + corner[2]);
                        target.normals.push(face.dir[0], face.dir[1], face.dir[2]);

                        if (texturesEnabled) {
                            // For water: encode source flag in red channel (0.5=source, 1.0=flowing)
                            let cr = isWater ? (waterIsSource ? 0.5 : 1.0) : aoFactor * biomeTint[0];
                            // Green channel: 0.1 = blood stain, aoFactor = normal
                            let cg = (!isWater && isBloody) ? 0.1 : Math.max(0.55, aoFactor * biomeTint[1]);
                            let cb = aoFactor * biomeTint[2];
                            // Diamond crack: darken progressively
                            if (diamondCrack > 0) {
                                const crackDarken = 1.0 - diamondCrack * 0.15;
                                cr *= crackDarken;
                                cg *= crackDarken;
                                cb *= crackDarken;
                            }
                            target.colors.push(cr, cg, cb);
                            target.uvs.push(
                                uvBase.u + UV_OFFSETS[ci][0],
                                uvBase.v + UV_OFFSETS[ci][1]
                            );
                        } else {
                            // Flat color mode: apply blood tint directly
                            let fr = r, fg = g, fb = b;
                            if (isBloody) {
                                // Lerp toward dark brownish-red blood tint (35%)
                                fr = fr * 0.65 + 0.28 * 0.35;
                                fg = fg * 0.65 + 0.06 * 0.35;
                                fb = fb * 0.65 + 0.04 * 0.35;
                            }
                            // Diamond crack: darken progressively
                            if (diamondCrack > 0) {
                                const crackDarken = 1.0 - diamondCrack * 0.15;
                                fr *= crackDarken;
                                fg *= crackDarken;
                                fb *= crackDarken;
                            }
                            if (isWater) {
                                const cr = waterIsSource ? 0.5 : 1.0;
                                target.colors.push(fr * cr, fg * aoFactor, fb * aoFactor);
                            } else {
                                target.colors.push(fr * aoFactor, fg * aoFactor, fb * aoFactor);
                            }
                        }
                    }

                    const vc = target.vertexCount;
                    target.indices.push(vc, vc + 1, vc + 2, vc + 2, vc + 3, vc);
                    target.vertexCount += 4;
                }

                // Biome flora: lightweight crossed pixel-art plants on exposed soil.
                if (blockType === BLOCK_GRASS || blockType === BLOCK_SAND) {
                    const above = clientWorld.getBlock(wx, y + 1, wz);
                    if (above === BLOCK_AIR) {
                        const biome = clientWorld.getBiome(wx, wz);
                        if (texturesEnabled) {
                            addBiomeVegetation(vegetation, x, y, z, wx, wz, blockType, biome);
                        }
                        addBiomeProp(props, glowProps, x, y, z, wx, wz, blockType, biome);
                    }
                }
            }
        }
    }

    const group = new THREE.Group();
    group.position.set(cx * CHUNK_WIDTH, 0, cz * CHUNK_DEPTH);
    group.userData.chunkCx = cx;
    group.userData.chunkCz = cz;

    const solidMat = texturesEnabled ? texturedMaterial : flatMaterial;
    const waterMat = texturesEnabled ? texturedWaterMaterial : flatWaterMaterial;

    if (solid.positions.length > 0) {
        const geo = createGeometry(solid);
        const mesh = new THREE.Mesh(geo, solidMat);
        mesh.userData.chunkLayer = 'solid';
        mesh.castShadow = true;
        mesh.receiveShadow = true;
        group.add(mesh);
    }

    if (water.positions.length > 0) {
        const geo = createGeometry(water);
        const mesh = new THREE.Mesh(geo, waterMat);
        mesh.userData.chunkLayer = 'water';
        group.add(mesh);
    }

    if (vegetation.positions.length > 0) {
        const geo = createGeometry(vegetation);
        const mesh = new THREE.Mesh(geo, texturedVegetationMaterial);
        mesh.userData.chunkLayer = 'vegetation';
        group.add(mesh);
    }

    if (props.positions.length > 0) {
        const geo = createGeometry(props);
        const mesh = new THREE.Mesh(geo, biomePropMaterial);
        mesh.userData.chunkLayer = 'props';
        mesh.castShadow = true;
        mesh.receiveShadow = true;
        group.add(mesh);
    }

    if (glowProps.positions.length > 0) {
        const geo = createGeometry(glowProps);
        const mesh = new THREE.Mesh(geo, biomeGlowPropMaterial);
        mesh.userData.chunkLayer = 'glowProps';
        mesh.renderOrder = 3;
        group.add(mesh);
    }

    if (magicGlowPositions.length > 0) {
        const geometry = new THREE.BufferGeometry();
        geometry.setAttribute('position', new THREE.Float32BufferAttribute(magicGlowPositions, 3));
        geometry.setAttribute('color', new THREE.Float32BufferAttribute(magicGlowColors, 3));
        const points = new THREE.Points(geometry, magicGlowMaterial);
        points.userData.chunkLayer = 'magic';
        points.renderOrder = 3;
        group.add(points);
        const halos = new THREE.Points(geometry, magicHaloMaterial);
        halos.userData.chunkLayer = 'magicHalo';
        halos.renderOrder = 2;
        group.add(halos);
    }

    if (group.children.length === 0) return null;
    return group;
}

// ---- Biome vegetation cross billboards ----

function getBiomeTint(blockType, biome) {
    if (blockType !== BLOCK_GRASS && blockType !== BLOCK_LEAVES) return [1, 1, 1];
    const leaf = blockType === BLOCK_LEAVES;
    if (biome === BIOME_FOREST) return leaf ? [0.62, 0.76, 0.66] : [0.68, 0.80, 0.68];
    if (biome === BIOME_HILLS) return leaf ? [0.80, 0.87, 0.78] : [0.88, 0.92, 0.79];
    if (biome === BIOME_MOUNTAINS) return leaf ? [0.75, 0.91, 0.92] : [0.82, 0.94, 0.95];
    if (biome === BIOME_DESERT) return [1.03, 0.93, 0.68];
    return leaf ? [0.73, 0.84, 0.65] : [0.84, 0.90, 0.72];
}

// Simple hash to get deterministic pseudo-random per block position
function hashPos(wx, wz) {
    let h = (wx * 73856093) ^ (wz * 19349663);
    h = ((h >> 16) ^ h) * 0x45d9f3b;
    h = ((h >> 16) ^ h) & 0x7FFFFFFF;
    return h;
}
function hashFloat(h, i) {
    // Returns 0..1 from hash + index
    let v = ((h + i * 0x27d4eb2d) * 0x45d9f3b) & 0x7FFFFFFF;
    return v / 0x7FFFFFFF;
}

function addBiomeVegetation(target, x, y, z, wx, wz, blockType, biome) {
    const h = hashPos(wx, wz);
    const zoneDensity = hashFloat(h, 10);
    const nearWater = (
        clientWorld.getBlock(wx + 1, y, wz) === BLOCK_WATER
        || clientWorld.getBlock(wx - 1, y, wz) === BLOCK_WATER
        || clientWorld.getBlock(wx, y, wz + 1) === BLOCK_WATER
        || clientWorld.getBlock(wx, y, wz - 1) === BLOCK_WATER
    );

    let threshold = 0.34;
    let sprite = 0;
    if (nearWater) {
        threshold = 0.38;
        sprite = 4;
    } else if (blockType === BLOCK_SAND || biome === BIOME_DESERT) {
        threshold = 0.84;
        sprite = 6;
    } else if (biome === BIOME_FOREST) {
        threshold = 0.28;
        const choice = hashFloat(h, 14);
        sprite = choice > 0.90 ? 5 : choice > 0.52 ? 1 : 0;
    } else if (biome === BIOME_HILLS) {
        threshold = 0.45;
        sprite = hashFloat(h, 14) > 0.67 ? 7 : 0;
    } else if (biome === BIOME_MOUNTAINS) {
        threshold = 0.67;
        sprite = hashFloat(h, 14) > 0.54 ? 2 : 7;
    } else {
        threshold = 0.42;
        const choice = hashFloat(h, 14);
        sprite = choice > 0.92 ? 3 : choice > 0.83 ? 2 : 0;
    }
    if (zoneDensity < threshold) return;

    const tufts = sprite === 4 ? 2 : zoneDensity > 0.80 && sprite !== 5 ? 2 : 1;

    const baseY = y + 1;
    const uvBase = getVegetationUV(sprite);

    for (let t = 0; t < tufts; t++) {
        const seed = h + t * 7919;
        const angle = hashFloat(seed, 0) * Math.PI;
        const size = hashFloat(seed, 1);
        const grassH = sprite === 4 ? 0.78 + size * 0.58
            : sprite === 5 ? 0.24 + size * 0.24
            : sprite === 6 ? 0.38 + size * 0.34
            : 0.28 + size * 0.48;
        const halfW = sprite === 4 ? 0.15 + hashFloat(seed, 2) * 0.10
            : sprite === 5 ? 0.18 + hashFloat(seed, 2) * 0.14
            : 0.20 + hashFloat(seed, 2) * 0.24;
        const offX = (hashFloat(seed, 3) - 0.5) * 0.6;
        const offZ = (hashFloat(seed, 4) - 0.5) * 0.6;
        const cx = 0.5 + offX;
        const cz = 0.5 + offZ;

        for (let q = 0; q < 2; q++) {
            const a = angle + q * Math.PI * 0.5;
            const dx = Math.cos(a) * halfW;
            const dz = Math.sin(a) * halfW;
            const corners = [
                [cx - dx, 0,      cz - dz],
                [cx + dx, 0,      cz + dz],
                [cx + dx, grassH, cz + dz],
                [cx - dx, grassH, cz - dz],
            ];
            const nx = -Math.sin(a);
            const nz = Math.cos(a);

            for (let ci = 0; ci < 4; ci++) {
                const c = corners[ci];
                target.positions.push(x + c[0], baseY + c[1], z + c[2]);
                target.normals.push(nx, 0, nz);
                target.colors.push(1, 1, 1);
                target.uvs.push(
                    uvBase.u + (ci === 1 || ci === 2 ? uvBase.w : 0),
                    uvBase.v + (ci >= 2 ? uvBase.h : 0)
                );
            }
            const vc = target.vertexCount;
            target.indices.push(vc, vc + 1, vc + 2, vc + 2, vc + 3, vc);
            target.vertexCount += 4;
        }
    }
}

function addBiomeProp(target, glowTarget, x, y, z, wx, wz, blockType, biome) {
    const h = hashPos(wx, wz);
    const roll = hashFloat(h, 21);
    const nearWater = (
        clientWorld.getBlock(wx + 1, y, wz) === BLOCK_WATER
        || clientWorld.getBlock(wx - 1, y, wz) === BLOCK_WATER
        || clientWorld.getBlock(wx, y, wz + 1) === BLOCK_WATER
        || clientWorld.getBlock(wx, y, wz - 1) === BLOCK_WATER
    );
    if (nearWater) return;

    const baseX = x + 0.5 + (hashFloat(h, 22) - 0.5) * 0.34;
    const baseY = y + 1.005;
    const baseZ = z + 0.5 + (hashFloat(h, 23) - 0.5) * 0.34;
    const yaw = hashFloat(h, 24) * Math.PI;

    if (biome === BIOME_FOREST && roll > 0.925) {
        const count = roll > 0.975 ? 3 : 2;
        for (let i = 0; i < count; i++) {
            const angle = yaw + i * 2.25;
            const radius = i * 0.13;
            const px = baseX + Math.cos(angle) * radius;
            const pz = baseZ + Math.sin(angle) * radius;
            const height = 0.16 + hashFloat(h, 30 + i) * 0.20;
            addVoxelProp(target, px, baseY, pz, [0.075, height, 0.075], 0x9a8066, angle);
            addVoxelProp(glowTarget, px, baseY + height, pz, [0.24, 0.09, 0.24], i % 2 ? 0x9f63ff : 0x54f2c5, angle + Math.PI / 4);
            addVoxelProp(glowTarget, px, baseY + height + 0.07, pz, [0.075, 0.05, 0.075], 0xe8fff7, angle);
        }
        addVoxelProp(target, baseX, baseY, baseZ + 0.18, [0.50, 0.10, 0.16], 0x2f392b, yaw, -0.05);
    } else if (biome === BIOME_MOUNTAINS && roll > 0.94) {
        const palette = [0x58dff5, 0xbff8ff, 0x7ba8d8];
        for (let i = 0; i < 3; i++) {
            const angle = yaw + i * 2.1;
            const height = 0.28 + hashFloat(h, 40 + i) * 0.48;
            const radius = i === 0 ? 0 : 0.16;
            addVoxelProp(
                i === 1 ? target : glowTarget,
                baseX + Math.cos(angle) * radius,
                baseY,
                baseZ + Math.sin(angle) * radius,
                [0.11 + i * 0.02, height, 0.11 + i * 0.02],
                palette[i], angle, i === 0 ? -0.18 : 0.14,
            );
        }
        addVoxelProp(target, baseX, baseY, baseZ, [0.52, 0.10, 0.42], 0x52626e, yaw);
    } else if (biome === BIOME_HILLS && roll > 0.95) {
        addVoxelProp(target, baseX, baseY, baseZ, [0.42, 0.08, 0.36], 0x55465f, yaw);
        for (let i = 0; i < 4; i++) {
            const angle = yaw + i * 1.57;
            const radius = 0.11 + (i % 2) * 0.07;
            const height = 0.18 + hashFloat(h, 50 + i) * 0.28;
            addVoxelProp(target, baseX + Math.cos(angle) * radius, baseY + 0.06, baseZ + Math.sin(angle) * radius, [0.055, height, 0.055], 0x66805f, angle);
            addVoxelProp(glowTarget, baseX + Math.cos(angle) * radius, baseY + height, baseZ + Math.sin(angle) * radius, [0.10, 0.11, 0.10], i % 2 ? 0xc06dff : 0x8f75ff, angle + Math.PI / 4);
        }
    } else if ((blockType === BLOCK_SAND || biome === BIOME_DESERT) && roll > 0.96) {
        addVoxelProp(target, baseX, baseY, baseZ, [0.48, 0.10, 0.38], 0x5f3a2c, yaw);
        addVoxelProp(target, baseX - 0.12, baseY + 0.06, baseZ, [0.12, 0.34, 0.13], 0x3b2730, yaw, -0.22);
        addVoxelProp(target, baseX + 0.13, baseY + 0.06, baseZ + 0.03, [0.10, 0.27, 0.11], 0x54313a, yaw, 0.20);
        addVoxelProp(glowTarget, baseX, baseY + 0.10, baseZ - 0.04, [0.15, 0.23, 0.15], 0xff713d, yaw, Math.PI / 4);
    } else if (biome === BIOME_PLAINS && roll > 0.955) {
        for (let i = 0; i < 3; i++) {
            const angle = yaw + i * 2.1;
            const radius = i * 0.12;
            const px = baseX + Math.cos(angle) * radius;
            const pz = baseZ + Math.sin(angle) * radius;
            const height = 0.22 + hashFloat(h, 60 + i) * 0.28;
            addVoxelProp(target, px, baseY, pz, [0.045, height, 0.045], 0x4e7b49, angle);
            addVoxelProp(glowTarget, px, baseY + height, pz, [0.15, 0.07, 0.15], i === 0 ? 0xffd46a : 0xa978ff, angle + Math.PI / 4);
            addVoxelProp(glowTarget, px, baseY + height + 0.045, pz, [0.055, 0.055, 0.055], 0xe8fcff, angle);
        }
    }
}

function addVoxelProp(target, centerX, baseY, centerZ, size, color, yaw = 0, tiltZ = 0) {
    const [width, height, depth] = size;
    const cosY = Math.cos(yaw);
    const sinY = Math.sin(yaw);
    const cosZ = Math.cos(tiltZ);
    const sinZ = Math.sin(tiltZ);
    const cr = ((color >> 16) & 0xFF) / 255;
    const cg = ((color >> 8) & 0xFF) / 255;
    const cb = (color & 0xFF) / 255;

    const transform = (point, normal = false) => {
        let px = point[0] * (normal ? 1 : width);
        let py = point[1] * (normal ? 1 : height);
        let pz = point[2] * (normal ? 1 : depth);
        const zx = px * cosZ - py * sinZ;
        const zy = px * sinZ + py * cosZ;
        px = zx;
        py = zy;
        const yx = px * cosY + pz * sinY;
        const yz = -px * sinY + pz * cosY;
        return normal
            ? [yx, py, yz]
            : [centerX + yx, baseY + height * 0.5 + py, centerZ + yz];
    };

    for (const face of FACES) {
        const normal = transform(face.dir, true);
        const start = target.vertexCount;
        for (let ci = 0; ci < 4; ci++) {
            const corner = face.corners[ci];
            const local = [corner[0] - 0.5, corner[1] - 0.5, corner[2] - 0.5];
            const point = transform(local);
            target.positions.push(...point);
            target.normals.push(...normal);
            const shade = face.name === 'top' ? 1.08 : face.name === 'bottom' ? 0.68 : 0.90;
            target.colors.push(Math.min(1, cr * shade), Math.min(1, cg * shade), Math.min(1, cb * shade));
            target.uvs.push(ci === 1 || ci === 2 ? 1 : 0, ci >= 2 ? 1 : 0);
        }
        target.indices.push(start, start + 1, start + 2, start + 2, start + 3, start);
        target.vertexCount += 4;
    }
}

/**
 * Compute basic ambient occlusion for a vertex corner on a face.
 * Checks the 3 diagonal neighbors around that corner in the face's plane.
 * Returns 0-3 (number of solid blocks found = darker).
 */
function computeAO(wx, wy, wz, corner, dir) {
    // Determine the two tangent axes (not the normal axis)
    let axis1, axis2;
    if (dir[1] !== 0) {
        // Top or bottom face: tangent axes are X and Z
        axis1 = [corner[0] * 2 - 1, 0, 0];  // -1 or +1 in X
        axis2 = [0, 0, corner[2] * 2 - 1];  // -1 or +1 in Z
    } else if (dir[0] !== 0) {
        // Left or right face: tangent axes are Y and Z
        axis1 = [0, corner[1] * 2 - 1, 0];
        axis2 = [0, 0, corner[2] * 2 - 1];
    } else {
        // Front or back face: tangent axes are X and Y
        axis1 = [corner[0] * 2 - 1, 0, 0];
        axis2 = [0, corner[1] * 2 - 1, 0];
    }

    // Offset into the face's normal direction
    const ox = wx + dir[0];
    const oy = wy + dir[1];
    const oz = wz + dir[2];

    const s1 = isSolidAO(ox + axis1[0], oy + axis1[1], oz + axis1[2]);
    const s2 = isSolidAO(ox + axis2[0], oy + axis2[1], oz + axis2[2]);
    const sc = isSolidAO(ox + axis1[0] + axis2[0], oy + axis1[1] + axis2[1], oz + axis1[2] + axis2[2]);

    if (s1 && s2) return 3;
    return s1 + s2 + sc;
}

function isSolidAO(wx, wy, wz) {
    const b = clientWorld.getBlock(wx, wy, wz);
    return (b !== BLOCK_AIR && b !== BLOCK_WATER) ? 1 : 0;
}

function createGeometry(data) {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(data.positions, 3));
    geometry.setAttribute('normal', new THREE.Float32BufferAttribute(data.normals, 3));
    geometry.setAttribute('color', new THREE.Float32BufferAttribute(data.colors, 3));
    if (data.uvs.length > 0) {
        geometry.setAttribute('uv', new THREE.Float32BufferAttribute(data.uvs, 2));
    }
    geometry.setIndex(data.indices);
    return geometry;
}
