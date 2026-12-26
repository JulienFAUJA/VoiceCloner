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

## Où intervenir ?

| Sujet | Source | Essai conseillé |
|---|---|---|
| Import et découpage | [media.py](voicecloner/media.py), [speech.py](voicecloner/speech.py) | Vidéo locale avec pauses et chevauchement |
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
