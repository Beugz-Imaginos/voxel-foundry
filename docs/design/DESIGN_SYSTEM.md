# Voxel Foundry — design system 0.2

## Direction

Fantasy voxel nocturne, lisible et immersive. Le monde reste plein écran; l'interface utilise des surfaces en verre sombre, des filets gravés et trois accents fonctionnels : cristal cyan, magie violette et confirmation ambre.

Références :

- `join-screen-concept.png` pour l'accueil, le chargement et les réglages.
- `gameplay-hud-concept.png` pour le HUD, la file du compagnon et l'aperçu de construction.

## Tokens

- Fond verre : `rgba(6, 12, 28, .86)`; fond secondaire : `rgba(10, 20, 42, .72)`.
- Texte : `#f4f7ff`; texte atténué : `#aab8d0`.
- Cristal : `#42dcff`; magie : `#a875ff`; ambre : `#ffc96b`.
- Danger : `#ff5b69`; succès : `#59e6a6`.
- Bordure : `rgba(115, 203, 255, .28)`; rayon 8–14 px; ombre profonde bleue.
- Espacement : 4, 8, 12, 16, 24, 32, 48 px.
- Mouvement : 140 ms pour les contrôles, 240 ms pour les panneaux, aucun mouvement décoratif avec `prefers-reduced-motion`.

## Typographie et composants

- Titres : Georgia/Cambria pour la touche fantasy; interface : Segoe UI/Inter; données : Consolas.
- Bouton principal cyan avec filet intérieur; boutons secondaires en verre; danger rouge uniquement pour annuler.
- Champs avec label visible, focus cyan et erreurs sous le champ.
- Panneaux sans grille de cartes : un seul panneau d'accueil, un rail IA, des groupes HUD compacts.
- Icônes SVG simples, trait 1.75 px, coins légèrement arrondis; les emoji historiques sont remplacés dans les zones principales.

## Copie autorisée au premier écran

- `Voxel Foundry`
- `Façonnez un monde magique, ensemble.`
- `Pseudo`
- `Code d'accès`
- `Entrer dans la forge`
- `Monde en ligne · {n}/5 joueurs`
- `Connexion`, `Monde`, `Rendu`, `Cliquez pour jouer`

## États obligatoires

Accueil, validation, chargement progressif, prêt à jouer, pause, déconnexion, tutoriel, file IA vide/active/en attente, aperçu à confirmer et erreur de construction.
