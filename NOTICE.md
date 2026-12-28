# VoiceCloner · Licence et crédits

Copyright © 2026 JulienFAUJA et les contributeurs de VoiceCloner.

Le code de VoiceCloner, les scripts de lancement, les tests et les adaptations intégrées sont distribués sous [Mozilla Public License 2.0](LICENSE). Cette licence concerne les fichiers distribués ici. Elle ne s’étend pas aux logiciels d’origine dans leur ensemble, aux contenus des utilisateurs ni aux ressources tierces.

> This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.

## Origines du code

Les versions sont celles consultées lors du portage. L’application fonctionne indépendamment des projets cités.

| Origine | Éléments récupérés et adaptations | Vérifications |
|---|---|---|
| VideoMaker 0.31.0 | audio_phrases, speech_phrases, speech_models. Validation de l’URL, métadonnées des pauses, balayage des tours exclusifs, ponctuation, abréviations, sherpa-onnx et Whisper base. Conservation du texte, du locuteur et des bornes, marquage des bords et chevauchements. | test_core, test_integration, recette du dialogue |
| VideoMaker | render, media, domain, window. Sélection de piste, décalage temporel, plage, publication groupée et enchaînement. Décodage local FFmpeg et interrogation FFprobe à la place des objets de montage. | test_silence_track_delay_and_cancel et tests locaux |
| AudioTranscript 0.48.1+build.58 | characters, character_page, sorting et sorting_page. Tri naturel, fiches, écoute liée au lecteur courant, révisions et plan de copie persistant. Nouvelle bibliothèque SQLite, identifiants indépendants du nom et chemins relatifs. | test_resume_and_correction, test_desktop, recette Qt |
| AudioTranscript | domain/media, audio_pages, voice_worker. Assemblage PCM, sélection, prises et versions sans catalogue partagé. | Assemblage réel et tests de commutation |
| FAUJA 6.134.0b627 | voice_commands, voice_conversion, chatterbox_worker, voice_worker_process et modux_voice_provenance. Séparation conversion/synthèse, découpage du texte, correctif de l’alignement court, initialisation FR/EN, références versionnées et arrêt des enfants Windows. Adaptation du chargement en mémoire, du partage de S3Gen et du chargement différé de T3 dans le processus privé. | test_long_text, test_voice_switch, essais réels CPU et CUDA |
| FHUD SDK v0.4.0b1 | Portage autonome du peintre CyberFlux Îlots (island_qt, cut_path). Adaptations PySide6 des onglets neon_tabs, boutons solid et outline, combo, liste, champ numérique spinbox, cases de sélection checkbox, repères slider, forme d’onde waveform, jauges progress_line_segments et progress_line_segments_magenta et commandes de lecture. Flux audio issu de QAudioBufferOutput. | test_desktop, test_avatars et captures Qt |
| Raccords locaux | Interface Qt, worker JSON privé, services de fichiers et configuration propres à ce projet. Aucun SDK, broker, serveur ou exécutable des logiciels donneurs requis. | test_worker_isolation et copie de contrôle séparée |

Les scénarios de tests adaptés reprennent notamment les tests audio_phrases, speech_phrases, character_page, sorting_projects, voice_worker, modux_voice_commands, modux_chatterbox_conversion_load, chatterbox_french, chatterbox_converter_cache et chatterbox_recovery. Les tests de montage, des extensions CUDA privées, du serveur et des catalogues ne sont pas repris.

Les captures du tutoriel illustrent le fonctionnement de VoiceCloner. Les portraits présents dans ces exemples appartiennent à leurs titulaires respectifs. Ils sont exclus de la MPL 2.0. Aucune licence de réutilisation des personnages ou des portraits n’est accordée. Aucun portrait n’est installé dans la bibliothèque de l’utilisateur.

The tutorial portraits remain the property of their respective rights holders and are excluded from the software licence. Fonts, third-party packages, tools and models retain their own licences.

## Bibliothèques et outils

Les DLL Windows x64 de VoiceCloner sont fournies avec leurs sources et leur [script de compilation](native/build.ps1). [audio.c](native/audio.c) appelle à l’exécution les fonctions publiques de libswresample et libavutil fournies par PyAV `av` 18.1.1. [turns.c](native/turns.c) s’appuie sur les interfaces C publiques de [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx/tree/v2.0.3) et [ONNX Runtime](https://github.com/microsoft/onnxruntime/blob/v1.18.1/include/onnxruntime/core/session/onnxruntime_c_api.h) pour utiliser les bibliothèques de la roue Sherpa installée. Les modèles et bibliothèques tiers restent séparés de ces deux DLL. Les en-têtes de compilation proviennent des projets respectifs et ne sont pas inclus dans le dépôt.

Les fontes variables [Exo 2](https://github.com/google/fonts/tree/main/ofl/exo2) et [Orbitron](https://github.com/google/fonts/tree/main/ofl/orbitron) sont embarquées avec leurs licences SIL Open Font License 1.1 dans `voicecloner/assets`. Aucun jeu de portraits n’est fourni.

[L’inventaire des 128 distributions Python](LIBRARIES.md) provient des métadonnées de l’installation CPU. Pour CUDA, torch et torchaudio ont le suffixe +cu124. Les fichiers de licence et notices installés avec les paquets font foi. Vérifier également les bibliothèques natives embarquées dans les roues. Pour llvmlite, consulter LICENSE et LICENSE.thirdparty.

- [CPython](https://docs.python.org/3/license.html) et [python-build-standalone](https://github.com/astral-sh/python-build-standalone) via [uv](https://github.com/astral-sh/uv) 0.14.0. Contrôler les licences des composants inclus dans le Python géré.
- [PySide6 et Qt](https://doc.qt.io/qtforpython-6/licenses.html) via roues dynamiques. Examiner les obligations LGPL/GPL ou commerciales, modules et codecs inclus avant de distribuer une application assemblée.
- [FFmpeg et FFprobe](https://ffmpeg.org/legal.html), distribution Windows [Gyan Essentials](https://www.gyan.dev/ffmpeg/builds/) 9.1. Contrôler les options de compilation, la GPL et les licences des codecs. [Node.js](https://github.com/nodejs/node/blob/v24.12.0/LICENSE) 24.12.0, MIT et mentions tierces. Les archives, exécutables et modèles ne sont pas livrés dans le ZIP.
- [yt-dlp](https://github.com/yt-dlp/yt-dlp) 2026.11.23 et [yt-dlp-ejs](https://github.com/yt-dlp/ejs) 0.8.0. Respecter les conditions de la plateforme et les autorisations des ayants droit. Aucun cookie ni accès authentifié demandé.
- [Chatterbox](https://github.com/resemble-ai/chatterbox) 0.1.7 et [Perth](https://github.com/resemble-ai/Perth), MIT. [PyTorch](https://pytorch.org/) et torchaudio 2.6.0. Examiner séparément les conditions des bibliothèques NVIDIA pour la variante accélérée.
- Le générateur eSpeak NG n’a servi qu’à produire des entrées de recette artificielles. Il ne fait pas partie du produit.

## Modèles téléchargés sur demande

Le catalogue versionné contient les URL HTTPS, tailles et empreintes SHA-256. L’installation vérifie les téléchargements. L’inférence relit les fichiers requis et contrôle leur intégrité. Les empreintes des fichiers convertis sont celles des téléchargements de référence effectués pendant la recette.

| Composant | Origine et licence indiquée | Distribution |
|---|---|---|
| Segmentation 3.0 int8 | [pyannote](https://huggingface.co/pyannote/segmentation-3.0), MIT, conversion [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-segmentation-models) | Vérifier les conditions d’accès du modèle amont et les mentions de conversion |
| TitaNet Small ONNX | [NVIDIA NeMo](https://catalog.ngc.nvidia.com/orgs/nvidia/nemo/models/titanet_small), la fiche renvoie à la licence du [toolkit NeMo](https://github.com/NVIDIA/NeMo/blob/main/LICENSE), [conversion](https://k2-fsa.github.io/sherpa/onnx/nemo/index.html) | Confirmer la chaîne des droits du fichier converti |
| Whisper base CTranslate2 | [Systran](https://huggingface.co/Systran/faster-whisper-base/tree/ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66), MIT | Conserver les attributions OpenAI et Systran |
| Chatterbox Multilingual et VC | [Resemble AI](https://huggingface.co/ResembleAI/chatterbox/tree/5bb1f6ee58e50c3b8d408bc82a6d3740c2db6e18), MIT | Vérifier aussi les composants de marquage et modèles transitifs |

Ne jamais ajouter les archives des voix, les médias, les portraits, les jetons ou les données SQLite au dépôt. L’accord de la personne et la provenance des entrées restent à vérifier pour chaque usage. Une case de confirmation ne constitue pas un contrôle d’identité.
