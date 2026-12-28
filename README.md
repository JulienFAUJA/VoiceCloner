<p align="center">
  <img src="docs/voicecloner.svg" width="100%" alt="VoiceCloner — Studio vocal local pour Windows">
</p>

<p align="center">
  <strong>v0.8.0b9</strong>　·　<a href="#tutoriel-en-images">Tutoriel en images</a>　·　<a href="EN.md">English guide</a>　·　<a href="CONTRIBUTING.md">Contribuer</a>　·　<a href="RECETTE.md">Essais et performances</a>　·　<a href="NOTICE.md">Crédits et licences</a>
</p>

# VoiceCloner

Transformez un dialogue en extraits, écoutez chaque réplique et attribuez-la à la bonne personne. Avec son accord, créez une voix réutilisable pour lire un texte ou interpréter une nouvelle phrase à votre rythme.

**Le traitement audio et la génération se font sur votre PC.** Une fois les modèles installés, vous pouvez travailler hors ligne avec vos propres fichiers.

![Classement d’un dialogue avec deux fiches et écoute des extraits](docs/screenshots/2.png)

**[Télécharger VoiceCloner pour Windows](https://github.com/JulienFAUJA/VoiceCloner/releases/latest)**　·　[Signaler un problème](https://github.com/JulienFAUJA/VoiceCloner/issues)　·　[Licence MPL 2.0](LICENSE)

## Premier essai

1. Décompressez l’archive, ouvrez **VoiceCloner.cmd** et choisissez **Français** ou **English**. Laissez la console ouverte pendant la préparation.
2. Dans **Extraction**, choisissez une vidéo ou collez un lien YouTube autorisé. Sélectionnez le dossier de sortie et cliquez sur **Extraire**.
3. Dans **Classification**, créez une fiche par personne avec **+ Personne**. Un nom suffit. Après chaque écoute, cliquez sur le portrait ou appuyez sur son numéro. Dès le premier extrait attribué, cliquez sur **Valider 1 WAV**. Ce bouton indique le nombre de WAV classés et devient **Valider le lot** une fois le tri terminé.

### Essayer une partie d’un épisode

L’analyse des voix et des fins de phrases peut être longue. Dans **Part de l’audio à analyser**, saisissez une valeur de **1 à 100 %**. Sur un épisode de 50 minutes, **10 %** garde les 5 premières minutes. La valeur initiale de **100 %** conserve tout. Si vous avez choisi une plage dans les réglages, le pourcentage porte sur cette plage.

VoiceCloner télécharge la piste si nécessaire, extrait l’audio puis coupe la copie WAV avant l’analyse. Le fichier d’origine reste intact. Le pourcentage réduit le travail de l’IA. Il ne raccourcit ni le téléchargement ni le décodage initial.

![Suivi de l’extraction à 50 % de la durée du dialogue](docs/screenshots/progress.png)

La jauge rose suit l’étape en cours. La jauge bleue couvre le traitement complet, y compris le repérage des fins de phrases et l’enregistrement. La mention **Progression estimée** signale une attente entre deux mesures. **Annuler** ramène au formulaire. Après enregistrement, la lecture démarre dans **Classification**.

Vous avez déjà des extraits ? Allez directement dans **Classification → Importer un dossier WAV / MP3**.

| [Extraction](docs/screenshots/0.png) | [Création d’une fiche](docs/screenshots/profile.png) |
|:---:|:---:|
| ![Vidéo et dossier de sortie](docs/screenshots/0.png) | ![Fiche d’une personne](docs/screenshots/profile.png) |
| [Voix](docs/screenshots/range.png) | [Studio](docs/screenshots/4.png) |
| ![Bibliothèque et version vocale](docs/screenshots/range.png) | ![Texte et conversion audio](docs/screenshots/4.png) |

## Retrouver les WAV d’une personne

Vous pouvez valider en cours de tri. Les extraits sans décision restent en attente. **Personnes** s’ouvre sur la dernière personne choisie, avec ses WAV du lot déjà cochés. Pour une autre personne, choisissez sa fiche et cochez les extraits voulus, ou cliquez sur **Tout cocher**. Le compteur affiche combien de WAV seront assemblés. La ligne en surbrillance indique celui que vous écoutez.

| [Validation en cours de tri](docs/screenshots/partial.png) | [Extraits prêts à assembler](docs/screenshots/checks.png) |
|:---:|:---:|
| ![Trois extraits attribués, cinq en attente](docs/screenshots/partial.png) | ![WAV cochés pour la même personne](docs/screenshots/checks.png) |

**Dossier WAV** ouvre directement `People/Élodie/WAV` pour une fiche nommée Élodie. Les anciens dossiers sont renommés au démarrage. Deux personnes de même nom conservent des dossiers distincts, par exemple `Élodie` et `Élodie (2)`. Les caractères incompatibles avec Windows sont remplacés. Pour poursuivre le tri, revenez dans **Classification**.

## Votre première voix

Dans **Personnes**, cliquez sur **Assembler la sélection en WAV**, puis **Créer une voix**. Si vous modifiez les cases, relancez l’assemblage pour actualiser la référence.

Dans **04 Voix**, la sélection couvre au départ tout le WAV. Cliquez sur **Écouter tout**. Déplacez le repère bleu pour le début, le rose pour la fin ou faites glisser la zone centrale pour décaler les deux ensemble. Les flèches du clavier permettent un réglage fin sur le repère actif. **Réécouter la sélection** lit uniquement la zone délimitée. Confirmez votre autorisation puis cliquez sur **Cloner la voix** pour ouvrir **Studio**.

Gardez au moins une seconde d’une seule voix claire. Vous pouvez utiliser le WAV entier. Au-delà de dix secondes, VoiceCloner analyse le passage par blocs et combine les caractéristiques vocales des blocs audibles. Les paramètres acoustiques et les jetons proviennent d’un seul bloc. Ajouter du bruit, de la musique ou d’autres voix peut dégrader le résultat. Plus le passage est long, plus le calcul prend de temps et plus le fichier partagé est volumineux.

- **Texte** — écrivez une phrase ou ouvrez un TXT en français ou en anglais.
- **Interprétation** — choisissez une entrée micro ou importez un WAV pour transmettre le rythme et les pauses.
- **Résultat** — écoutez puis exportez le WAV avec son JSON de provenance. Indiquez qu’il s’agit d’un son synthétique.

## Tutoriel en images

Les captures illustrent plusieurs versions de VoiceCloner. Le lien YouTube est un exemple fictif. Les légendes indiquent les commandes actuelles. Cliquez sur une image pour l’agrandir.

### Extraire les voix

[![Adresse de la vidéo](docs/tutorial/VoiceCloner_001.png)](docs/tutorial/VoiceCloner_001.png)

**001 · Adresse de la vidéo**  
Copiez l’adresse de la vidéo YouTube que vous êtes autorisé à utiliser. Pour un fichier local, passez à la capture 002.

[![Onglet Extraction](docs/tutorial/VoiceCloner_002.jpg)](docs/tutorial/VoiceCloner_002.jpg)

**002 · Onglet Extraction**  
Ouvrez **01 Extraction** dans VoiceCloner.

[![Choix de la vidéo](docs/tutorial/VoiceCloner_003.png)](docs/tutorial/VoiceCloner_003.png)

**003 · Choix de la vidéo**  
Collez le lien dans **Vidéo** ou cliquez sur **Choisir une vidéo…** pour ouvrir un fichier de votre ordinateur.

[![Part de l’audio à analyser](docs/tutorial/VoiceCloner_004.jpg)](docs/tutorial/VoiceCloner_004.jpg)

**004 · Part de l’audio à analyser**  
Pour un premier essai, réduisez le pourcentage. À **50 %**, VoiceCloner analyse la première moitié de la piste après extraction.

[![Dossier de sortie](docs/tutorial/VoiceCloner_005.png)](docs/tutorial/VoiceCloner_005.png)

**005 · Dossier de sortie**  
Cliquez sur **Parcourir…** et choisissez où conserver les extraits. VoiceCloner créera un sous-dossier pour ce lot.

[![Lancement de l’extraction](docs/tutorial/VoiceCloner_006.jpg)](docs/tutorial/VoiceCloner_006.jpg)

**006 · Lancement de l’extraction**  
Cliquez sur **Extraire**. Si les modèles d’analyse manquent, acceptez leur installation pour poursuivre.

[![Autorisation de téléchargement](docs/tutorial/VoiceCloner_007.jpg)](docs/tutorial/VoiceCloner_007.jpg)

**007 · Autorisation de téléchargement**  
Pour une vidéo YouTube, cliquez sur **Oui** uniquement si vous avez l’autorisation de la télécharger.

[![Suivi du téléchargement](docs/tutorial/VoiceCloner_008.jpg)](docs/tutorial/VoiceCloner_008.jpg)

**008 · Suivi du téléchargement**  
La jauge rose suit l’étape en cours, la bleue indique le total. Après l’extraction audio, VoiceCloner détecte les locuteurs, repère les fins de phrases et enregistre les WAV.

### Créer les fiches

[![Onglet Personnes](docs/tutorial/VoiceCloner_009.jpg)](docs/tutorial/VoiceCloner_009.jpg)

**009 · Onglet Personnes**  
Ouvrez **02 Personnes** pour préparer les fiches des personnes que vous voulez reconnaître pendant l’écoute.

[![Bouton Créer une fiche](docs/tutorial/VoiceCloner_010.jpg)](docs/tutorial/VoiceCloner_010.jpg)

**010 · Bouton Créer une fiche**  
Cliquez sur **+ Créer une fiche**. Chaque fiche regroupe les extraits d’une seule personne.

[![Nom, avatar et référence](docs/tutorial/VoiceCloner_011.jpg)](docs/tutorial/VoiceCloner_011.jpg)

**011 · Nom, avatar et référence**  
Saisissez un nom puis cliquez sur **Enregistrer**. L’image et le WAV sont facultatifs. Vous pourrez assembler la référence après le tri.

### Classer les extraits

[![Onglet Classification](docs/tutorial/VoiceCloner_012.jpg)](docs/tutorial/VoiceCloner_012.jpg)

**012 · Onglet Classification**  
Ouvrez **03 Classification** pour écouter les extraits et les attribuer aux fiches.

[![Liste des extraits](docs/tutorial/VoiceCloner_013.png)](docs/tutorial/VoiceCloner_013.png)

**013 · Liste des extraits**  
Sélectionnez le lot dans la liste du haut. La ligne surlignée indique l’extrait en cours et sa durée. Ce lot de démonstration contient **8 extraits**.

[![Commandes de classement](docs/tutorial/VoiceCloner_014.jpg)](docs/tutorial/VoiceCloner_014.jpg)

**014 · Commandes de classement**  
Utilisez **+ Personne** pour ajouter une fiche oubliée ou **Voix actives** pour choisir les portraits à afficher.

[![Choix des voix actives](docs/tutorial/VoiceCloner_015.jpg)](docs/tutorial/VoiceCloner_015.jpg)

**015 · Choix des voix actives**  
Cochez les personnes présentes dans le dialogue puis validez avec **OK**. Vous pourrez modifier cette liste pendant le tri.

[![Attribution par portrait](docs/tutorial/VoiceCloner_016.jpg)](docs/tutorial/VoiceCloner_016.jpg)

**016 · Attribution par portrait**  
Écoutez l’extrait jusqu’au bout, puis cliquez sur le portrait ou tapez son numéro. En cas de doute, utilisez **Réécouter**. Pour un passage inutilisable, choisissez **Écarter**.

[![Vérification du classement](docs/tutorial/VoiceCloner_017.jpg)](docs/tutorial/VoiceCloner_017.jpg)

**017 · Vérification du classement**  
Sur ce second lot, vérifiez les noms à côté des extraits. Pour corriger une attribution, cliquez sur la ligne, réécoutez-la puis choisissez le bon portrait.

[![Durée cumulée par personne](docs/tutorial/VoiceCloner_018.jpg)](docs/tutorial/VoiceCloner_018.jpg)

**018 · Durée cumulée par personne**  
Sous chaque nom, consultez le nombre d’extraits et leur durée totale. Ici, Nicky cumule **20 extraits pour 55 secondes**.

### Assembler et cloner

[![Validation du lot](docs/tutorial/VoiceCloner_021.jpg)](docs/tutorial/VoiceCloner_021.jpg)

**021 · Validation du lot**  
Cliquez sur **Valider le lot**. Si le tri est en cours, le bouton indique le nombre de WAV déjà attribués. Vous pouvez les enregistrer maintenant et reprendre le reste plus tard.

[![Extraits validés dans la bibliothèque](docs/tutorial/VoiceCloner_022.jpg)](docs/tutorial/VoiceCloner_022.jpg)

**022 · Extraits validés dans la bibliothèque**  
Dans **Personnes**, écoutez les extraits de la fiche. Dans la [version actuelle](docs/screenshots/checks.png), cochez ceux à garder, cliquez sur **Assembler la sélection en WAV**, puis sur **Créer une voix**.

[![Création d’une version vocale](docs/tutorial/VoiceCloner_023.jpg)](docs/tutorial/VoiceCloner_023.jpg)

**023 · Création d’une version vocale**  
Dans **04 Voix**, vérifiez la fiche et écoutez le WAV. Les [deux repères actuels](docs/screenshots/range.png) remplacent les champs de durée visibles ici. Isolez une seule voix et réécoutez la sélection. Vous pouvez dépasser dix secondes.

[![Confirmation et clonage](docs/tutorial/VoiceCloner_024.jpg)](docs/tutorial/VoiceCloner_024.jpg)

**024 · Confirmation et clonage**  
Si vous avez l’autorisation d’utiliser cette voix, cochez la case et cliquez sur **Cloner la voix**. Ce bouton remplace **Créer et ouvrir le Studio**. Le Studio s’ouvre sur la nouvelle voix.

### Faire parler la voix

[![Synthèse d’une première phrase](docs/tutorial/VoiceCloner_025.jpg)](docs/tutorial/VoiceCloner_025.jpg)

**025 · Synthèse d’une première phrase**  
Dans **05 Studio**, vérifiez la voix, choisissez la langue et saisissez une courte phrase. Cliquez sur **Synthétiser**, écoutez le résultat, puis utilisez **Exporter WAV** pour le conserver.

## Partager une voix · `.vcln`

| Vous voulez… | Dans **Voix → Fichier .vcln** |
|---|---|
| Partager une version | Sélectionnez-la, choisissez **Exporter la voix…** et donnez un nom au fichier, par exemple `nicky.vcln`. |
| Utiliser une voix reçue | Choisissez **Importer une voix…**, ouvrez le fichier et confirmez votre autorisation. La voix apparaît dans le Studio. |

Le paquet contient le nom, l’avatar éventuel, le passage WAV utilisé et les paramètres vocaux Chatterbox. Le moteur commun est installé une seule fois chez chaque utilisateur. [Spécification du format](docs/VCLN.md)

> [!IMPORTANT]
> Ces fichiers permettent de reproduire une voix et contiennent un enregistrement et éventuellement une image. N’échangez que des fichiers autorisés avec des personnes de confiance. Ne joignez jamais de voix privée à une demande d’aide.

## Installation et modèles

| Composant | Quand en avez-vous besoin ? |
|---|---|
| **VoiceCloner.cmd** | Installe automatiquement Python 3.11.18 x64, les paquets verrouillés, FFmpeg, FFprobe et Node. Le premier lancement utilise Internet. |
| **VoiceCloner-CUDA.cmd** | Variante accélérée pour NVIDIA avec pilote compatible CUDA 12.4. **Auto** utilise NVIDIA si disponible. Vous pouvez imposer **CPU** dans **Réglages**. |
| **Découpage précis** · 195 Mo | L’application demande votre accord à la première extraction. Pour vérifier ou reprendre le téléchargement, ouvrez **Réglages**. |
| **Chatterbox** · 3,21 Go | Installation dans **Voix** pour créer ou utiliser une voix. Le tri et l’assemblage fonctionnent sans ce modèle. |

Dans la variante NVIDIA, **Auto** utilise CUDA pour Chatterbox et tente d’accélérer la transcription Whisper. La détection des locuteurs reste sur CPU. Le panneau d’extraction affiche le périphérique utilisé pendant la transcription.

Chatterbox commence à se charger en arrière-plan à l’ouverture de **Voix** avec une référence ou du **Studio** avec une voix. Le premier calcul peut encore prendre du temps. Le moteur reste disponible entre les demandes et libère sa mémoire au bout de cinq minutes d’inactivité. La première synthèse charge aussi le modèle de texte.

Windows 10/11 x64, disque local NTFS, sortie audio et bibliothèques Visual C++ x64 recommandés. Prévoyez environ 16 Go libres pour la variante CPU avec ses caches et les deux groupes de modèles, davantage pour les médias et CUDA.

> [!NOTE]
> La génération peut prendre plusieurs minutes sur CPU. Les locuteurs estimés et les transcriptions demandent une vérification humaine. Les voix simultanées ne sont pas séparées. Le test de téléchargement YouTube a échoué sur une vidéo indisponible. [Résultats de la recette](RECETTE.md)

<details>
<summary><strong>Reprendre, corriger et régler le découpage</strong></summary>

Chaque extraction crée un sous-dossier `Phrases-…` dans le dossier choisi. Gardez-le en place pour reprendre votre travail. Sélectionnez le lot dans **Classification**. Les décisions sont enregistrées au fur et à mesure. Utilisez **Retour**, **Écarter** ou **Restaurer**, puis validez à nouveau. Une validation interrompue peut être reprise. Retrouvez les copies dans **Personnes → Dossier WAV**.

Le mode automatique utilise la première piste. Pour une vidéo locale, vous pouvez modifier la piste après analyse, le début, la durée, la langue et le nombre de locuteurs dans **Réglages**. Une durée nulle signifie « jusqu’à la fin ». Le mode de découpage aux silences utilise −35 dB et 0,6 s.

</details>

<details>
<summary><strong>Gérer les avatars et les données locales</strong></summary>

Dans **Voix → Créer une version**, sélectionnez une personne. Saisissez un nom de voix si vous en voulez un, puis cliquez sur **Choisir une image…**. Le sélecteur ouvre vos dossiers. L’aperçu permet de vérifier le cadrage avant la création. Utilisez un fichier PNG, JPEG, BMP ou WebP de 32 Mo et 32 mégapixels maximum.

Dans **Voix enregistrées**, sélectionnez la version voulue, puis **Modifier la voix…**. Choisissez, remplacez ou retirez l’image et cliquez sur **Enregistrer**. **Annuler** laisse la version intacte. [Voir le formulaire](docs/screenshots/edit.png)

Chaque version peut avoir une image différente, visible aussi dans **Studio**. L’application copie elle-même le fichier dans la bibliothèque. Vous pouvez déplacer l’original après l’enregistrement. Retirer l’image rétablit le portrait de la fiche ou ses initiales. Le portrait utilisé pour le tri se règle dans **Personnes → Modifier**. Les modifications du nom ou de l’avatar ne nécessitent aucun calcul vocal.

## Données locales

Le bouton **Réglages → Mes données** ouvre `%LOCALAPPDATA%\VoiceCloner` par défaut. Définissez les variables d’environnement avant de lancer l’application pour changer ces emplacements.

| Variable | Rôle |
|---|---|
| VC_HOME | Bibliothèque, réglages, caches et temporaires |
| VC_MODELS | Dossier parent des sous-dossiers speech et chatter |
| VC_RUNTIME | Python, outils, environnements et cache de paquets privés |
| VC_THREADS | Nombre de fils de calcul par moteur, de 1 à 12. Par défaut, jusqu’à 4 sur CPU et 1 pour piloter Chatterbox sur CUDA |
| VC_NATIVE_AUDIO | `0` désactive la DLL de préparation audio |
| VC_NATIVE_SPEECH | `0` rétablit la diarisation Sherpa et la transcription séquentielle sans chargement anticipé |
| CT2_CPU_ALLOCATOR_CACHE_MB | `0` limite la mémoire conservée par le moteur de transcription CPU entre deux calculs |

Les deux [DLL pour Windows x64](CONTRIBUTING.md#accélération-audio-facultative) sont fournies avec leurs sources. VoiceCloner les utilise automatiquement pour les entrées compatibles. La première accélère le traitement des WAV, les silences, le rééchantillonnage et les crêtes. La seconde répartit la détection des locuteurs sur le processeur pour les extraits de plus de 10 secondes et jusqu’à 10 minutes, avec un à quatre fils.

En mode **Phrases et locuteurs** sur CPU, VoiceCloner peut préparer les modèles locaux pendant la récupération d’une vidéo et transcrire jusqu’à quatre tours de parole à la fois. Les extraits restent dans leur ordre d’origine. Ce mode utilise davantage de mémoire. Pour revenir au traitement séquentiel avec FFmpeg, définissez `VC_NATIVE_SPEECH=0` et `VC_NATIVE_AUDIO=0` avant le lancement. Une DLL absente ou incompatible déclenche automatiquement le repli de l’étape concernée. Consultez les [temps et pics de mémoire sur dialogue synthétique](docs/PERFORMANCE.md).

Pour migrer vos projets, fermez l’application et sauvegardez ensemble `library.sqlite`, `Phrases-*`, `People`, `Voices` et `Studio`. Conservez les dossiers de sortie externes à leur emplacement sur ce poste. Sur un autre PC, utilisez les fichiers .vcln pour les voix et réimportez les extraits pour un nouveau tri. Les décisions d’un lot externe restent liées à son chemin sur le PC d’origine. Le manifeste JSON et le CSV UTF-8 sont produits lors de l’import et actualisés à la validation. Les décisions intermédiaires résident dans SQLite. Les champs inconnus restent vides. Les temps source sont en microsecondes, les durées et chevauchements en secondes. Une extraction conserve dans Source le WAV décodé de la plage choisie.

Un changement de voix relance un calcul privé. Le délai maximal est de deux heures par tâche. Les données restent sur le poste, sans chiffrement applicatif. **Annuler** interrompt le processus de calcul et ses enfants. Un arrêt brutal peut laisser des fichiers temporaires. Ne partagez jamais votre bibliothèque ou ses archives comme partie du code. Pour l’installation et la vérification hors ligne, voir [RECETTE.md](RECETTE.md).


</details>

## Participer au projet

Les tests de découpage, les traductions et les retours sur le parcours clavier sont particulièrement utiles. Consultez le [guide de contribution](CONTRIBUTING.md) pour reproduire un problème sans partager de données personnelles.

**© 2026 JulienFAUJA** et les contributeurs de VoiceCloner. Le code est sous [Mozilla Public License 2.0](LICENSE). Vous pouvez l’utiliser, le modifier et le redistribuer, y compris commercialement. Si vous redistribuez des fichiers couverts modifiés, rendez leur code source disponible sous MPL 2.0 et conservez les mentions existantes. Chaque auteur conserve ses droits sur ses contributions.

Les portraits, les polices et les modèles ont leurs propres conditions. Les [origines du code et des modèles](NOTICE.md) et les [dépendances Python](LIBRARIES.md) sont inventoriées séparément.
