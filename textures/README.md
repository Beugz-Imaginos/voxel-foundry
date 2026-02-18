# Textures

Les textures des blocs sont generees de maniere procedurale au demarrage du client via HTML5 Canvas2D.
Voir `client/js/texture_atlas.js` pour le code de generation.

## Configuration

Dans le fichier `.env` a la racine du projet :

```
# Activer les textures (true/false)
TEXTURES_ENABLED=true
```

- `true` : textures pixel art 16x16 avec bruit et details
- `false` : couleurs plates (style original)

## Blocs et styles de textures

| ID | Bloc        | Style                                          |
|----|-------------|------------------------------------------------|
| 1  | Herbe       | Dessus vert, cotes terre avec bande d'herbe    |
| 2  | Terre       | Bruit brun avec grains                         |
| 3  | Pierre      | Gris avec fissures et reflets                  |
| 4  | Bois        | Dessus anneaux, cotes ecorce verticale         |
| 5  | Sable       | Bruit jaune avec grains clairs                 |
| 6  | Eau         | Bruit bleu avec reflets (semi-transparent)     |
| 7  | Feuilles    | Vert avec trous sombres et reflets clairs      |
| 8  | Pave        | Gris avec grille de mortier en briques         |

## Architecture technique

- **Atlas** : Canvas 64x256 pixels (puissance de 2 pour WebGL)
- **Tuiles** : 16x16 pixels par face, 3 colonnes (dessus, cote, dessous) x 8 lignes (blocs 1-8)
- **Filtre** : `NearestFilter` pour conserver le style pixel art
- **AO** : L'ambient occlusion fonctionne en multipliant la texture par une couleur de vertex en niveaux de gris
- **Compatibilite** : Quand les textures sont desactivees, le systeme de vertex colors original est utilise
