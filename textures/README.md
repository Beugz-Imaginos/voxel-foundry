# Textures

Le rendu utilise un atlas hybride construit au démarrage par `client/js/texture_atlas.js`.

- Les blocs naturels gardent leurs textures procédurales déterministes : herbe, terre, pierre, bois, sable, eau, feuilles, pavé et diamant.
- Les blocs fantasy utilisent la planche de production `client/assets/fantasy-materials-sheet.png` : pierre runique, cristal arcanique, obsidienne, bois sombre, pierre lunaire et brique lumineuse.
- La végétation utilise `client/assets/fantasy-flora-sheet.png` : herbe, fougère, clochette bleue, fleur solaire, roseaux, champignon lumineux, arbuste sec et bruyère arcanique.
- Si cette image ne peut pas être chargée, les six lignes procédurales d'origine restent en place. Le monde ne devient jamais invisible ou inutilisable à cause d'un asset manquant.

## Configuration

Dans le fichier `.env` à la racine du projet :

```text
TEXTURES_ENABLED=true
```

- `true` : atlas hybride, variations par position, occlusion ambiante et matériaux fantasy détaillés.
- `false` : palette en couleurs plates.

## Planche fantasy

La planche PNG suit une grille stricte de 3 colonnes × 2 lignes, sans marge :

| Cellule | Bloc |
|---|---|
| 1 | Pierre runique gravée |
| 2 | Cristal arcanique cyan |
| 3 | Obsidienne veinée de violet |
| 4 | Bois sombre sculpté |
| 5 | Pierre lunaire céleste |
| 6 | Brique lumineuse ambrée |

Chaque cellule 512×512 est rééchantillonnée dans une tuile 64×64 de l'atlas WebGL. Les variantes de faces sont obtenues par miroir déterministe, ce qui évite la répétition exacte sans introduire de nouvelle requête réseau.

## Architecture technique

- Atlas logique : 5 colonnes × 16 lignes.
- Tuiles naturelles : dessinées en 16×16 puis agrandies sans lissage.
- Tuiles fantasy : rasterisées directement en 64×64.
- Atlas GPU final : 320×1024, `NearestFilter`, espace colorimétrique sRGB et anisotropie 4×.
- Variantes : dessus, côté, dessous et deux miroirs alternatifs.
- Fallback : lignes fantasy procédurales conservées jusqu'au chargement réussi du PNG.
- AO : la couleur des sommets module la texture sans écraser sa palette.

## Planche de végétation

- Grille logique : 4 colonnes × 2 lignes, huit silhouettes détourées.
- Détourage : alpha PNG issu d'un fond chromatique uniforme, avec bord propre et coins transparents.
- Atlas GPU : les huit cellules sont réassemblées horizontalement en tuiles 128×128.
- Géométrie : deux plans croisés par touffe pour conserver du volume sous tous les angles.
- Animation : le shader déplace uniquement les sommets supérieurs, avec une phase dépendant de la position mondiale.
- Rendu : `alphaTest`, double face et écriture de profondeur pour éviter les halos et les erreurs de tri.
- Fallback : les huit sprites Canvas 16×16 restent disponibles jusqu'au chargement du PNG.
