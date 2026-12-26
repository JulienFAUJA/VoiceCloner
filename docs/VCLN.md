# Échanger une voix avec un fichier .vcln

**Depuis Voix**, sélectionnez une version puis ouvrez **Fichier .vcln → Exporter la voix…**. Donnez-lui un nom, par exemple `nicky.vcln`. Le destinataire ouvre **Voix → Fichier .vcln → Importer une voix…**. Après confirmation, VoiceCloner crée les fichiers de la bibliothèque, une fiche et une version. Le Studio sélectionne la voix. Un second import du même fichier retrouve la version déjà importée.

La suppression d’une version locale n’efface ni le paquet partagé ni la fiche. Une personne qui reçoit une copie peut l’utiliser indépendamment. Obtenez une autorisation couvrant la reproduction et le partage. Le format est local, non chiffré et non signé. L’image originale peut inclure des métadonnées. Préparez une image sans données personnelles indésirables avant de la sélectionner.

## Format 1

Le conteneur utilise ZIP sans compression, sans mot de passe, sans sous-dossiers. Les noms ci-dessous sont imposés. Le WAV est transféré par blocs. Les limites par entrée sont de 16 Kio pour le manifeste, 1 Mio pour les paramètres, 32 Mio pour l’image et 4 Gio moins un octet pour le WAV RIFF. Utilisez VoiceCloner v0.6.0b6 ou ultérieur pour échanger des passages de plus de dix secondes. Les anciens paquets restent lisibles.

| Entrée | Contenu |
|---|---|
| `voice.json` | UTF-8. Champs `format` égal à `VoiceCloner`, `schema` égal à 1, `name`, `engine` égal à `chatterbox-tts`, `version` et dictionnaire `sha256` des autres entrées. |
| `reference.wav` | Tout le passage choisi, au moins une seconde, PCM 16 bits mono à 24 kHz. Les autres passages de la fiche restent privés. |
| `chatterbox.safetensors` | Tenseurs de conditionnement de T3 et S3Gen. Le modèle général Chatterbox 0.1.7 reste installé séparément. |
| `avatar.png`, `.jpg`, `.jpeg`, `.webp` ou `.bmp` | Au plus une image, celle de la version ou, à défaut, le portrait de la fiche. En leur absence, l’application affiche les initiales. |

Les empreintes permettent de détecter les altérations accidentelles. Elles ne prouvent pas l’identité de l’émetteur ni l’autorisation. Le lecteur vérifie les noms, tailles, types, dimensions, valeurs et empreintes. Il reconstruit localement le fichier interne `conditionals.pt` à partir des seuls tenseurs acceptés. Aucun fichier pickle externe n’est fourni au chargeur Torch.

La référence et le passage de la version importée utilisent le même WAV. La voix et la personne reçoivent chacune un identifiant local. L’avatar importé est lié à la version. Les noms identiques restent possibles. [Implémentation](../voicecloner/exchange.py) · [Tests du format](../tests/test_exchange.py) · [Essai avec les modèles](../tests/test_integration.py)
