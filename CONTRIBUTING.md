# Contribuer à VoiceCloner

Merci de commencer par une petite modification vérifiable. Une correction de traduction, un cas de découpage reproductible ou un parcours clavier amélioré sont de bons premiers sujets.

## Installer et tester

1. Sur Windows x64, ouvrez **VoiceCloner.cmd**. Le lanceur prépare son propre Python et ses outils. Fermez la fenêtre avant un test qui utilise la même bibliothèque.
2. Ouvrez PowerShell à la racine du projet. Les commandes suivantes utilisent le stockage par défaut.

```powershell
$runtime = Join-Path $env:LOCALAPPDATA 'VoiceCloner\Runtime'
$env:PATH = "$runtime\tools;$env:PATH"
$python = "$runtime\cpu\Scripts\python.exe"
& $python -s -X utf8 -m unittest discover -s tests -v
```

3. Les tests de base utilisent des sons temporaires. Pour la lecture réelle, les boîtes de dialogue ou les modèles, suivez la [recette détaillée](RECETTE.md). Utilisez des voix synthétiques de test ou des sources explicitement autorisées.
4. Si vous modifiez l’interface, vérifiez les deux langues, la navigation au clavier et les états vides. Joignez une capture sans nom personnel ni chemin privé.

## Accélération audio facultative

Les [deux DLL Windows x64](voicecloner/_native) sont fournies avec les sources. Vous pouvez les tester sans compilateur, dans le terminal configuré ci-dessus.

```powershell
$env:VC_TEST_NATIVE = '1'
$env:CUDA_VISIBLE_DEVICES = '-1'
& $python -s -X utf8 -m unittest discover -s tests -v
```

Le test du format `.vcln` utilise des tenseurs artificiels sur CPU. Les tests de lecture et les essais sur modèles restent séparés. Pour tester le repli, retirez `VC_TEST_NATIVE` de l’environnement du terminal et relancez les tests avec `VC_NATIVE_AUDIO=0` et `VC_NATIVE_SPEECH=0`.

### Recompiler dans un répertoire neuf

Le [script](native/build.ps1) utilise GCC MinGW-w64 x86_64 et ne télécharge rien. Pour reconstruire [audio.c](native/audio.c) seul, omettez les paramètres `-Python` et `-OnnxInclude`. Pour [turns.c](native/turns.c), utilisez aussi la roue Windows `sherpa-onnx` 2.0.3 installée dans le Python de VoiceCloner et le fichier Microsoft [onnxruntime_c_api.h v1.18.1](https://raw.githubusercontent.com/microsoft/onnxruntime/v1.18.1/include/onnxruntime/core/session/onnxruntime_c_api.h) dans un dossier de compilation séparé. Le script contrôle les empreintes des deux en-têtes.

```powershell
$sortie = Join-Path $env:TEMP ([guid]::NewGuid().ToString('N'))
./native/build.ps1 -OutputDirectory $sortie -Python $python -OnnxInclude $dossierEntete
Get-FileHash "$sortie/*.dll", "./voicecloner/_native/*.dll"
```

Définissez `$dossierEntete` avec le chemin du dossier qui contient l’en-tête Microsoft. Sans `-OutputDirectory`, le script cible `voicecloner/_native` et conserve un exemplaire `.bak` de chaque DLL qu’il remplace. Une DLL déjà chargée par Windows peut rester verrouillée. La [procédure de mesure](docs/PERFORMANCE.md) précise les versions vérifiées, les empreintes et le test global avec deux voix synthétiques.

## Où intervenir ?

| Sujet | Source | Essai conseillé |
|---|---|---|
| Import et découpage | [media.py](voicecloner/media.py), [speech.py](voicecloner/speech.py) | Vidéo locale avec pauses et chevauchement |
| Traitement CPU | [native_audio.py](voicecloner/native_audio.py), [audio.c](native/audio.c) | [Parité avec FFmpeg et NumPy](tests/test_native_audio.py), absence et désactivation de la DLL |
| Analyse de la parole | [fast_diar.py](voicecloner/fast_diar.py), [turns.c](native/turns.c), [preload.py](voicecloner/preload.py) | [Tours et transcription](tests/test_native_speech.py), [chargement et annulation](tests/test_speech_preload.py) |
| Classement et reprise | [library.py](voicecloner/library.py) | Interrompre, reprendre, corriger et valider deux fois |
| Interface et traduction | [ui.py](voicecloner/ui.py), [widgets.py](voicecloner/widgets.py), [cyber.py](voicecloner/cyber.py) | Parcours Qt en français et anglais |
| Voix et échange | [engine.py](voicecloner/engine.py), [exchange.py](voicecloner/exchange.py) | [Format .vcln](docs/VCLN.md), import et changement de voix |
| Isolation et annulation | [jobs.py](voicecloner/jobs.py), [worker.py](voicecloner/worker.py) | Annuler et relancer sans écraser un résultat |

## Proposer une modification

Décrivez le problème, les étapes de reproduction, le résultat attendu et le résultat obtenu. Ajoutez un test qui échoue avant la correction lorsque c’est possible. Indiquez la version de Windows, la version de VoiceCloner, le mode CPU ou CUDA et les tests exécutés. Distinguez les simulations des essais réels.

Conservez l’autonomie de l’application et ses traitements locaux. Évitez les dépendances à un compte personnel ou à un outil installé sur un seul poste. Les chemins de travail doivent être configurables. Ne joignez aucun paquet vocal, profil, jeton, cache, poids, portrait privé ou enregistrement personnel.

Précisez l’origine et les conditions d’usage du code ou des ressources repris. En proposant une contribution au code, vous confirmez pouvoir la distribuer sous [MPL 2.0](LICENSE). Vous restez titulaire de vos droits. Préservez les mentions d’auteur et les licences des ressources tierces. [Crédits et droits](NOTICE.md)


## Contributing in English

Start with a [small reproducible issue](https://github.com/JulienFAUJA/VoiceCloner/issues). Fork the project, create a branch, run the PowerShell tests above and open a pull request against `main`. Include your Windows version, CPU or CUDA setting and the checks you ran. For interface changes, test French, English and keyboard navigation.

Use synthetic test inputs. Keep private recordings, voice packages, portraits, paths, credentials and model weights out of commits, screenshots and issues. Identify the source and licence of third-party material. By contributing code, you confirm that you can distribute your contribution under [MPL 2.0](LICENSE). You retain your rights.
