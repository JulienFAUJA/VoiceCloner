# Recette locale de VoiceCloner v0.8.0b9

## Import et classement sur CPU du 28 décembre 2026

Sur le dialogue synthétique de 31,37 s, la médiane de six paires à quatre fils passe de **23,31 s à 12,75 s**. Les [mesures de la v0.8.0b9](docs/PERFORMANCE.md) couvrent la récupération HTTP locale, l’extraction, la détection des locuteurs, la transcription et le classement jusqu’à la réouverture de la bibliothèque. Le rapport détaille la parité avec la v0.6.0b7, la consommation de mémoire, les replis et les exclusions. Le réseau YouTube et les temps de décision humaine restent hors mesure.

La v0.7.0b8 a d’abord accéléré la préparation d’une référence de 72 extraits. Ce test distinct incluait le démarrage du processus isolé, l’assemblage, l’écriture, la réouverture, les crêtes et le WAV de préécoute. Les essais suivants ont ajouté les modèles de parole et le classement à partir d’un lien local. Les scénarios ci-dessous décrivent les recettes des versions antérieures.

## Historique de la version v0.6.0b7

Essais Windows du 26 décembre 2026. La première étape v0.1.0b1 a servi à valider le traitement audio. La version v0.2.0b2 ajoute l’interface CyberFlux autonome, les noms et images par version vocale, la modification et l’affichage du niveau sonore. Elle a rouvert la bibliothèque d’essai existante sans recréer les voix.

## Clonage et performances dans la version 0.6

- **Assemblage** — [Cases dans Personnes](docs/screenshots/checks.png). Sur trois WAV de 2, 1,5 et 12 secondes, seuls les premier et troisième ont été cochés. La ligne active était la deuxième. Les 14 secondes assemblées correspondent aux deux flux PCM attendus, dans l’ordre.
- **Écoute** — [Repères dans Voix](docs/screenshots/range.png). Sur le WAV de 14 secondes, déplacement des deux poignées à la souris, vérification des échantillons entre les bornes, fin de lecture Qt et réécoute du même passage. Les bornes transmises au clonage sont identiques. Une seconde minimum, toute la référence au maximum.
- **Référence longue** — Sur une voix de synthèse répétée, extraction à partir de 1,25 s. Les 480 000 échantillons des 20 s correspondent à la source. Deux blocs ont été analysés. Par rapport aux dix premières secondes seules, les deux vecteurs vocaux ont changé (similarités cosinus de 0,99918 pour T3 et 0,99825 pour S3Gen). À sélection égale, le chargement allégé a produit les mêmes vecteurs que le chargement complet. Ces mesures ne préjugent pas de la ressemblance perçue.
- **Échange** — Aller-retour .vcln de 1 126 291 octets. Empreinte du WAV de 20 s inchangée. À partir de la voix réimportée, synthèse française de 2,76 s et conversion de 3,36 s sur CUDA.
- **CUDA** — En ouvrant Voix sur une bibliothèque de test neuve, préchargement de 47,34 s, puis premier clonage de 20 s en 34,91 s. Dans la même fenêtre, deux clics sur Cloner la voix ont ensuite pris 0,53 s pour 10 s et 0,95 s pour 20 s. Le même processus de calcul a servi aux trois essais. Sa libération a été vérifiée. Le chargement initial et les temps de calcul dépendent du poste. Ces chiffres excluent téléchargement, extraction, tri et synthèse.
- **Extraction** — Dialogue de 18,325 s dans le processus privé en mode Auto, langue française et deux locuteurs. Détection sur CPU puis transcription Whisper sur CUDA. Neuf extraits et une zone de recouvrement en 16,80 s. Le texte peut contenir des erreurs. Un épisode complet n’a pas été chronométré.
- **Guides** — Les légendes bilingues suivent les 23 images retenues, de 001 à 018 puis de 021 à 025. Les captures 022 à 024 sont accompagnées des nouvelles commandes.

## Classement dans la version 0.5

- **Réussi** — [Validation de 3 extraits sur 8](docs/screenshots/partial.png) avec deux fiches de démonstration. Après clic, [deux WAV de la même personne sont sélectionnés](docs/screenshots/classified.png). Assemblage réel en PCM mono 24 kHz de 2,526 s. Après fermeture et réouverture, l’écoute reprend au quatrième extrait. Les cinq décisions restantes ne sont pas modifiées.
- **Réussi** — Réouverture d’une bibliothèque de test de l’ancien format, renommage du dossier, conservation de la référence et reprise d’un plan de copie. Changement de nom, homonymes, caractères interdits, réaffectation, validation finale, fichier source absent et préservation d’un dossier homonyme préexistant.
- **Réussi** — Import et réimport du fichier .vcln de démonstration dans une bibliothèque isolée. La référence est accessible dans le dossier portant le nom accentué de la fiche. La version 0.5 conservait le moteur de la version 0.4.

## Extraction dans la version 0.4

Le [formulaire français](docs/screenshots/0.png) et le [formulaire anglais](docs/screenshots/form-en.png) permettent de conserver de 1 à 100 % du début de la piste extraite. La coupe intervient sur la copie WAV après décodage de la plage et avant l’analyse. Elle peut tomber au milieu d’une phrase. Le passage final demande alors une vérification à l’écoute.

- **Réussi** — Refus du téléchargement, annulation, erreur sur une fausse vidéo, retour au formulaire, reprise et lecture du premier extrait avec Qt. Le [panneau central](docs/screenshots/progress.png) remplace le formulaire. Le [total à 100 %](docs/screenshots/complete.png) suit l’enregistrement effectif.
- **Réussi** — MP4 synthétique de 18,32475 s avec son AAC. À 100 %, huit extraits en 42,6 s. À 50 %, WAV de 9,162375 s, quatre extraits en 35,5 s. Les tâches concurrentes et le démarrage des modèles influent sur ces temps. Les résultats de transcription peuvent varier d’une exécution à l’autre.
- **Réussi** — Vidéo synthétique de 183,247 s servie sur une adresse de boucle locale. Redirection de l’URL uniquement dans le banc d’essai. yt-dlp a transféré 1 283 501 octets. FFmpeg a produit le WAV, la coupe à 10 % a gardé 18,324708 s, puis sherpa-onnx et Whisper ont analysé la partie conservée. Dix extraits lors de la dernière exécution. Le premier essai avait révélé un dépassement de la borne finale à la conversion de 24 à 16 kHz. La correction limite les horodatages à la durée du WAV. Empreinte de la source inchangée. Ce test local ne valide pas l’accès au service YouTube.

Chaque étape contribue à un total pondéré. Les mesures proviennent des octets téléchargés, du temps audio décodé, des blocs de détection, des passages reconnus et des fichiers écrits. Entre deux mesures éloignées, l’interface indique une estimation bornée. Le total ne prédit pas la durée restante.

Sur deux essais successifs du même MP4, le traitement a duré 71,5 s avec un fil de calcul et 43,6 s avec quatre. Lors d’une autre mesure de 69,1 s, environ 54 s ont servi à transcrire et à aligner les mots. L’analyse utilise désormais jusqu’à quatre fils CPU par défaut. Dans la version 0.4, la sélection CUDA concernait uniquement Chatterbox.

## Nouveautés vérifiées dans la version 0.3

- **Réussi** — Premier lancement avec [liste de langues](docs/screenshots/language.png), encart de création de fiche [en français](docs/screenshots/profile.png) et [en anglais](docs/screenshots/profile-en.png).
- **Réussi** — Sélection d’un MP4 de test, sélection d’un dossier avec espaces et accent, puis clic sur Extraire. Détection automatique sur le dialogue synthétique, huit WAV, une zone de chevauchement, manifeste CSV et ouverture de Classification avec lecture du premier extrait. Réouverture et validation vérifiées séparément sur un dossier externe.
- **Réussi** — Menu Fichier .vcln, import, changement de nom et d’image, export, réimport et réouverture sous CPU. Les empreintes de l’image et du passage sont identiques. La voix synthétique sans image occupait 388 195 octets. L’import en double retrouve la même version.
- **Réussi** — Import de cette voix dans une bibliothèque vide. Synthèse CUDA de 2,38 s et conversion de 3,34 s obtenues avec les paramètres transférés et les poids communs locaux, sans réentraînement ni nouvelle préparation de la voix.

## Captures de la fenêtre Qt

[Extraction](docs/screenshots/0.png) · [Personnes](docs/screenshots/checks.png) · [Classification](docs/screenshots/2.png) · [Voix](docs/screenshots/range.png) · [Modification](docs/screenshots/edit.png) · [Studio](docs/screenshots/4.png) · [Studio anglais](docs/screenshots/en.png)

![Voix et sélecteur d’image](docs/screenshots/range.png)

Les noms sont fictifs. Sans image personnelle, les initiales restent visibles. Les captures montrent les données des essais, dont un résultat rechargé pour la capture du Studio. Le Studio ne rouvre pas automatiquement les brouillons ou le dernier résultat.

## Essais automatisés

| État | Périmètre | Exécution |
|---|---|---|
| Réussi | test_passage et test_reference | Cases, assemblage, curseurs, réécoute bornée, contrôle des paramètres de clonage et partition des références longues. |
| Réussi | test_classification | Validation partielle, reprise, correction, migration des dossiers nommés, homonymes et source manquante. |
| Réussi | 9 tests de base | Bornes, chevauchements, mots, URL hors ligne, noms et ordre, reprise de copie interrompue, correction, restauration, doublons, refus d’écrasement, absence des modèles et consentement, segmentation du texte et isolation du worker. FFmpeg crée et décode réellement un média multipiste avec décalage. |
| Réussi | test_progress et test_destination | Calcul du total et de l’étape, mesures de transfert et estimations, modes local et en ligne, coupe à 25 % d’une plage et borne de rééchantillonnage. |
| Réussi | test_desktop | Refus, annulation immédiate, contrôle du processus et des deux flux, erreur, reprise à 50 %, vérification du WAV et écoute sans transcription. Lecture Qt de signaux PCM sur une sortie audio, attente de fin, double clic, fermeture et réouverture en anglais, sélection numérique. |
| Réussi | test_avatars | Sélecteur Qt réel en mode non natif avec deux fichiers temporaires issus des icônes standard. Chemin accentué, création, aperçu, nom, redémarrage de la fenêtre, remplacement, annulation, image illisible, retrait et suppression. Empreintes des originaux inchangées. Calcul vocal et lancement de la tâche simulés dans ce test. |
| Réussi | test_speakers | Analyse du dialogue par sherpa-onnx et Whisper locaux. Contrôle des deux locuteurs, bornes, textes, ordre, chevauchements exclus et source intacte. |
| Réussi | test_voice_switch | Deux références, conversions et synthèses A → B → A avec Chatterbox CUDA. Contrôle des passages, identifiants de provenance, WAV exportés et empreintes. L’écoute comparative complète ces assertions qui ne mesurent pas la ressemblance. |
| Réussi | test_destination et test_exchange | Déplacement du dossier de sortie hors de la bibliothèque, validation après réouverture, refus des entrées ZIP inconnues et contrôle du consentement. |

Les 29 scénarios couvrent le code de base, les formulaires Qt et les modèles. Lors des premiers essais, le partage d’un processus entre les bibliothèques natives de Qt, Whisper et Torch a provoqué une erreur cuDNN. Un autre essai a terminé ses assertions avec succès mais le processus a échoué à la fermeture. Le scénario de découpage passe maintenant par le worker réel et celui de Chatterbox par un autre processus. Les tests contrôlent leurs codes de sortie. Le contrôle statique Ruff et la compilation Python complètent ces essais.

## Parcours et écoute

| État | Essai | Constat |
|---|---|---|
| Réussi avec limites | Dialogue de 18,325 s conçu pour le test avec deux voix eSpeak NG françaises, pauses et recouvrement | 8 extraits sur le lot illustré, parfois 9 selon les passages de reconnaissance. Deux locuteurs anonymes. Zone 14,476 à 15,573 s exclue. JSON et CSV présents. Plusieurs coupes intelligibles à l’écoute, des bords restent à revoir. Whisper a notamment écrit « mon jour » pour « Bonjour ». |
| Réussi | Tri interactif | Création de deux fiches, écoute, clic, erreur volontaire, fermeture, reprise, correction, clavier, validation répétée. Assemblages mono PCM16 24 kHz d’environ 6,14 et 5,98 s sur le lot de tri. |
| Réussi | Deux voix persistantes | Création à partir des assemblages, redémarrage, même texte « À Noël, j’ai préparé du café. ». Sorties de 1,76 et 2,18 s. Timbres distincts à l’écoute. |
| Réussi avec limites | Conversion d’un troisième WAV expressif de 3,336 s | Deux rendus de 3,36 et 3,34 s. Rythme et pause perceptibles. Un bruit percussif a été entendu sur une autre prise. La conservation de la durée ne garantit pas la fidélité de la prosodie. |
| Réussi | Texte | « Oui ! » en 0,84 s, essai anglais en 1,28 s, 205 caractères français en deux parties pour 9,41 s. Contrôle à l’écoute. |
| Réussi | Export | Comparaison des empreintes SHA-256 des quatre fichiers de démonstration avec les JSON. PCM16 mono 24 kHz. Marquage Perth natif du moteur conservé. Détection indépendante du marqueur non vérifiée. |
| Échoué | Import YouTube en ligne | Sur la vidéo de test youtube-dl BaW_jenozKc, yt-dlp a signalé « This video is unavailable ». Aucune restriction contournée. L’essai des URL hors ligne ne valide pas le téléchargement. À refaire sur une vidéo disponible et autorisée. |
| Non vérifié | Micro physique et dialogue humain | Entrées audio détectées. Aucune captation privée réalisée. La voie de conversion a été essayée avec une prise WAV synthétique. Un essai avec deux personnes consentantes reste nécessaire. |

## Machines et temps mesurés

Windows x64, 64 Go de mémoire, 12 processeurs logiques, RTX 3060 de 12 Go déjà occupée en partie. Ces durées dépendent fortement de la charge, du chargement des poids et de la longueur du texte. Il s’agit d’observations sur ce poste, pas de minima matériels.

| Opération | CPU, premiers essais à quatre fils | NVIDIA CUDA, premiers essais |
|---|---:|---:|
| Préparer la référence | 510 s | 241 s |
| Synthétiser | 403 s | 79 s |
| Convertir | 293 s | 40 s |

Sur les essais CUDA suivants, les deux synthèses ont pris 61 et 57,5 s et les conversions 25 et 30,6 s. Pic d’allocation PyTorch relevé sur ces quatre rendus de 3 327 Mio, hors pilote et autres processus. Ces mesures antérieures utilisaient un seul fil CPU pour Chatterbox. La conversion ne fonctionne pas en temps réel.

## Autonomie et reproduction

**Réussi sur le même PC.** Copie du logiciel dans un autre dossier, installation CPU avec répertoire de runtime et cache neufs, Python 3.11.18 privé, PySide6 6.10.2, PyTorch 2.6.0, FFmpeg et FFprobe 9.1, Node 24.12.0. Contrôle des dépendances par uv. Environ 9,3 Go avec le cache d’installation, hors poids. Téléchargement et vérification des modèles de découpage (195 Mo) et de Chatterbox (3,21 Go) dans le stockage dédié. Relecture hors ligne, analyse locale, lancement depuis un autre répertoire, inspection de l’interpréteur, de ses chemins et du worker. Vérification des fichiers de code de la copie par empreinte. Les essais GPU utilisent l’environnement distinct PyTorch 2.6.0+cu124.

**Non vérifié sur machine vierge.** PATH réduit aux outils installés et à Windows pour les vérifications isolées. PYTHONPATH neutralisé, site utilisateur désactivé. Les autres projets du poste n’ont pas été déplacés ni désactivés et restent physiquement accessibles au système. Une VM propre, un deuxième pilote NVIDIA, les écrans à fort agrandissement et l’installation CUDA complète depuis zéro restent à qualifier.

Après installation, depuis la racine dans PowerShell, pour un stockage par défaut et la variante CPU, exécutez les commandes suivantes.

```powershell
.\VoiceCloner.cmd -Check
$runtime = Join-Path $env:LOCALAPPDATA 'VoiceCloner\Runtime'
$env:PATH = "$runtime\tools;$env:PATH"
$python = "$runtime\cpu\Scripts\python.exe"
& $python -s -X utf8 -m unittest discover -s tests -v
```

Le mode par défaut exécute 23 tests sans activation des essais interactifs et IA. Pour les quatre essais graphiques, définissez `VC_TEST_PLAYBACK=yes` avec une sortie disponible. Pour l’IA, installez les deux groupes de modèles et définissez `VC_TEST_AUTHORIZED=yes`. Indiquez les chemins absolus des WAV autorisés dans `VC_TEST_DIALOGUE` (deux voix françaises avec chevauchement), `VC_TEST_A`, `VC_TEST_B` (deux références claires différentes) et `VC_TEST_TAKE` (interprétation). Choisissez `VC_TEST_DEVICE=cpu` ou `cuda` avec l’interpréteur du répertoire cuda124. Relancez la commande unittest. Prévoyez plusieurs minutes, voire davantage sur CPU.

La distribution communautaire exclut les bibliothèques privées, les enregistrements, les archives vocales et les poids. Les portraits illustrés dans les captures du tutoriel sont exclus de la licence du logiciel. Voir [NOTICE.md](NOTICE.md).
