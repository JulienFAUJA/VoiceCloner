# Import et classement sur CPU · v0.8.0b9

Le 28 décembre 2026, la médiane de six comparaisons est passée de **23,31 s à 12,75 s** entre la [v0.6.0b7](https://github.com/JulienFAUJA/VoiceCloner/commit/98b876a523f8362a0db3bca1c8341033fb368eef) et la v0.8.0b9. Cela représente **1,83×** sur le parcours complet, soit 45,3 % de temps en moins. La médiane des pics de mémoire du processus d’import augmente de **345 à 716 Mio**. Ce test local ne mesure ni le réseau YouTube, ni une vitesse de clonage ou d’entraînement.

## Ce que couvre le chronomètre

Le test copie en mémoire un lien vers un serveur HTTP sur `127.0.0.1`, crée deux profils puis lance un processus d’import. Le [banc d’essai](../tools/speech_trial.py) redirige uniquement le transport vers le WebM synthétique. Chaque essai exécute yt-dlp, FFprobe, FFmpeg, le rééchantillonnage, le contrôle des modèles, la diarisation Pyannote et TitaNet, la transcription et l’alignement Whisper base int8, la découpe et l’écriture. Il lit le PCM de chaque extrait, affecte les huit extraits aux deux profils, valide le lot dans un second processus et rouvre la bibliothèque SQLite. Le chronomètre s’arrête après cette réouverture.

Les deux versions reçoivent exactement la même vidéo de 31,37 s, créée hors chronomètre avec les voix Flite `rms` et `slt`. Les deux requêtes HTTP de 393 362 octets par essai sont contrôlées. La piste 0 est analysée intégralement, avec deux locuteurs, la langue anglaise et la même recherche à trois hypothèses. Chaque essai utilise de nouveaux processus, de nouveaux modèles en mémoire et une bibliothèque vide. Les caches de fichiers de Windows restent actifs. Aucune inférence n’est reprise d’un passage précédent. Le temps de décision humaine est exclu.

## Durées en secondes avec VC_THREADS=4

A désigne la v0.6.0b7, B la v0.8.0b9. Le gain divise la médiane de A par celle de B. Tous les essais sont conservés.

| Paire | Ordre | A | B |
|---|---|---:|---:|
| 1 | AB | 24,966899 | 12,325243 |
| 2 | BA | 23,196882 | 12,907914 |
| 3 | AB | 23,085336 | 12,839193 |
| 4 | BA | 23,422155 | 12,903549 |
| 5 | AB | 23,868781 | 12,667201 |
| 6 | BA | 21,615652 | 12,178913 |
| **Médiane** | | **23,309519** | **12,753197** |

| Étape du parcours ou compteur du processus d’import, en médiane | A | B |
|---|---:|---:|
| Récupération HTTP locale avec yt-dlp | 1,184 s | 1,350 s |
| Sonde FFprobe | 0,063 s | 0,060 s |
| Extraction FFmpeg | 0,148 s | 0,158 s |
| Préparation entre décodage et vérification | 0,289 s | 0,028 s |
| Attente au contrôle des modèles | 0,152 s | 0,091 s |
| Diarisation | 4,685 s | 2,167 s |
| Transcription et alignement | 14,890 s | 7,781 s |
| Écriture du lot jusqu’à la fin du traitement | 0,085 s | 0,025 s |
| Affectation des extraits | 0,071 s | 0,122 s |
| Validation et réouverture | 0,537 s | 0,331 s |
| Temps CPU cumulé du processus | 60,750 s | 36,773 s |
| Pic de mémoire résidente | 344,9 Mio | 716,1 Mio |
| Lectures comptabilisées par Windows | 412,3 Mio | 412,8 Mio |
| Écritures comptabilisées par Windows | 1,16 Mio | 1,16 Mio |

Le chargement anticipé des modèles se recouvre avec la récupération et l’extraction. Seule l’attente restante apparaît dans la mesure de vérification. Les médianes de ces étapes ne s’additionnent pas pour calculer le total. Les compteurs de fichiers incluent les caches du système. La température GPU maximale relevée sur 457 échantillons est de 47,22 °C. Le banc masque CUDA, surveille le GPU toutes les 500 ms et interrompt les processus d’essai à 80 °C.

## Réglages habituels

Sans variable `VC_THREADS`, le moteur de parole de ce processeur utilise quatre fils et les opérations BLAS conservent le réglage par défaut de l’application. La médiane de quatre paires supplémentaires passe de **23,46 s à 12,72 s** (1,84×). Les pics médians sont de 344,7 et 716,0 Mio.

| Paire | Ordre | A en s | B en s |
|---|---|---:|---:|
| 1 | AB | 23,491785 | 12,315228 |
| 2 | BA | 23,420383 | 12,593640 |
| 3 | AB | 23,256496 | 13,040153 |
| 4 | BA | 24,148002 | 12,848887 |

Les deux séries restent séparées. La taille du groupe de fils BLAS influe sur des alignements internes de Whisper. Chaque comparaison conserve les mêmes réglages de part et d’autre.

## Parité et limites

- Pour chaque paire, les échantillons d’entrée à 16 kHz, les huit tours de parole, les chevauchements exclus, les textes, les bornes en microsecondes, les indicateurs de révision, les WAV et les affectations concordent. Les 82 mots, avec leurs deux bornes et leur probabilité, sont identiques au témoin de chaque série. La validation contrôle aussi les copies publiées, le manifeste JSON, le CSV et la réouverture de la base.
- L’équivalence porte sur la sortie de référence. Les deux versions transcrivent par exemple « maps » par « meps ». Ces essais ne mesurent pas la précision linguistique sur toutes les voix.
- Les contrôles de diarisation sur douze variantes du même dialogue couvrent les coupes, les pas exacts, des silences ajoutés, un mélange superposé, une séquence allongée et les nombres de locuteurs automatique, un, deux et trois. Les tours à l’échantillon près, les exclusions et les événements de progression concordent. Les deux extraits de dix secondes ou moins utilisent le repli Sherpa.
- Le chemin natif de diarisation accepte les extraits de plus de dix secondes et jusqu’à dix minutes, au plus quatre fils et la version de Sherpa vérifiée. Le repli de chaque DLL fonctionne indépendamment. Retirer les deux DLL conserve la transcription parallèle sur CPU. Pour désactiver aussi le chargement anticipé et les décodeurs parallèles, utilisez `VC_NATIVE_SPEECH=0`. La préparation par FFmpeg se rétablit avec `VC_NATIVE_AUDIO=0`. Chaque scénario de repli a été rejoué sur le parcours complet.
- Un essai antérieur de la v0.7.0b8 sur la préparation de 72 WAV synthétiques donnait 6,545 s contre 0,479 s (13,65×). Il couvrait l’assemblage, l’enregistrement de la référence, la réouverture, les crêtes et la préécoute, sans inférence. Sur le dialogue complet, le prototype avait ensuite donné 26,303 s contre 15,052 s (1,75×). Les chiffres ci-dessus proviennent des nouveaux essais de la v0.8.0b9.

## Reproduire la comparaison

Les essais utilisent Windows 10 x64 (19045), un Ryzen 5 2600 à six cœurs et l’environnement Python 3.11.18 isolé du lanceur. Le [fichier de dépendances](../requirements.txt) fixe notamment NumPy 1.26.4, PyAV 18.1.1, sherpa-onnx 2.0.3, faster-whisper 1.2.1, CTranslate2 4.9.5 et yt-dlp 2026.11.23. Les essais de parole utilisent le processeur. Les mesures ont été réalisées dans l’environnement qui contient Torch 2.6.0+cu124, avec CUDA masqué. Le processus d’import n’a chargé ni Torch ni le module Python onnxruntime. La DLL utilise le moteur ONNX Runtime 1.28.2 fourni par Sherpa.

Le [script de comparaison](../tools/benchmark_speech.py) nécessite Windows x64, `nvidia-smi` pour la surveillance thermique, les modèles de parole déjà installés localement et les outils du lanceur, dont FFmpeg 9.1 et Node.js. La génération du WebM utilise séparément FFmpeg 8.0.1 full avec le filtre Flite. Préparez le terminal selon le [guide de contribution](../CONTRIBUTING.md) et définissez `$flite` avec le chemin absolu de cet exécutable. Pour une bibliothèque personnalisée, adaptez `VC_MODELS` à l’emplacement des modèles locaux.

```powershell
$essai = Join-Path $env:TEMP ([guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $essai | Out-Null
git archive --format=zip --output="$essai/b7.zip" 98b876a523f8362a0db3bca1c8341033fb368eef
Expand-Archive -LiteralPath "$essai/b7.zip" -DestinationPath "$essai/b7"
$env:VC_MODELS = Join-Path $env:LOCALAPPDATA 'VoiceCloner/models'
$env:CUDA_VISIBLE_DEVICES = '-1'
$env:VC_THREADS = '4'
& $python -B -I -X utf8 tools/benchmark_speech.py --baseline "$essai/b7" --ffmpeg-flite $flite --output "$essai/four.jsonl" --runs 6
$env:VC_THREADS = $null
& $python -B -I -X utf8 tools/benchmark_speech.py --baseline "$essai/b7" --ffmpeg-flite $flite --output "$essai/default.jsonl" --runs 4
```

Le script refuse de remplacer un journal existant et inscrit chaque mesure avant la comparaison. Les fichiers contiennent uniquement des sorties d’essai synthétiques et les compteurs d’exécution. Une différence de sortie ou un repli imprévu interrompt la qualification. Le [banc de préparation audio](../tools/compare_native.py) permet de reproduire séparément l’essai sur 72 WAV.

### Empreintes SHA-256

| Élément | Empreinte |
|---|---|
| WebM synthétique | `437e593b5dd57298f7b0523ad5c05e866c10b2c7b4a79d53e42becff04c759c2` |
| Catalogue de modèles | `6c7144b74330e3eefa637a53271c60d4e93e97e66bc97da9c65f8e7c6ca39d80` |
| Version et sources Python de l’application A | `306f32ecb631347ab1ec95f986235b6b1fb759c28f48cd311a4e58ad886a556a` |
| Version et sources Python de l’application B | `843f1e988df8936018eb38f8fde6e484360a9ea5c5affb85fb83706ca67211d7` |
| Sorties normalisées des deux séries | `16b9686b89984bed7e2f61ddbbd7da17fd197d33e4734e083ff6c66dfdfa5a44` |
| Mots à quatre fils explicites | `b58060a46f8e664eb52ba7791a7ee152158fcd0333a7012d70ec00d7cf76e02b` |
| Mots aux réglages habituels | `a4ddfc2d17b2aa6e62ca3fec37559f97d88254d9894511a597e6087a496e8e49` |
| voicecloner_audio.dll | `89d4bca5f80ffac7c26fb15d05f74aecbcb9d2ada3f7277c12c3908e7621ea9e` |
| voicecloner_turns.dll | `0239ba27794b3abf9ffc6474162f46dc960b01f622c494af37ddbea532fbc05a` |

La fonction [build_info](../tools/benchmark_native.py) identifie les fichiers Python et la version de chaque application. Les sorties omettent les identifiants générés et les chemins temporaires. Leur empreinte utilise `json.dumps(row["output"], sort_keys=True).encode()`. Pour les mots, le banc conserve leur ordre et utilise `json.dumps(row["words"], allow_nan=False).encode()`. Les deux DLL ont été reproduites à l’octet près avec GCC MinGW-w64 15.2.0 à partir des sources fournies.

## Contrôles de la version

Les vérifications portent sur une copie de l’index Git de la v0.8.0b9. Seuls les documents de qualification ont ensuite été complétés. La commande de reproduction est `python -s -X utf8 -m unittest discover -s tests -v`, avec `VC_TEST_NATIVE=1` et CUDA masqué. Pour la qualification, le lanceur de test isolé utilise `unittest` avec les mêmes modules, une bibliothèque temporaire et la surveillance thermique. Les parcours optatifs sont lancés séparément dans des processus isolés. Le banc de performances et les tests utilisent des répertoires temporaires.

| Capacité | Scénario | Preuve |
|---|---|---|
| Préparation PCM et pics | Formats variés, bornes du silence, annulation et retour à FFmpeg | [test_native_audio](../tests/test_native_audio.py) |
| Chargement CPU | Catalogue modifié, erreurs de récupération, libération des sessions et affinité restaurée | [test_speech_preload](../tests/test_speech_preload.py) |
| Parole et transcription | Fenêtres, chevauchements, ordre de fin inversé, détection de langue, panne mémoire, annulation et ABI refusée | [test_native_speech](../tests/test_native_speech.py) |
| Import et classement | Lien local jusqu’à la réouverture, deux modèles de locuteurs, huit attributions, formats JSON et CSV | [20 parcours complets](../tools/benchmark_speech.py) et [test_classification](../tests/test_classification.py) |
| Compatibilité | Migration et reprise, doublons, collision à la publication, consentement et aller-retour du format voix | [test_core](../tests/test_core.py), [test_destination](../tests/test_destination.py) et [test_exchange](../tests/test_exchange.py) |
| Bureau | Choix d’images, arrêt, erreur, reprise, lecture terminée, changement de langue, sélection et préécoute | [test_avatars](../tests/test_avatars.py), [test_desktop](../tests/test_desktop.py) et [test_passage](../tests/test_passage.py) |
| Modèles locaux | Découpe par le processus public, puis clonage, échange, conversion et synthèse A → B → A séparément | [test_integration](../tests/test_integration.py) |

La suite avec les DLL a exécuté 79 tests avec succès. Les six scénarios optatifs ont ensuite été vérifiés séparément. Les quatre tests Qt 6.10.2 tournent hors écran, avec le son coupé sur les sorties du seul processus d’essai. Ils ne constituent pas une vérification visuelle sur écran réel ni une écoute humaine. Les deux tests sur modèles utilisent le dialogue synthétique et ses dérivés. Le test de voix emploie la distribution CPU de Torch 2.6.0 avec Chatterbox 0.1.7 et trois fils. Pendant les trois synthèses, Chatterbox a signalé un jeton répété et activé sa protection de fin de génération. Le contrôle vérifie les changements de voix, la provenance et la présence de PCM non vide. La ressemblance vocale, la qualité à l’écoute, la charge CUDA et le réseau Internet restent hors de ce contrôle.

Avec les deux accélérations désactivées et les tests de DLL retirés, 65 tests ont réussi et 20 sont restés désactivés. Les paramètres de repli n’altèrent ni le format `.vcln` ni le schéma SQLite. Les 223 fonctions et méthodes publiques de la référence restent disponibles. Seule `media.extract` reçoit un nouveau paramètre nommé facultatif, `fingerprints`, pour transmettre les empreintes des extraits lors de l’import.
