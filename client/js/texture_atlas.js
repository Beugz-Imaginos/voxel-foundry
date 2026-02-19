/**
 * Procedural texture atlas generator.
 * Creates Minecraft-style 16x16 pixel art textures for each block type.
 *
 * Atlas layout: rows = block IDs (1-8), columns = top(0), side(1), bottom(2).
 * Canvas is padded to power-of-two (64x256) for WebGL compatibility.
 *
 * Uses a seeded PRNG for deterministic textures.
 */

import * as THREE from 'three';

const TILE = 16;
const TEX_W = 80;   // 5 columns: top, side, bottom, top_v2, side_v2
const TEX_H = 256;

export const UV_TILE_W = TILE / TEX_W;
export const UV_TILE_H = TILE / TEX_H;

/**
 * Get UV coordinates for a block face.
 * @param {number} blockType
 * @param {string} faceName - 'top', 'side', or 'bottom'
 * @param {number} variant - 0 or 1 for texture variation
 */
export function getUVForFace(blockType, faceName, variant = 0) {
    let col;
    if (variant === 1) {
        // Variant textures in columns 3-4
        col = faceName === 'top' ? 3 : faceName === 'side' ? 4 : 2;
    } else {
        col = faceName === 'top' ? 0 : faceName === 'side' ? 1 : 2;
    }
    const row = blockType;
    return {
        u: (col * TILE) / TEX_W,
        v: 1.0 - ((row + 1) * TILE) / TEX_H,
    };
}

// ---- Seeded PRNG (mulberry32) ----

function mulberry32(seed) {
    let s = seed | 0;
    return function () {
        s = (s + 0x6D2B79F5) | 0;
        let t = Math.imul(s ^ (s >>> 15), 1 | s);
        t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
        return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
}

// ---- Low-level drawing helpers ----

function px(img, x, y, r, g, b) {
    if (x < 0 || x >= img.w || y < 0 || y >= img.h) return;
    const i = (y * img.w + x) * 4;
    img.data[i] = r | 0;
    img.data[i + 1] = g | 0;
    img.data[i + 2] = b | 0;
    img.data[i + 3] = 255;
}

function pxA(img, x, y, r, g, b, a) {
    if (x < 0 || x >= img.w || y < 0 || y >= img.h) return;
    const i = (y * img.w + x) * 4;
    img.data[i] = r | 0;
    img.data[i + 1] = g | 0;
    img.data[i + 2] = b | 0;
    img.data[i + 3] = a | 0;
}

function cl(v) { return Math.max(0, Math.min(255, v)); }

// ---- Grass blade UV (row 0, col 0 of atlas) ----
export const UV_GRASS_BLADES = {
    u: 0,
    v: 1.0 - (1 * TILE) / TEX_H,
};

// ---- Texture drawing functions ----

function drawGrassTop(img, ox, oy, rng) {
    const greens = [
        [93, 160, 44], [82, 148, 38], [100, 168, 50], [75, 140, 35],
        [88, 152, 42], [70, 135, 32], [95, 155, 46], [105, 170, 52],
    ];
    // Patches of varying green
    for (let py = 0; py < 16; py += 4) {
        for (let px2 = 0; px2 < 16; px2 += 4) {
            const c = greens[(rng() * greens.length) | 0];
            for (let dy = 0; dy < 4; dy++) {
                for (let dx = 0; dx < 4; dx++) {
                    const v = (rng() - 0.5) * 16;
                    px(img, ox + px2 + dx, oy + py + dy,
                        cl(c[0] + v), cl(c[1] + v), cl(c[2] + v));
                }
            }
        }
    }
    // Dark shadows between blades
    for (let i = 0; i < 12; i++) {
        px(img, ox + ((rng() * 16) | 0), oy + ((rng() * 16) | 0), 55, 110, 28);
    }
    // Bright highlights
    for (let i = 0; i < 8; i++) {
        px(img, ox + ((rng() * 16) | 0), oy + ((rng() * 16) | 0), 120, 190, 65);
    }
}

function drawGrassSide(img, ox, oy, rng) {
    // Bottom 12 rows: dirt
    for (let py = 4; py < 16; py++) {
        for (let px2 = 0; px2 < 16; px2++) {
            const v = (rng() - 0.5) * 20;
            px(img, ox + px2, oy + py,
                cl(134 + v), cl(96 + v), cl(62 + v));
        }
    }
    // Top 3 rows: grass
    for (let py = 0; py < 3; py++) {
        for (let px2 = 0; px2 < 16; px2++) {
            const v = (rng() - 0.5) * 18;
            px(img, ox + px2, oy + py,
                cl(82 + v), cl(148 + v), cl(38 + v));
        }
    }
    // Row 3: irregular grass edge
    for (let px2 = 0; px2 < 16; px2++) {
        if (rng() > 0.4) {
            const v = (rng() - 0.5) * 15;
            px(img, ox + px2, oy + 3, cl(80 + v), cl(140 + v), cl(36 + v));
        } else {
            const v = (rng() - 0.5) * 18;
            px(img, ox + px2, oy + 3, cl(134 + v), cl(96 + v), cl(62 + v));
        }
    }
    // Hanging roots below grass line
    for (let i = 0; i < 5; i++) {
        const x = (rng() * 16) | 0;
        const len = 1 + ((rng() * 3) | 0);
        for (let dy = 0; dy < len; dy++) {
            px(img, ox + x, oy + 4 + dy, 105, 78, 48);
        }
    }
    // Dirt pebbles
    for (let i = 0; i < 6; i++) {
        px(img, ox + ((rng() * 16) | 0), oy + 6 + ((rng() * 10) | 0), 108, 74, 45);
    }
}

function drawDirt(img, ox, oy, rng) {
    for (let py = 0; py < 16; py++) {
        for (let px2 = 0; px2 < 16; px2++) {
            const v = (rng() - 0.5) * 22;
            const v2 = (rng() - 0.5) * 8;
            px(img, ox + px2, oy + py,
                cl(134 + v), cl(96 + v + v2), cl(62 + v));
        }
    }
    for (let i = 0; i < 10; i++) {
        px(img, ox + ((rng() * 16) | 0), oy + ((rng() * 16) | 0), 100, 68, 40);
    }
    for (let i = 0; i < 6; i++) {
        px(img, ox + ((rng() * 16) | 0), oy + ((rng() * 16) | 0), 155, 115, 78);
    }
}

function drawStone(img, ox, oy, rng, brightness) {
    const b = brightness || 0;
    for (let py = 0; py < 16; py++) {
        for (let px2 = 0; px2 < 16; px2++) {
            const v = (rng() - 0.5) * 16;
            const base = 128 + b;
            px(img, ox + px2, oy + py, cl(base + v), cl(base + v), cl(base + v));
        }
    }
    // Horizontal cracks
    const numCracks = 2 + ((rng() * 2) | 0);
    for (let c = 0; c < numCracks; c++) {
        let cx = (rng() * 4) | 0;
        const cy = 2 + ((rng() * 12) | 0);
        const len = 6 + ((rng() * 8) | 0);
        for (let i = 0; i < len && cx < 16; i++) {
            px(img, ox + cx, oy + cy, 95 + b, 95 + b, 95 + b);
            cx++;
        }
    }
    // Mineral specks
    for (let i = 0; i < 5; i++) {
        px(img, ox + ((rng() * 16) | 0), oy + ((rng() * 16) | 0),
            155 + b, 152 + b, 145 + b);
    }
    // Dark spots
    for (let i = 0; i < 8; i++) {
        px(img, ox + ((rng() * 16) | 0), oy + ((rng() * 16) | 0),
            105 + b, 105 + b, 105 + b);
    }
}

function drawWoodTop(img, ox, oy, rng) {
    const cx = 7 + (rng() - 0.5) * 2;
    const cy = 7 + (rng() - 0.5) * 2;
    for (let py = 0; py < 16; py++) {
        for (let px2 = 0; px2 < 16; px2++) {
            const dx = px2 - cx;
            const dy = py - cy;
            const dist = Math.sqrt(dx * dx + dy * dy);
            const ring = Math.sin(dist * 1.8) * 0.5 + 0.5;
            const v = (rng() - 0.5) * 12;
            const base = ring > 0.5 ? [168, 132, 82] : [140, 106, 62];
            px(img, ox + px2, oy + py,
                cl(base[0] + v), cl(base[1] + v), cl(base[2] + v));
        }
    }
    // Center pith
    px(img, ox + 7, oy + 7, 110, 82, 48);
    px(img, ox + 8, oy + 7, 110, 82, 48);
    px(img, ox + 7, oy + 8, 110, 82, 48);
    px(img, ox + 8, oy + 8, 115, 86, 52);
}

function drawWoodSide(img, ox, oy, rng) {
    // Vertical bark with alternating light/dark columns
    for (let px2 = 0; px2 < 16; px2++) {
        const colShade = ((px2 + ((rng() * 3) | 0)) % 4 < 2) ? 0 : -18;
        for (let py = 0; py < 16; py++) {
            const v = (rng() - 0.5) * 14;
            px(img, ox + px2, oy + py,
                cl(123 + colShade + v), cl(91 + colShade + v), cl(50 + colShade + v));
        }
    }
    // Horizontal bark crevices
    for (let py = 0; py < 16; py += (3 + ((rng() * 3) | 0))) {
        for (let px2 = 0; px2 < 16; px2++) {
            if (rng() > 0.3) {
                px(img, ox + px2, oy + py, 88, 62, 34);
            }
        }
    }
    // Dark knots
    for (let i = 0; i < 2; i++) {
        const kx = 2 + ((rng() * 12) | 0);
        const ky = 2 + ((rng() * 12) | 0);
        px(img, ox + kx, oy + ky, 82, 58, 30);
        px(img, ox + kx + 1, oy + ky, 90, 65, 36);
    }
}

function drawSand(img, ox, oy, rng) {
    for (let py = 0; py < 16; py++) {
        const strata = ((py % 5) < 2) ? 6 : -4;
        for (let px2 = 0; px2 < 16; px2++) {
            const v = (rng() - 0.5) * 14;
            px(img, ox + px2, oy + py,
                cl(228 + strata + v), cl(212 + strata + v), cl(164 + strata + v));
        }
    }
    // Bright specks
    for (let i = 0; i < 10; i++) {
        px(img, ox + ((rng() * 16) | 0), oy + ((rng() * 16) | 0), 248, 240, 200);
    }
    // Dark specks
    for (let i = 0; i < 6; i++) {
        px(img, ox + ((rng() * 16) | 0), oy + ((rng() * 16) | 0), 195, 178, 130);
    }
}

function drawWater(img, ox, oy, rng) {
    for (let py = 0; py < 16; py++) {
        const wave = Math.sin(py * 0.8) * 12;
        for (let px2 = 0; px2 < 16; px2++) {
            const v = (rng() - 0.5) * 15;
            const wave2 = Math.sin((px2 + py) * 0.5) * 8;
            px(img, ox + px2, oy + py,
                cl(50 + wave + wave2 + v),
                cl(110 + wave + wave2 + v),
                cl(200 + wave + v));
        }
    }
    // Caustic highlights
    for (let i = 0; i < 8; i++) {
        px(img, ox + ((rng() * 16) | 0), oy + ((rng() * 16) | 0), 140, 200, 255);
    }
}

function drawLeaves(img, ox, oy, rng) {
    const greens = [
        [54, 150, 54], [42, 130, 42], [62, 160, 52], [48, 138, 45],
    ];
    for (let py = 0; py < 16; py++) {
        for (let px2 = 0; px2 < 16; px2++) {
            // Checkerboard-ish leaf pattern with gaps
            const checker = ((px2 + py) % 2 === 0);
            const isLeaf = checker ? (rng() > 0.15) : (rng() > 0.35);
            if (isLeaf) {
                const c = greens[(rng() * greens.length) | 0];
                const v = (rng() - 0.5) * 18;
                px(img, ox + px2, oy + py,
                    cl(c[0] + v), cl(c[1] + v), cl(c[2] + v));
            } else {
                px(img, ox + px2, oy + py, 20, 58, 20);
            }
        }
    }
    // Extra bright highlights
    for (let i = 0; i < 10; i++) {
        px(img, ox + ((rng() * 16) | 0), oy + ((rng() * 16) | 0), 95, 185, 60);
    }
}

function drawGrassBlades(img, ox, oy, rng) {
    // Clear tile to transparent
    for (let py = 0; py < 16; py++) {
        for (let px2 = 0; px2 < 16; px2++) {
            pxA(img, ox + px2, oy + py, 0, 0, 0, 0);
        }
    }
    // Draw 7 blades of grass at varying positions and heights
    const bladePositions = [];
    for (let i = 0; i < 7; i++) {
        bladePositions.push({
            x: 1 + ((rng() * 14) | 0),
            h: 6 + ((rng() * 9) | 0),  // height 6-14 pixels
        });
    }
    const greens = [
        [72, 155, 38], [85, 165, 42], [65, 140, 32], [90, 170, 48],
        [78, 148, 36], [95, 175, 50], [68, 138, 30],
    ];
    for (let i = 0; i < bladePositions.length; i++) {
        const blade = bladePositions[i];
        const c = greens[i % greens.length];
        for (let dy = 0; dy < blade.h; dy++) {
            const py = 15 - dy; // grow from bottom
            const tipFactor = dy / blade.h;
            // Blades get brighter toward the tip
            const brighten = tipFactor * 35;
            const v = (rng() - 0.5) * 12;
            pxA(img, ox + blade.x, oy + py,
                cl(c[0] + brighten + v), cl(c[1] + brighten + v), cl(c[2] + brighten + v), 255);
            // Some blades are 2px wide at the base
            if (dy < blade.h * 0.5 && rng() > 0.3) {
                const side = rng() > 0.5 ? 1 : -1;
                pxA(img, ox + blade.x + side, oy + py,
                    cl(c[0] + v - 5), cl(c[1] + v - 5), cl(c[2] + v - 5), 255);
            }
        }
    }
}

function drawCobblestone(img, ox, oy, rng) {
    // Mortar background
    for (let py = 0; py < 16; py++) {
        for (let px2 = 0; px2 < 16; px2++) {
            const v = (rng() - 0.5) * 8;
            px(img, ox + px2, oy + py, cl(160 + v), cl(158 + v), cl(155 + v));
        }
    }
    // Irregular stone shapes
    const stones = [
        [0, 0, 7, 3], [8, 0, 8, 4], [0, 4, 5, 4], [6, 4, 5, 3],
        [12, 4, 4, 4], [0, 9, 8, 3], [9, 8, 7, 4], [0, 13, 6, 3],
        [7, 12, 5, 4], [13, 12, 3, 4],
    ];
    const grays = [120, 115, 125, 108, 130, 112, 118, 122, 106, 128];
    for (let si = 0; si < stones.length; si++) {
        const [sx, sy, sw, sh] = stones[si];
        const g = grays[si] + ((rng() - 0.5) * 10);
        for (let dy = 0; dy < sh; dy++) {
            for (let dx = 0; dx < sw; dx++) {
                const v = (rng() - 0.5) * 12;
                px(img, ox + sx + dx, oy + sy + dy, cl(g + v), cl(g + v), cl(g + v));
            }
        }
        // Highlight on top edge
        for (let dx = 0; dx < sw; dx++) {
            const v = (rng() - 0.5) * 6;
            px(img, ox + sx + dx, oy + sy, cl(g + 20 + v), cl(g + 20 + v), cl(g + 20 + v));
        }
        // Shadow on bottom edge
        for (let dx = 0; dx < sw; dx++) {
            const by = sy + sh - 1;
            if (by < 16) {
                const v = (rng() - 0.5) * 6;
                px(img, ox + sx + dx, oy + by, cl(g - 15 + v), cl(g - 15 + v), cl(g - 15 + v));
            }
        }
    }
}

function drawDiamond(img, ox, oy, rng, brightness = 0) {
    // Base: deep cyan stone matrix
    for (let py = 0; py < 16; py++) {
        for (let px2 = 0; px2 < 16; px2++) {
            const v = (rng() - 0.5) * 10;
            px(img, ox + px2, oy + py, cl(50 + v + brightness), cl(90 + v + brightness), cl(95 + v + brightness));
        }
    }
    // Diamond crystals: bright cyan/teal facets scattered
    const crystals = [
        [3, 2, 4, 4], [10, 1, 4, 5], [1, 8, 5, 3], [7, 7, 3, 4],
        [12, 9, 3, 5], [5, 12, 4, 3], [10, 13, 4, 2],
    ];
    const cyans = [
        [80, 220, 220], [60, 200, 210], [100, 240, 230], [70, 210, 200],
        [90, 230, 225], [65, 205, 215], [85, 225, 220],
    ];
    for (let ci = 0; ci < crystals.length; ci++) {
        const [sx, sy, sw, sh] = crystals[ci];
        const [cr, cg, cb] = cyans[ci];
        for (let dy = 0; dy < sh; dy++) {
            for (let dx = 0; dx < sw; dx++) {
                const v = (rng() - 0.5) * 15;
                px(img, ox + sx + dx, oy + sy + dy, cl(cr + v + brightness), cl(cg + v + brightness), cl(cb + v + brightness));
            }
        }
        // Sparkle highlight on top-left of crystal
        const hv = (rng() - 0.5) * 5;
        px(img, ox + sx, oy + sy, cl(200 + hv), cl(255 + hv), cl(255 + hv));
        if (sw > 1) px(img, ox + sx + 1, oy + sy, cl(160 + hv), cl(245 + hv), cl(245 + hv));
    }
}

// ---- Main generator ----

export function createTextureAtlas() {
    const canvas = document.createElement('canvas');
    canvas.width = TEX_W;
    canvas.height = TEX_H;
    const ctx = canvas.getContext('2d');

    const img = ctx.createImageData(TEX_W, TEX_H);
    img.w = TEX_W;
    img.h = TEX_H;

    // Fill alpha to 255
    for (let i = 3; i < img.data.length; i += 4) {
        img.data[i] = 255;
    }

    const rng = mulberry32(42);
    const rng2 = mulberry32(137);  // different seed for variant textures

    // Row 0: Grass blades overlay (transparent background)
    drawGrassBlades(img, 0, 0, rng);

    // Block 1: Grass
    drawGrassTop(img, 0, TILE * 1, rng);
    drawGrassSide(img, TILE, TILE * 1, rng);
    drawDirt(img, TILE * 2, TILE * 1, rng);
    drawGrassTop(img, TILE * 3, TILE * 1, rng2);   // variant top
    drawGrassSide(img, TILE * 4, TILE * 1, rng2);   // variant side

    // Block 2: Dirt
    drawDirt(img, 0, TILE * 2, rng);
    drawDirt(img, TILE, TILE * 2, rng);
    drawDirt(img, TILE * 2, TILE * 2, rng);
    drawDirt(img, TILE * 3, TILE * 2, rng2);        // variant
    drawDirt(img, TILE * 4, TILE * 2, rng2);

    // Block 3: Stone
    drawStone(img, 0, TILE * 3, rng, 10);
    drawStone(img, TILE, TILE * 3, rng, 0);
    drawStone(img, TILE * 2, TILE * 3, rng, -10);
    drawStone(img, TILE * 3, TILE * 3, rng2, 5);    // variant
    drawStone(img, TILE * 4, TILE * 3, rng2, -5);

    // Block 4: Wood
    drawWoodTop(img, 0, TILE * 4, rng);
    drawWoodSide(img, TILE, TILE * 4, rng);
    drawWoodTop(img, TILE * 2, TILE * 4, rng);
    drawWoodTop(img, TILE * 3, TILE * 4, rng2);     // variant
    drawWoodSide(img, TILE * 4, TILE * 4, rng2);

    // Block 5: Sand
    drawSand(img, 0, TILE * 5, rng);
    drawSand(img, TILE, TILE * 5, rng);
    drawSand(img, TILE * 2, TILE * 5, rng);
    drawSand(img, TILE * 3, TILE * 5, rng2);        // variant
    drawSand(img, TILE * 4, TILE * 5, rng2);

    // Block 6: Water
    drawWater(img, 0, TILE * 6, rng);
    drawWater(img, TILE, TILE * 6, rng);
    drawWater(img, TILE * 2, TILE * 6, rng);
    drawWater(img, TILE * 3, TILE * 6, rng2);       // variant
    drawWater(img, TILE * 4, TILE * 6, rng2);

    // Block 7: Leaves
    drawLeaves(img, 0, TILE * 7, rng);
    drawLeaves(img, TILE, TILE * 7, rng);
    drawLeaves(img, TILE * 2, TILE * 7, rng);
    drawLeaves(img, TILE * 3, TILE * 7, rng2);      // variant
    drawLeaves(img, TILE * 4, TILE * 7, rng2);

    // Block 8: Cobblestone
    drawCobblestone(img, 0, TILE * 8, rng);
    drawCobblestone(img, TILE, TILE * 8, rng);
    drawCobblestone(img, TILE * 2, TILE * 8, rng);
    drawCobblestone(img, TILE * 3, TILE * 8, rng2); // variant
    drawCobblestone(img, TILE * 4, TILE * 8, rng2);

    // Block 9: Diamond
    drawDiamond(img, 0, TILE * 9, rng, 10);
    drawDiamond(img, TILE, TILE * 9, rng, 0);
    drawDiamond(img, TILE * 2, TILE * 9, rng, -10);
    drawDiamond(img, TILE * 3, TILE * 9, rng2, 5);  // variant
    drawDiamond(img, TILE * 4, TILE * 9, rng2, -5);

    ctx.putImageData(img, 0, 0);

    const texture = new THREE.CanvasTexture(canvas);
    texture.magFilter = THREE.NearestFilter;
    texture.minFilter = THREE.NearestFilter;
    texture.colorSpace = THREE.SRGBColorSpace;
    texture.needsUpdate = true;
    return texture;
}
