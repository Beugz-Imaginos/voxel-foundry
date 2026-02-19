/**
 * Converts chunk block data into a Three.js mesh with face culling.
 * Includes basic ambient occlusion for more depth.
 * Supports optional texture atlas (procedurally generated).
 */

import * as THREE from 'three';
import {
    CHUNK_WIDTH, CHUNK_DEPTH, CHUNK_HEIGHT,
    BLOCK_AIR, BLOCK_WATER, BLOCK_GRASS, BLOCK_DIAMOND, BLOCK_COLORS,
} from './constants.js';
import { clientWorld } from './world.js';
import { chunkKey, blockIndex } from './utils.js';
import { createTextureAtlas, getUVForFace, UV_TILE_W, UV_TILE_H, UV_GRASS_BLADES } from './texture_atlas.js';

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

// Shared time uniform for water animation
const waterTime = { value: 0.0 };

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
            `varying float vIsSource;
             void main() {`
        );
        shader.fragmentShader = shader.fragmentShader.replace(
            '#include <dithering_fragment>',
            `#include <dithering_fragment>
             if (vIsSource > 0.5) {
                 gl_FragColor.rgb += vec3(0.05, 0.08, 0.12);
             }`
        );
    };
}

function addGrassWind(material) {
    material.onBeforeCompile = (shader) => {
        shader.uniforms.uTime = waterTime; // reuse same time uniform
        shader.vertexShader = shader.vertexShader.replace(
            'void main() {',
            `uniform float uTime;
             void main() {`
        );
        // Sway only tip vertices (fract(y) > 0 means non-integer = tip)
        shader.vertexShader = shader.vertexShader.replace(
            '#include <begin_vertex>',
            `#include <begin_vertex>
             float sway = fract(position.y);
             if (sway > 0.01) {
                 float phase = position.x * 1.3 + position.z * 0.9;
                 transformed.x += sin(uTime * 1.5 + phase) * 0.06 * sway;
                 transformed.z += cos(uTime * 1.2 + phase * 0.7) * 0.04 * sway;
             }`
        );
    };
}

const flatWaterMaterial = new THREE.MeshLambertMaterial({
    vertexColors: true,
    transparent: true,
    opacity: 0.55,
    side: THREE.DoubleSide,
});
addWaterWaves(flatWaterMaterial);

// Texture state
let texturesEnabled = false;
let texturedMaterial = null;
let texturedWaterMaterial = null;
let texturedVegetationMaterial = null;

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
    texturedWaterMaterial = new THREE.MeshLambertMaterial({
        map: atlas,
        vertexColors: true,
        transparent: true,
        opacity: 0.55,
        side: THREE.DoubleSide,
    });
    addWaterWaves(texturedWaterMaterial);
    texturedVegetationMaterial = new THREE.MeshLambertMaterial({
        map: atlas,
        vertexColors: true,
        alphaTest: 0.5,
        side: THREE.DoubleSide,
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

    for (let y = 0; y < CHUNK_HEIGHT; y++) {
        for (let z = 0; z < CHUNK_DEPTH; z++) {
            for (let x = 0; x < CHUNK_WIDTH; x++) {
                const blockType = chunk.blocks[blockIndex(x, y, z)];
                if (blockType === BLOCK_AIR) continue;

                const wx = cx * CHUNK_WIDTH + x;
                const wz = cz * CHUNK_DEPTH + z;
                const isWater = blockType === BLOCK_WATER;
                const target = isWater ? water : solid;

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
                            let cr = isWater ? (waterIsSource ? 0.5 : 1.0) : aoFactor;
                            // Green channel: 0.1 = blood stain, aoFactor = normal
                            let cg = (!isWater && isBloody) ? 0.1 : aoFactor;
                            let cb = aoFactor;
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

                // Grass blades: cross billboards on top of grass blocks (textured mode only)
                if (texturesEnabled && blockType === BLOCK_GRASS) {
                    const above = clientWorld.getBlock(wx, y + 1, wz);
                    if (above === BLOCK_AIR) {
                        addGrassBillboards(vegetation, x, y, z, wx, wz);
                    }
                }
            }
        }
    }

    const group = new THREE.Group();
    group.position.set(cx * CHUNK_WIDTH, 0, cz * CHUNK_DEPTH);

    const solidMat = texturesEnabled ? texturedMaterial : flatMaterial;
    const waterMat = texturesEnabled ? texturedWaterMaterial : flatWaterMaterial;

    if (solid.positions.length > 0) {
        const geo = createGeometry(solid);
        const mesh = new THREE.Mesh(geo, solidMat);
        mesh.castShadow = true;
        mesh.receiveShadow = true;
        group.add(mesh);
    }

    if (water.positions.length > 0) {
        const geo = createGeometry(water);
        group.add(new THREE.Mesh(geo, waterMat));
    }

    if (vegetation.positions.length > 0) {
        const geo = createGeometry(vegetation);
        group.add(new THREE.Mesh(geo, texturedVegetationMaterial));
    }

    if (group.children.length === 0) return null;
    return group;
}

// ---- Grass cross billboards ----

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

function addGrassBillboards(target, x, y, z, wx, wz) {
    const h = hashPos(wx, wz);

    // Zone check: ~30% of blocks have no grass (bare patches)
    const zoneDensity = hashFloat(h, 10);
    if (zoneDensity < 0.30) return;

    // Number of tufts: 1-3 based on density
    const tufts = zoneDensity > 0.75 ? 3 : zoneDensity > 0.50 ? 2 : 1;

    const baseY = y + 1;
    const uvBase = UV_GRASS_BLADES;

    for (let t = 0; t < tufts; t++) {
        const seed = h + t * 7919;
        const angle = hashFloat(seed, 0) * Math.PI;
        const grassH = 0.15 + hashFloat(seed, 1) * 0.40;
        const halfW = 0.20 + hashFloat(seed, 2) * 0.25;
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
                    uvBase.u + UV_OFFSETS[ci][0],
                    uvBase.v + UV_OFFSETS[ci][1]
                );
            }
            const vc = target.vertexCount;
            target.indices.push(vc, vc + 1, vc + 2, vc + 2, vc + 3, vc);
            target.vertexCount += 4;
        }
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
