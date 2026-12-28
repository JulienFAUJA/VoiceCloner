# VoiceCloner  ·  v0.8.0b9  ·  English guide

[Français](README.md)　·　[Illustrated tutorial](#illustrated-tutorial)　·　[Share a voice](#share-a-voice)

**[Download VoiceCloner for Windows](https://github.com/JulienFAUJA/VoiceCloner/releases/latest)**　·　[Report an issue](https://github.com/JulienFAUJA/VoiceCloner/issues)　·　[Contribute](CONTRIBUTING.md)　·　[MPL 2.0](LICENSE)

Extract the complete folder on a Windows 10/11 x64 computer. Start **VoiceCloner.cmd** and keep the console open. An Internet connection is required for the initial download of a private Python 3.11 runtime, pinned packages, FFmpeg, FFprobe and Node. Use a local NTFS drive with about 16 GB available for the CPU installation, caches and models, plus your recordings. Use **VoiceCloner-CUDA.cmd** for the separate NVIDIA environment. A compatible CUDA 12.4 driver is required. Choose **English** from the dropdown on first launch or in the top bar. **Auto** uses NVIDIA when available. Choose **CPU** in **Settings** to run on the processor. Language changes reopen the window.

1. In **Extraction**, browse a video or paste an authorized YouTube link, choose an output folder and click **Extract**. A new Phrases folder holds the WAVs and manifests. Leave it in place to resume. The app asks before downloading the speech models (195 MB). Track, time range, speaker count, language and silence detection are available in **Settings**. Online download could not be verified with the unavailable test video.
2. In **People**, create entries with optional portraits and WAV references. IDs distinguish identical names. Entries can also be added during sorting.
3. **Classification** starts playback. Use the batch dropdown to resume or import an existing WAV/MP3 folder. Wait until it ends, then click a portrait or use 1–9 and 0. Pause, replay, go back, select an earlier clip, reject or restore. Reopen a batch from Classification after restarting. Decisions are stored immediately. After assigning the first clip you can confirm a partial batch. Unreviewed clips stay pending. People opens with the last assigned person and their clips from this batch checked. Resume any interrupted confirmation, then confirm again after corrections.
4. In **People**, [check the clips](docs/screenshots/checks-en.png) to include or choose **Check all**. Highlight a row to listen to that clip. Assemble them into a 24 kHz mono PCM16 reference or supply your own WAV. Reassemble after changes. **WAV folder** opens the named directory, for example `People/Robin/WAV`. Older folders are renamed at startup. Duplicate names get a number. Return to Classification to resume.
5. In **Voices**, install Chatterbox (3.21 GB). The [two handles](docs/screenshots/range-en.png) initially cover the entire WAV. Choose **Play all**, drag the blue start and pink end handles, then **Replay selection**. Drag the middle to move the selection or use arrow keys for fine adjustments. Confirm permission and choose **Clone voice**. Keep at least one second of clear, isolated speech. Long selections are processed in blocks of up to ten seconds. VoiceCloner combines the speaker embeddings of audible blocks and keeps one coherent acoustic and token prompt. The entire selection is saved. Longer passages take more time and do not guarantee better results.
6. In **Studio**, type or open a UTF-8 TXT, choose French or English, synthesize and listen. Alternatively import a WAV or choose **Inputs**, record, stop and play your take. Direct audio conversion aims to preserve timing and expression. It can introduce artifacts. The microphone only starts on explicit recording. Export to a new WAV filename, keep its provenance JSON and identify synthetic audio as such.

## Try part of an episode

Set [Audio to analyse](docs/screenshots/form-en.png) to a value from 1 to 100%. For a 50-minute episode, 10% keeps the first five minutes. The default is 100%. If you set a time range in Settings, the percentage applies to that range. The app extracts the audio, trims the private WAV copy and only then runs speaker detection and sentence alignment. This shortens the analysis while leaving the initial download and decoding unchanged.

The [progress panel](docs/screenshots/progress.png) shows the current step in pink and overall progress in blue. The elapsed time stays visible between updates. Estimated values are labelled. The total reaches 100% once the batch has been saved. Cancel returns to the form.

## Illustrated tutorial

The screenshots show several versions of the French interface. The YouTube address is a placeholder. The captions use the current English button names. Click any screenshot to enlarge it.

### Extract the audio

[![Video address](docs/tutorial/VoiceCloner_001.png)](docs/tutorial/VoiceCloner_001.png)

**001 · Video address**  
Copy the YouTube address of a video you have permission to use. For a local file, start at 002.

[![Extraction tab](docs/tutorial/VoiceCloner_002.jpg)](docs/tutorial/VoiceCloner_002.jpg)

**002 · Extraction tab**  
Open **01 Extraction** in VoiceCloner.

[![Video source](docs/tutorial/VoiceCloner_003.png)](docs/tutorial/VoiceCloner_003.png)

**003 · Video source**  
Paste the link into **Video** or click **Choose video…** to open a file from your computer.

[![Audio to analyse](docs/tutorial/VoiceCloner_004.jpg)](docs/tutorial/VoiceCloner_004.jpg)

**004 · Audio to analyse**  
Reduce the percentage for a quicker first run. At **50%**, VoiceCloner analyses the first half of the extracted audio.

[![Output folder](docs/tutorial/VoiceCloner_005.png)](docs/tutorial/VoiceCloner_005.png)

**005 · Output folder**  
Click **Browse…** and choose where to save the clips. VoiceCloner creates a subfolder for this batch.

[![Start extraction](docs/tutorial/VoiceCloner_006.jpg)](docs/tutorial/VoiceCloner_006.jpg)

**006 · Start extraction**  
Click **Extract**. If the speech models are missing, accept the installation prompt to continue.

[![Download permission](docs/tutorial/VoiceCloner_007.jpg)](docs/tutorial/VoiceCloner_007.jpg)

**007 · Download permission**  
For YouTube, click **Yes** only if you have permission to download the video.

[![Download progress](docs/tutorial/VoiceCloner_008.jpg)](docs/tutorial/VoiceCloner_008.jpg)

**008 · Download progress**  
Pink tracks the current step and blue shows overall progress. After extracting the audio, VoiceCloner detects speakers, finds sentence boundaries and saves the WAV clips.

### Create speaker profiles

[![People tab](docs/tutorial/VoiceCloner_009.jpg)](docs/tutorial/VoiceCloner_009.jpg)

**009 · People tab**  
Open **02 People** to set up a profile for each speaker you want to identify.

[![New person button](docs/tutorial/VoiceCloner_010.jpg)](docs/tutorial/VoiceCloner_010.jpg)

**010 · New person button**  
Click **+ New person**. Each profile groups clips of one speaker.

[![Name, avatar and reference file](docs/tutorial/VoiceCloner_011.jpg)](docs/tutorial/VoiceCloner_011.jpg)

**011 · Name, avatar and reference file**  
Enter a name and click **Save**. The image and WAV are optional. You can build the reference after sorting.

### Sort the clips

[![Classification tab](docs/tutorial/VoiceCloner_012.jpg)](docs/tutorial/VoiceCloner_012.jpg)

**012 · Classification tab**  
Open **03 Classification** to listen to each clip and assign it to a speaker.

[![Clip list](docs/tutorial/VoiceCloner_013.png)](docs/tutorial/VoiceCloner_013.png)

**013 · Clip list**  
Choose the batch from the top dropdown. The highlighted row shows the current clip and its duration. This example batch contains **8 clips**.

[![Sorting controls](docs/tutorial/VoiceCloner_014.jpg)](docs/tutorial/VoiceCloner_014.jpg)

**014 · Sorting controls**  
Use **+ Person** to add a missing speaker or **Active people** to choose which portraits appear.

[![Active speakers](docs/tutorial/VoiceCloner_015.jpg)](docs/tutorial/VoiceCloner_015.jpg)

**015 · Active speakers**  
Check the speakers in this recording and click **OK**. You can change this list while sorting.

[![Assign a clip by portrait](docs/tutorial/VoiceCloner_016.jpg)](docs/tutorial/VoiceCloner_016.jpg)

**016 · Assign a clip by portrait**  
Listen to the entire clip, then click the speaker’s portrait or press its number. Choose **Replay** if unsure or **Reject** if the clip is unusable.

[![Review assignments](docs/tutorial/VoiceCloner_017.jpg)](docs/tutorial/VoiceCloner_017.jpg)

**017 · Review assignments**  
In this second batch, check the name beside each clip. To correct a mistake, click the row, listen again and choose the right portrait.

[![Total audio per speaker](docs/tutorial/VoiceCloner_018.jpg)](docs/tutorial/VoiceCloner_018.jpg)

**018 · Total audio per speaker**  
Each portrait shows the number of assigned clips and their total duration. Nicky has **20 clips totalling 55 seconds**.

### Assemble and clone

[![Confirm the batch](docs/tutorial/VoiceCloner_021.jpg)](docs/tutorial/VoiceCloner_021.jpg)

**021 · Confirm the batch**  
Click **Confirm batch**. While sorting, the button shows how many WAVs you have assigned. You can save them now and finish the rest later.

[![Confirmed clips in the library](docs/tutorial/VoiceCloner_022.jpg)](docs/tutorial/VoiceCloner_022.jpg)

**022 · Confirmed clips in the library**  
In **People**, listen to the profile’s clips. In the [current version](docs/screenshots/checks-en.png), check the ones to keep, click **Assemble selection as WAV**, then **Create a voice**.

[![Create a voice version](docs/tutorial/VoiceCloner_023.jpg)](docs/tutorial/VoiceCloner_023.jpg)

**023 · Create a voice version**  
In **04 Voices**, check the profile and listen to the WAV. The [two handles](docs/screenshots/range-en.png) now replace the time fields shown here. Isolate one voice and replay the selection. It can exceed ten seconds.

[![Permission and cloning](docs/tutorial/VoiceCloner_024.jpg)](docs/tutorial/VoiceCloner_024.jpg)

**024 · Permission and cloning**  
If you have permission to use this voice, check the box and click **Clone voice**. This replaces the button shown here. Studio opens with your new voice selected.

### Generate speech

[![Generate your first sentence](docs/tutorial/VoiceCloner_025.jpg)](docs/tutorial/VoiceCloner_025.jpg)

**025 · Generate your first sentence**  
In **05 Studio**, check the voice, select a language and type a short sentence. Click **Generate speech**, listen to the result and choose **Export WAV** to save it.

## Share a voice

In **Voices → File .vcln**, select **Export voice…** or **Import voice…**. The file contains the voice name, optional image, WAV sample and Chatterbox voice parameters. You need permission to share or use these data. The file is unencrypted. After import the voice opens in Studio. Install the shared Chatterbox engine once. No new cloning is required.

## Voice avatars

Under **Voices → Create a version**, choose a person, optionally name the voice, then click **Choose image…** and preview the file. Supported formats are PNG, JPEG, BMP and WebP up to 32 MB and 32 megapixels. Each voice version can have a separate image in Studio.

For an existing version, choose **Saved voices → Edit voice…**. Pick, replace or remove the image, then save or cancel. The application stores a copy and leaves the original alone. Removing the custom image restores the person's portrait or initials. Use **People → Edit** to change the portrait used during sorting.

## Performance

The NVIDIA build uses CUDA for Chatterbox when available. It also tries GPU transcription with Whisper. Speaker detection runs on CPU. Check the extraction panel to see which device is transcribing.

VoiceCloner includes two [Windows x64 DLLs and their C sources](CONTRIBUTING.md#accélération-audio-facultative). They speed up WAV assembly, resampling, silence detection, waveform peaks and CPU speaker detection. The speaker DLL handles clips longer than 10 seconds and up to 10 minutes with one to four threads. Each unsupported stage falls back automatically.

In **Sentences and speakers** mode on CPU, VoiceCloner can load already installed models during retrieval and transcribe up to four turns at a time in the original order. This uses more memory. Set `CT2_CPU_ALLOCATOR_CACHE_MB=0` to reduce retained memory or `VC_THREADS` to limit parallelism. Set both `VC_NATIVE_AUDIO=0` and `VC_NATIVE_SPEECH=0` before launch to use FFmpeg, the original diarizer and serial transcription. See [measurements and limitations](docs/PERFORMANCE.md) for a synthetic dialogue served over local HTTP.

Opening **Voices** with a reference or **Studio** with a saved voice starts loading Chatterbox in the background. The first request can still take time. The app reuses the loaded model and releases it after five idle minutes. The text model loads on the first synthesis request.

## Storage

**Settings → My data** opens the private library. Default storage is `%LOCALAPPDATA%\VoiceCloner`. Set VC_HOME for data and caches, VC_MODELS for a model folder containing speech and chatter, VC_RUNTIME for tools and Python, and VC_THREADS for CPU parallelism. Retry the model button to verify SHA-256 and resume partial downloads where supported. After setup local workflows work offline. Media and profiles are never uploaded. Local files are not encrypted. Never distribute private recordings, voice archives or caches.

Close the application before copying library.sqlite, Phrases-* folders, People, Voices and Studio together. External batches are linked to their original locations. To transfer voices, use .vcln files. Reinstall the runtime separately. Project times use microseconds, durations and overlaps use seconds. Manifests reflect import and validation, while SQLite holds current decisions. A modified tracked file is protected from deletion. Back up the change and restore its original contents before retrying. Jobs have a two-hour limit. See [test results](RECETTE.md) and [origins and licensing](NOTICE.md).


## Community and licence

**© 2026 JulienFAUJA** and the VoiceCloner contributors. The code is available under the [Mozilla Public License 2.0](LICENSE). You may use, modify and redistribute it, including commercially. If you distribute modified covered files, make their source available under MPL 2.0 and preserve existing notices. Each contributor retains rights to their contributions.

Portraits, fonts and models have separate terms. Read the [notices](NOTICE.md) and [contribution guide](CONTRIBUTING.md) before submitting a change.
