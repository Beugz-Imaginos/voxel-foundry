import * as THREE from 'three';
import { clientWorld } from './world.js';
import {
    BIOME_NAMES, BIOME_PLAINS, BIOME_FOREST, BIOME_HILLS,
    BIOME_MOUNTAINS, BIOME_DESERT,
} from './constants.js';

const PROFILES = {
    [BIOME_PLAINS]: { fog: 0x88b7a5, mix: 0.08, density: 1.00, ground: 0x536b35 },
    [BIOME_FOREST]: { fog: 0x426d67, mix: 0.18, density: 1.22, ground: 0x263f32 },
    [BIOME_HILLS]: { fog: 0x7188a1, mix: 0.12, density: 1.08, ground: 0x4e5639 },
    [BIOME_MOUNTAINS]: { fog: 0xa6c5d7, mix: 0.16, density: 1.34, ground: 0x52606a },
    [BIOME_DESERT]: { fog: 0xd5ad72, mix: 0.17, density: 0.88, ground: 0x80643b },
};

export class BiomeAmbience {
    constructor(scene, camera, hemisphereLight) {
        this.scene = scene;
        this.camera = camera;
        this.hemisphereLight = hemisphereLight;
        this.currentBiome = -1;
        this.targetGround = new THREE.Color(PROFILES[BIOME_PLAINS].ground);
        this.indicator = document.getElementById('biome-indicator');
    }

    update(dt, underwater = false) {
        const biome = clientWorld.getBiome(
            Math.floor(this.camera.position.x),
            Math.floor(this.camera.position.z),
        );
        const profile = PROFILES[biome] || PROFILES[BIOME_PLAINS];
        if (biome !== this.currentBiome) {
            this.currentBiome = biome;
            this.targetGround.setHex(profile.ground);
            if (this.indicator) this.indicator.textContent = BIOME_NAMES[biome] || BIOME_NAMES[BIOME_PLAINS];
        }
        this.hemisphereLight.groundColor.lerp(this.targetGround, Math.min(1, dt * 0.8));
        if (underwater || !this.scene.fog) return;
        this.scene.fog.color.lerp(new THREE.Color(profile.fog), profile.mix);
        this.scene.fog.density *= profile.density;
    }
}
