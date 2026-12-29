# Feuille de route — GAEA 3.0 - MCP

Mise à jour du 29 décembre 2026 · Référence locale Gaea 3.0.0.3000 Pro sous Windows
Portage Gaea 3.0 & évolutions v2.x : **Jérôme Le Gousse** ([JLG-WOCFR-DEV/GAEA-3.0-MCP](https://github.com/JLG-WOCFR-DEV/GAEA-3.0-MCP)) · Créateur original Gaea 2 : Thilothaman Viswesvaran

La priorité est de pouvoir refaire un terrain à partir d’un relevé réel, puis de retrouver la même échelle, les mêmes masques et les bons fichiers dans Blender ou Unreal. L’ordre des versions à venir est une proposition.

| Version | Objectif | État |
|---|---|---|
| 2.2.1 | Échelle physique en mètres | ✅ Livré |
| 2.3 | Imports reproductibles, manifeste, Bake, cache | ✅ Livré |
| **2.4** | **Retour visuel et mesures** | ✅ **Livré** |
| 2.5 | Fidélité au relevé, rivière, passerelle Blender | ✅ Livrée |
| 2.6 | Builds protégés de la veille, plantages de Gaea expliqués | ✅ Livrée |
| 2.7 | Contrôle de Mixer, couverture vérifiable, Unreal, canopée, alentours | Planifié |
| 2.8 | Ressemblance entre terrains, avec essai JEPA | Descripteurs classiques planifiés ; JEPA : No-Go |
| À fixer | Prises de vue, défauts du relevé, macros natives, nœuds restants | Selon le besoin |
| 3.0 | Pilotage de Gaea ouvert | Faisabilité à vérifier |

## 2.4.0 · Retour visuel et mesures ✅ Livré

L’assistant voit ce qu’il a construit et le mesure, sans ouvrir la fenêtre de Gaea et sans carte graphique.

- **Échelle réelle partout.** Ombrages et pentes utilisaient 5 000 × 2 500 m quel que soit le terrain. Ils lisent maintenant l’échelle du build (manifeste, sinon copie du terrain, sinon fiche du relevé), y compris pour une région. `images make_mask mode=slope` avait le même défaut et est corrigé. Si l’échelle est inconnue, le résultat le dit.
- **`preview render3d`** : vue en perspective aux vraies proportions, avec ombres portées. Caméra autour du terrain, ou posée dans le relief (`eye`, `target`).
- **`preview overlay`** : masques en couleurs sur le relief, avec surface couverte et recouvrements. Un masque trop faible est éclairci à l’image, jamais dans les chiffres.
- **`preview sheet`** : 3D, relief, couleur et masques dans une seule image.
- **`preview compare`** : avant, après et écart en mètres et en m³ ; planche de 3 à 8 builds pour un `sweep` ; `others=["input"]` compare le résultat au relevé d’origine.
- **`preview stats`** : percentiles, pixels bloqués à 0 et à 1, couverture à trois seuils, alertes sur les sorties constantes, vides ou trop faibles ; `output=all` passe tout le build en revue.

### Ce que ces outils ont montré sur la tuile du Verdon

Essais à 1 024 px, comparés au relevé (4 096 × 706 m).

| Graphe | Écart médian | 95 % du terrain sous | Écart maximal |
|---|---|---|---|
| Sans érosion | 0,26 m | 0,57 m | 0,71 m |
| `Erosion2`, Duration 1 | 0,74 m | 22,6 m | 105 m |
| `Erosion2`, Duration 3 | 2,7 m | 38,4 m | 196 m |
| `Erosion2`, Duration 6 | 4,7 m | 65,0 m | 310 m |

- Même au minimum, `Erosion2` comble le fond de la gorge et recule les falaises. Les valeurs sous 1 donnent les mêmes écarts que 1.
- Les dépôts d’érosion au milieu de la gorge coïncident avec l’interruption du masque d’eau.
- Le résultat de l’érosion dépend de la résolution : entre 1 024 et 4 096 px, le masque de falaises ne se recouvre qu’à 74 %. Un essai en petit ne valide pas un build final.

## 2.5.0 · Fidélité au relevé, rivière et passerelle Blender ✅ Livrée

Quatre points de la feuille de route sont faits. Mesures prises le 22 décembre 2026 sur la tuile du Verdon.

| Point | Critère | Mesure |
|---|---|---|
| `create from_dem` fidèle par défaut | 95 % du terrain à moins de 1 m, à 1 024 et 4 096 px | 0,55 m et 0,005 m |
| Déformation dans le manifeste et `jobs status` | Duration 6 signalé, sans érosion non signalé | 61 à 69 m, signalé ; 0,55 m, non signalé |
| Lit de rivière (`make_mask mode=river`) | continu d’un bord à l’autre, vérifié sur une référence indépendante | un seul tenant, 5,9 km, 47 m de chute ; 81 % du lit sans arbre dans le modèle de canopée IGN, contre 43 % pour la tuile |
| Passerelle `exports to_blender` | quatre coins, axe vertical, unités, origine, réouverture | hauteurs relues à 2 cm près à 4 096 px, coins exacts, altitude et Lambert-93 conservés |

### Ce que les photos du Point Sublime ont montré

Comparaison avec des photos géolocalisées de Wikimedia Commons, depuis le même belvédère.

- Un plan d’eau à une seule altitude noie la gorge : il faut un niveau qui suit le lit. C’est l’origine de `mode=river`.
- La forêt couvre plus de la moitié de la tuile. Les masques de Gaea ne la trouvent pas ; le modèle de canopée LiDAR HD de l’IGN la donne arbre par arbre.
- Sans le relief lointain, l’horizon est vide. Une grille plus grossière autour de la tuile suffit.
- Les strates sont inclinées et plissées, et l’ocre reste sous les surplombs.

## 2.6.0 · Veille du PC et plantages de Gaea ✅ Livrée

- **Origine.** 37 fenêtres « Gaea Diagnostics » ouvertes par un seul Gaea 3.0.0.3000. Les heures des rapports sont celles des mises en veille de Windows, à la seconde près. L’erreur est toujours la même : `WGL: Failed to make context current`. Le MCP n’y est pour rien, mais ses builds subissaient eux aussi la veille.
- **PC éveillé pendant un build**, et veille retirée du temps limite.
- **`gaea doctor`** signale le dernier plantage de la fenêtre de Gaea, sa cause connue et les fenêtres restées ouvertes.

## 2.7 · Contrôles, moteurs et données autour du relevé

Les points sont dans l’ordre de priorité. Les contrôles passent d’abord : une couleur peut être fausse sans erreur visible.

1. **Contrôler Mixer.** ✅ Contrôlé le 29 décembre 2026. Sur Swarm 3.0.0.3000, Mixer rend la couleur de base sans changement : environ 30 réglages, la couche 15 et l’exemple livré avec Gaea donnent 0 % de pixels modifiés. Seule exception : `ShowSimplified`, qui rend un gris uniforme. L’avertissement reste et propose un `Combine` par couche, dont le mélange suit le calcul attendu à 0,4 % près. Le graphe d’origine n’est pas modifié. `scripts/check_g3_mcp.py` refait la mesure à chaque version de Gaea. Reste à regarder : Mixer dans la fenêtre de Gaea.
2. **Rendre la couverture vérifiable.** Pour chaque entrée du catalogue, distinguer modèle disponible, écriture, relecture, build et effet mesuré. Point de départ : 170 modèles pour 176 entrées, 1 369 libellés reliés sur 1 389, 917 plages numériques. Qualifier les 20 libellés restants, y compris les commandes d’interface.
3. **Unreal.** Tester les tailles compatibles avec Landscape, le facteur vertical et la correspondance des couches. Vérifier l’import d’une tuile puis les raccords de deux tuiles dans un projet de test.
4. **Canopée.** Lire un modèle de hauteur de végétation, en tirer un masque de forêt et un fichier de points (position, hauteur). *Critère : couverture au-dessus de 2 m égale à celle du modèle à 2 points près.*
5. **Alentours.** Accepter une seconde grille plus grande et plus grossière dans `to_blender`, raccordée à la tuile. *Critère : écart médian au raccord sous 5 m.*

## 2.8 · Ressemblance entre terrains, avec essai JEPA 🧪 Expérimental

Le besoin : dire à quel point deux terrains se ressemblent quand leurs formes ne sont pas au même endroit. `preview compare` mesure un écart pixel à pixel. Il convient à un relevé et à sa reconstruction, pas à deux graines différentes.

JEPA est une piste pour y répondre, pas un objectif. L’étape A est utile sans lui. L’étape B ne démarre qu’après l’étape A et peut finir par un abandon.

### Cas d’usage

1. **Trier des variations.** Classer les 2 à 8 sorties de `build variations` ou `build sweep` selon leur ressemblance avec un terrain de référence. C’est le cas principal.
2. **Choisir un point de départ.** À partir d’un relevé, proposer 3 préréglages parmi les 10 livrés et ceux de l’utilisateur.

Hors périmètre du premier essai : croquis, photo aérienne et photo au sol. Ces images ne ressemblent pas à un ombrage de relief, et l’assistant sait déjà les regarder (`photo_checklist`). Les ajouter demande un jeu de test à part.

Le score trie, il ne valide pas. Il ne remplace ni les écarts en mètres, ni `preview sheet`, et ne lance aucun build seul.

### Étape A · Descripteurs classiques, sans nouvelle dépendance

- Calculer avec NumPy une empreinte par carte de hauteur : distribution des altitudes et des pentes, rugosité à plusieurs échelles, spectre de puissance, orientation des crêtes.
- Comparer à la même échelle physique et à la même résolution. Le résultat de l’érosion change avec la résolution.
- Garder SSIM et corrélation de gradient comme témoins seulement. Elles supposent des terrains superposés et seraient un adversaire trop faible pour des graines différentes.
- *Critère de livraison : sur le jeu de test, le bon préréglage est dans les 3 premiers pour au moins 8 références synthétiques sur 10.* Si le critère est atteint, le classement s’ajoute à `preview compare`, sans quatorzième outil.

### Étape B · Essai JEPA, hors du serveur

- Script isolé avec ses propres dépendances. `pyproject.toml`, `uv.lock` et `src/` ne changent pas.
- Modèles gelés, sans entraînement. Entrée : ombrages sous plusieurs azimuts, à la même échelle, pour que le soleil ne décide pas du score.

| Modèle | Rôle | Paramètres | Licence des poids |
|---|---|---|---|
| V-JEPA 2.1 ViT-B/16 | Candidat JEPA, prévu pour la vidéo | 80 M | À vérifier avant téléchargement |
| V-JEPA 2 ViT-L | Candidat de repli | 326 M | MIT |
| DINOv2 ViT-S/14 | Témoin neuronal qui n’est pas un JEPA | 22 M | Apache 2.0 |
| I-JEPA ViT-H/14 | Écarté | 631 M | CC BY-NC 4.0, usage commercial interdit |

Le témoin DINOv2 sépare deux questions : un réseau aide-t-il, et faut-il que ce soit un JEPA ?

### Jeu de test

- **20 références** : 10 rendus de préréglages, un par préréglage, avec des graines réservées, et 10 relevés réels variés.
- **60 candidats** : 10 préréglages × 6 builds, graines et réglages variés, tous à 1 024 px.
- **Vérité automatique** pour les 10 références synthétiques : le préréglage d’origine est connu.
- **Vérité humaine** pour les 20 références : classement à l’aveugle de 8 candidats, sans voir les scores. Cinq planches repassent une seconde fois pour mesurer la constance du juge.
- Les réglages des descripteurs se font sur d’autres terrains. Le jeu de test ne sert qu’une fois, avec des seuils fixés avant.

### Critères Go / No-Go

Go seulement si **toutes** les lignes sont vraies. Un résultat incertain vaut No-Go. Les seuils sont des propositions à figer avant l’essai.

| Mesure | Go |
|---|---|
| Accord avec le classement humain (tau de Kendall moyen) | Au moins 0,10 de plus que l’étape A |
| Solidité du gain (bootstrap apparié sur les 20 références) | Borne basse de l’intervalle à 95 % au-dessus de 0 |
| Bon préréglage dans les 3 premiers | Pas moins bon que l’étape A |
| JEPA face à DINOv2 | JEPA au moins aussi bon ; sinon, retenir DINOv2 ou rien |
| Coût sur la RTX 4080 | Moins de 2 s par terrain, modèle chargé ; moins de 4 Go de mémoire graphique |
| Poids à télécharger, version livrée (modèle et moteur d’exécution) | 500 Mo au maximum, et 0 Mo pour qui n’active pas l’option. L’essai lui-même peut dépasser cette limite |
| Licence | Code et poids utilisables dans un projet MIT, usage commercial compris |

Si le juge n’est pas d’accord avec lui-même (tau sous 0,6 sur les cinq planches répétées), le jeu ne permet pas de conclure : No-Go.

**Si No-Go** : consigner les chiffres ici, supprimer le script et garder l’étape A.

**Si Go** : processus séparé, lancé à la demande après les builds, jamais importé par le serveur. Installation et téléchargement des poids seulement sur demande. En son absence, `preview compare` utilise l’étape A et le dit. *Critère : démarrage du serveur et 13 outils inchangés, avec ou sans ce processus.*

### Résultat du premier essai (29 décembre 2026) : No-Go

100 terrains construits à 1 024 px : 80 candidats (10 préréglages × 8 valeurs d’un réglage) et 20 références, avec des graines différentes. Règles fixées avant le calcul des scores, modèles gelés.

| Méthode | Bon préréglage en premier | Dans les 3 premiers | Tri d’un réglage (tau de Kendall moyen) |
|---|---|---|---|
| Descripteurs classiques | 19 / 20 | 20 / 20 | 0,314 |
| V-JEPA 2 ViT-L | 19 / 20 | 20 / 20 | 0,307 |
| DINOv2-small | 19 / 20 | 20 / 20 | 0,286 |
| Corrélation de pixels (témoin) | 9 / 20 | 14 / 20 | 0,143 |

- V-JEPA ne gagne rien : −0,007 de tau, intervalle à 95 % de −0,19 à +0,18, pour un seuil de +0,10. Son fichier pèse aussi 1,3 Go, au-dessus de la limite de 500 Mo.
- L’étape A reste la bonne voie. Elle retrouve le préréglage sans nouvelle dépendance, mais trie encore mal les valeurs d’un réglage.
- Non testés : relevés réels, classement humain et V-JEPA 2.1. Le tri est jugé ici sur la valeur du réglage, pas sur l’avis d’une personne. À ne rouvrir que si un de ces points devient un vrai besoin.

### Ce que dit la référence

[keepsakes](https://github.com/gokayfem/keepsakes) reconstruit des objets à partir d’enregistrements acoustiques simulés. Son mini-JEPA complète des signaux manquants ; il ne compare pas des images. **La méthode classique y gagne** : erreur d’image moyenne de 0,364 % contre 0,388 % avec JEPA, et meilleure dans les six cas. On reprend sa façon de comparer, pas son modèle.

## Ensuite, selon le besoin

Ces points n’ont pas de version fixée et ne bloquent ni la 2.7 ni la 2.8.

1. **Prises de vue.** Placer une caméra à partir de coordonnées GPS et d’un azimut, pour comparer un rendu à une photo.
2. **Défauts du relevé.** Repérer les facettes de triangulation de l’IGN et proposer un lissage limité à ces zones par un masque.
3. **Macros.** Partir d’une archive native et d’un terrain de référence créés dans Gaea. Vérifier identifiant, version, dépendances et ports avant toute instanciation. D’ici là, conserver les fragments portables `.graph.json` et l’inspection des archives `.macro`.
4. **Nœuds restants.** Refaire les essais de `CutNoise`, `FileSequence`, `Pond` et `SpectralEmbedder` à chaque évolution du moteur. Traiter `Macro` et le marqueur `MacroName` séparément.

## 3.0 · Pilotage de Gaea ouvert, sous réserve de faisabilité

Voir [docs/v3_gui_feasibility.md](docs/v3_gui_feasibility.md) (inspection statique des binaires et du schéma `gaea://` ; essais en fenêtre ouverte à mener sur une scène jetable).

Commencer par inventorier les interfaces utilisables avec la licence installée. Tester sur une scène jetable la lecture du projet actif, la sélection, la caméra, le soleil puis la capture du viewport. Une commande doit pouvoir identifier le bon document, relire son résultat et préserver les modifications non enregistrées. Si une interface fiable manque, indiquer clairement que l’action reste manuelle. Garder le fonctionnement par fichiers et Swarm indépendant de cette exploration.

## Vérification de chaque livraison

- Exécuter localement `pwsh -File scripts/verify.ps1` puis, sur Windows avec Gaea, `uv run --locked python scripts/check_g3_mcp.py`.
- Regarder `preview sheet` et comparer au build précédent avec `preview compare` avant de livrer un terrain.
- Vérifier le lancement simultané depuis plusieurs clients et la mise à jour sous Windows avec un lanceur déjà ouvert. Privilégier un test en environnement isolé avant toute bascule.
- Conserver les tests synthétiques dans le dépôt. Garder les terrains, données géographiques et exports privés sur la machine de test.
- Documenter pour chaque anomalie le graphe, la version de Gaea, la taille du build, la mesure attendue et le résultat obtenu. Un build réussi peut produire une image inutilisable.

# Versions précédentes

## 2.3.0 · Imports reproductibles, manifeste JSON, Bake et cache ✅ Livré

- **Manifeste JSON reproductible (`build_manifest.json`, `jobs manifest`)** : écrit à côté de chaque build avec empreinte SHA-256 du terrain et des sorties, échelle en mètres, `base_altitude_m`, `source_relief_m` (conservé intact même après érosion), pas de quantification 16 bits, entrées importées (avec sidecar `.meta.json`), correspondance sortie → nœud/port et liste explicite `unknown_fields`. Contrat Z3 `reconstruct_altitude_m` vérifié par CrossHair.
- **Lecture GeoTIFF complète (`core/geo.py`, `images inspect_dem`, `create from_dem`)** : distingue dimensions raster, espacement d’échantillons et largeur physique en mètres ; lit géotransformation, projection (projetée vs géographique en degrés, EPSG, unités linéaires/angulaires) et `GDAL_NODATA` ; consigne chaque coupe, remplissage NoData et interpolation. N’applique `width_m` automatiquement que si la projection est linéaire/métrique et l’emprise non ambiguë.
- **État Bake et résolution (`core/bake.py`, `inspect bake_state`, `settings set_build bake_resolution=…`, `graph unbake`)** : lit les résolutions de build/Bake/Preview/HD, les options cache et les nœuds cuits/verrouillés ; vérifié sur Swarm 3.0.0.3000 (Swarm n’écrit pas dans `Data\Cache` et échoue en code 1 sur un nœud `Baked` sans `--IgnoreCache`, donc aucune commande de cuisson headless factice n’est exposée).
- **Nettoyage sécurisé du cache par projet (`core/cache.py`, `files cache_clean`)** : prévisualise (`dry_run=true` par défaut) et distingue terrains, entrées importées, sorties et cache régénérable ; refuse répertoires partagés/inconnus, liens symboliques/jonctions sortants et caches utilisés par un build actif ; exige une confirmation utilisateur avant suppression (`dry_run=false`).

## 2.2.1 · Échelle physique disponible ✅ Livré

- `settings set_scale` écrit la largeur et le dénivelé en mètres dans une nouvelle version du terrain. Le serveur calcule le rapport entre les deux. `settings list` relit ces valeurs et `inspect validate` signale un rapport incohérent.
- `create from_heightmap` et `create from_dem` acceptent ensemble `width_m` et `relief_m`. Dans `create from_spec`, les deux champs vont dans `spec`. Les préréglages sauvegardés conservent les dimensions. Une macro réinsérée hérite du terrain de destination.
- Essai local sur une même tuile LiDAR à 1 024 px. En ne changeant que l’échelle de 5 000 × 2 500 m à 4 096 × 705,86 m, la part du masque de falaises supérieure à 0,5 est passée de 42,592 % à 5,792 %. Chaque build a écrit les six fichiers attendus. Ce contrôle mesure la sensibilité de la pente à l’échelle. Il ne valide pas la classification géologique.
- Le serveur ne déduit pas l’altitude de base du dénivelé. Elle reste à conserver à part.
