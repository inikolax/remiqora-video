<p align="right"><b>English</b> · <a href="README.ru.md">Русский</a></p>

<p align="center">
  <img src="docs/logo.svg" width="88" height="88" alt="Remiqora Video">
</p>

<h1 align="center">Remiqora Video</h1>
<p align="center"><i>You imagine it. AI shoots it.</i></p>

<p align="center">
  A local, GPU-powered video studio. You describe an idea in a couple of sentences, and a local language model writes a storyboard. Then <b>MiniMax H3</b>, <b>LTX 2.5 / 2.3</b> or <b>WAN 2.2 5B</b> shoots it scene by scene, with sound, and the app assembles the film. There is also a montage timeline, a library of actors and items, a node graph for versions and branches, music videos cut to the beats of a song, and a 1080p / 4K / HDR10 finish.
</p>

<p align="center">🚧 Actively in development — expect breaking changes, bugs, and rough edges. Not a stable release yet.</p>

<p align="center">
  <img alt="Status" src="https://img.shields.io/badge/status-in%20development-eab308?style=flat-square">
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/badge/license-GPL--3.0-22c55e?style=flat-square"></a>
  <img alt="Platform" src="https://img.shields.io/badge/platform-Windows-0f0f14?style=flat-square">
  <img alt="GPU" src="https://img.shields.io/badge/GPU-NVIDIA%20RTX%2C%2016%20GB-76B900?style=flat-square">
  <img alt="Stack" src="https://img.shields.io/badge/stack-Vue%203%20%2B%20FastAPI%20%2B%20ComfyUI%20core-a855f7?style=flat-square">
  <img alt="UI languages" src="https://img.shields.io/badge/UI-EN%20%2F%20RU-ec4899?style=flat-square">
  <a href="https://ko-fi.com/inikolax"><img alt="Support on Ko-fi" src="https://img.shields.io/badge/Support-Ko--fi-FF5E5B?style=flat-square&logo=ko-fi&logoColor=white"></a>
</p>

<p align="center">
  <img src="docs/hero-poster.png" alt="Remiqora Video — you imagine it, AI shoots it" width="900">
</p>

<p align="center">
  <a href="#why-this-exists">Why</a> ·
  <a href="#whats-inside">What's inside</a> ·
  <a href="#video-models">Models</a> ·
  <a href="#models-to-download">Downloads</a> ·
  <a href="#from-an-idea-to-a-film">Idea → film</a> ·
  <a href="#music-video-from-a-song">Music video</a> ·
  <a href="#library">Library</a> ·
  <a href="#montage">Montage</a> ·
  <a href="#graph">Graph</a> ·
  <a href="#lab">Lab</a> ·
  <a href="#built-with">Built with</a> ·
  <a href="#license--liability-for-generated-content">License</a> ·
  <a href="#-installation">Installation</a>
</p>

---

## Why this exists

Modern video models make 5–15 s clips: one scene, one prompt. A film of a minute or more is a lot of manual work around them. You have to write a prompt per scene, keep the hero's face and clothes the same, start each scene from the last frame of the previous one, re-shoot the bad takes, glue it all together with the sound, and upscale the result. Remiqora Video does that work:

- **A writer instead of a blank page.** A local language model (llama.cpp) splits your idea into scenes in the chosen model's own prompt format. It keeps the hero's description word for word in every scene and writes the camera, the action second by second and the spoken lines. On H3 it can put hard cuts inside a scene. The hero does not have to be a person: an animal, a robot or a creature works too (a person with a pet is two heroes). You can edit, reorder, pin or rewrite any scene, and «Update the story from this scene» rewrites only the scenes that your edit now contradicts.
- **Chains, not separate clips.** A continuation starts from the last decoded frame of the previous scene, so the picture flows on without a cut. A new location starts a new chain.
- **One worker for every model.** H3, LTX, WAN, Krea 2, MOSS Image and FLUX.2 / FLUX.3 Klein all run in one process: ComfyUI's core used as a library, with no ComfyUI server and no browser UI. Switching models unloads the old one, and the writer and the video model take turns on the GPU.
- **Nothing is shot twice.** Every scene is cached under a key of everything that defines it. Changing the music, the montage or the output format takes seconds; only the edited scene and its continuations are re-shot.
- **Checks after every scene.** Black frames, frozen video, a jump inside a scene, a drifting face. A serious problem is re-shot once with another seed, and the better take goes into the film. If the video worker crashes in the middle of a scene, the studio starts it again and shoots that scene once more.
- **Everything stays on your machine, unless you choose otherwise.** No accounts, projects are plain folders. If your card is too small or you want a long shoot done faster, the models can run on a rented cloud GPU while the studio and the projects stay here ([Cloud](#cloud-gpu)).

---

## What's inside

| Screen | What it does |
|---|---|
| **Home** | One form, top to bottom: **what you get** (a clip, a story, a cartoon or a photo brought to life, from what you give, or pick it yourself), **what it is about**, **who and what is in it** (actors and items from the Library, by button or with «@», a song, a photo, a video), **how it looks** (16:9, 9:16 or 1:1, 15 s to 10 min long, the look and the format), **what happens next** (a plan of six steps with their time, «Set up the plan»). There are two ways to start: «Make the video», and the studio goes through the steps by itself, or «Build on a canvas». The «Pro» mode adds the model and quality and more ways in: the clip's whole form, a beat clip, an actor from a photo, your own prompts. |
| **The video's screen** | Six steps in one ribbon: **Script → Cast → Places → Frames → Shooting → Montage**, each with its state («out of date», «waits for you»). The script shows by default as sentences: who · where · what happens · how it is shot; there is also a grid by episode, a big frame and the whole text. Every scene has «Own prompt»: write the model's prompt yourself. **Cast** is the casting: the picture model (Krea 2 by default) draws 4 tries at once and keeps them all, you approve one as the portrait, a try with two people or without a face is marked, quick edits (younger, shorter hair, smiling…) redraw on the same seed. **Places**: each has one picture, the scenes' frames are drawn inside it, and the place stays the same from scene to scene. «Fix distant faces» sharpens small faces after shooting (LTX 2.3 and Krea 2). «Branch» makes a copy of the video to try another take, model or edit. «Translate into English» shows every scene in English; the model still gets its own English prompt. |
| **Storyboard before the shoot** | Every first frame on one screen: «Keep», «Another frame», «In words», «Remove». «Watch with the music» shows order and rhythm before shooting. The studio's remarks, the shooting time, a trial scene and one «Shoot» button. |
| **Shooting and finish** | Shoots the scenes as a chain with a progress line and assembles the film with sound. If a scene cannot be shot, the video is built without it and «Reshoot these» shoots only the missing ones. You can lay your own track over it, or on LTX 2.3 shoot right to it. The output is as shot, 1080p / 4K (NVIDIA RTX Video), HDR10 (RTX TrueHDR) or 48 fps (RIFE). |
| **Review** | Every shot scene in one go, from the keyboard: take, reshoot, remove, leave a note at a second. Takes are compared side by side on one clock. |
| **Montage** | A timeline of the shot scenes: trim, split, copy, 0.5–2× speed, takes, transitions (flash, dissolve, through black), sound tracks, snapping to the beats, an «Over» lane for cutaways, **words on screen** in six styles (from the video's song or your own, with an .srt download), one colour for the film or your own LUT with its strength, vignette and film grain. One main button («Build video», then «Open the video»), a panel in tabs: Clip, Color, Sound, Words, Output. Export to **DaVinci Resolve** — an FCPXML timeline with its files. |
| **Release** | The files and words for posting: safe zones of TikTok, Reels and Shorts (approximate), a cover, title, description and hashtags, a copy evened to about −14 LUFS and a phone copy. The studio uploads nothing. |
| **Library** | Everything that carries over from one video to the next: videos, songs, actors, items, LoRA and looks. Videos have favourites, categories, tags, playlists and a trash ([Library](#library)). |
| **Graph** | A canvas of nodes: idea, hero, item, writer, prompt, photo, your own video, picture, scene, faces, video → video, frame, scene sound, LoRA, join, montage, track, music, output; for songs — song, clip writer, beat montage; and series and screenplay. «Make the video» runs the whole graph with stops. 19 ready graphs and 13 pieces. |
| **Build a graph** (experiment) | One form builds a canvas graph instead of the autopilot: a story, a clip, a beat clip, a film, an episode or any template with its inputs filled in. Then edit the graph or shoot it at once. |
| **Beat clip** | A clip cut to the beat from the drop of your song: pick «Beat clip» in «What you get» on the home page (or use the «Beat clip» template). The writer makes a pool of 16 short shots with a faceless hero, Krea 2 draws each one, the video model brings it to life, and the beat montage cuts to the beats: strobes, risers, hits. A vertical 9:16 video, a phone copy under 10 MB, a cover and text for posting. |
| **Series** | A mini-series in the graph: a «Series» bible (title, look, world, characters, «Previously») and a «Screenplay» (`NAME (how): line`, `— action`). «Expand into shots» makes a shot per line; the «Episode» template gives a ready start. |
| **Lab** | One scene by hand: a prompt by fields or free text, a start frame, LoRA, any model. «Shoot on all models to compare» compares them on the same prompt and seed. |
| **Search, journal and queue** | **Ctrl+K** searches videos and canvases, actors, items, LoRA, songs and pages and runs commands (open, create, free the video memory); the list of hotkeys is there too. The queue panel: the running job, what is waiting, the 50 recent ones with «Retry», and a notification. The **journal** keeps what was done across restarts, and the home page shows «While you were away». |
| **Settings** | Where the models run, the weights by role, where each file lies, downloads from Hugging Face (one at a time, resumable), LoRA folders, the writer's models, tool paths, defaults for a new video. |
| **Help** | Built into the app (the header button and «?» next to fields): a reference in both languages — screens, graph nodes, prompt format, models, settings — and 15 step-by-step scenarios: first run, a video from an idea, your own hero, a music video, editing and Resolve, the finish, fixing one scene, your own LoRA and more. |

The interface is fully bilingual (Russian / English): it starts in the system language, and the switch in the header changes it. The writer reads ideas and writes scene texts in any of 17 languages («Settings» → «General»: «Text language»); prompts for the video models are always English.

---

## Video models

| Model | Good for | Sound and voice | Scene up to | Draft / final, 16:9 | 5 s draft scene* |
|---|---|---|---|---|---|
| **MiniMax H3** | faces and acting; faces from photos (Ref2VA, up to 9 photos) | its own sound, spoken lines in the video's language | 15 s | 960×544 / 1344×768 | ≈ 95 s |
| **LTX 2.5** | fast scenes with sound; «arrive at a frame» (first + last frame) | its own sound, lines | 10 s | 1024×576 / 1280×704 | ≈ 29 s |
| **LTX 2.3** | music videos: shoots to your track, heroes sing; the hero's voice from a sample (ID-LoRA) | its own sound, lines | 10 s | 1024×576 / 1280×704 | ≈ 32 s |
| **WAN 2.2 5B** | picture only; Apache-2.0 | none | 5 s | 960×544 / 1280×704 | ≈ 120 s |
| **WAN 2.2 5B · FastWan** | the same, 8 steps instead of 20; its LoRA is an optional download by hand | none | 5 s | 960×544 / 1280×704 | ≈ 40 s |
| **Krea 2** (pictures from words, the default) | the hero's casting, places, the graph's «Picture» node | — | — | frame size | ≈ 3.5 s |
| **MOSS Image** (pictures from words, optional) | instead of Krea 2: much detail, the slowest to draw; does not work in the cloud | — | — | frame size | — |
| **FLUX.2 Klein** (pictures by reference and from words) | a scene's start frame from the hero's photo in the scene's place (drawn into the place's picture); «Picture» by up to five reference pictures | — | — | frame size | ≈ 5 s |
| **FLUX.3 Klein** (pictures by reference and from words, new) | the same, with the face closer to the photo; turned on in the settings, off by default | — | — | at frame size | ≈ 7 s |

\* Measured on an RTX 4080 16 GB with the model already in memory. The settings show this machine's own measurements.

Each model has its own LoRA folder: put a `.safetensors` there and it shows up in the lists. **Video → video** re-shoots a clip through LoRA that read the clip itself: IC-LoRA for LTX 2.5 and 2.3, and H3 Ref2VA. A matte LoRA gives the clip an alpha channel (WebM VP9 or ProRes MOV). The LTX 2.5 profiles include: remove the background, restore an old recording, fix an out-of-focus clip, colorize, day to night, remove people from the frame, a grey 3D blocking into a finished render (with a look picture) and SDR to an HDR master (HLG, 10-bit; for download only, the montage stays SDR). The Slow-Motion-Control LoRA gets a speed control in the graph. These LoRA are not shipped with the app.

**Pictures from words** (portraits, places, the hero's tries, the «Picture» node) are drawn by one of four models of your choice: Krea 2 (default), MOSS Image, FLUX.2 Klein or FLUX.3 Klein. Choose it in «Settings» → «General» or on a model's card; a «Picture» node can have its own.

**FLUX.3 Klein** is a new, less tried alternative to FLUX.2 Klein for pictures by reference: scene frames, hero tries, angles and the «Picture» node. The face comes out closer to the photo, but it draws about 1.7 times slower and keeps the reference's pose and clothes more often. FLUX.2 LoRA have no effect on it. Turn it on in «Settings» → «FLUX.3 Klein» → «Parameters»; FLUX.2 Klein is the default.

### Your own and compatible models

Only the official weights are installed, but any file of the same build shoots too: another quant, a fine-tune, a repack. Put the `.safetensors` into the folder of its kind (`diffusion_models`, `text_encoders`, `vae`, `checkpoints`, `loras`) and **Settings** lists it as «your own file» next to the official one; you can switch to it without a restart. The main weights of the video models and MOSS Image are known by the file's contents, so the name can be anything (except Ref2VA: keep «ref2va» in its name); other roles are known by the name. The chosen weights apply from the next run. `.gguf` files (the worker runs without ComfyUI-GGUF) and sharded diffusers folders do not load. H3 with «TURBO» in its name shoots without the turbo LoRA, LTX 2.3 with «distilled» in its name without the Distilled LoRA. The writer takes any chat GGUF; one with an mmproj beside it also sees photos.

---

## Models to download

Only the official weights, from the model authors or their official ComfyUI repacks. Each set is complete on its own: a model is offered only when all its files are in place. Sizes are from Hugging Face (GB = 10⁹ bytes). **Folder** is the subfolder of your weights folder (`H3_MODEL_ROOTS`), and every file can be downloaded in the settings.

**MiniMax H3** ([Comfy-Org/MiniMax-H3](https://huggingface.co/Comfy-Org/MiniMax-H3), the ComfyUI repack of [MiniMaxAI/MiniMax-H3](https://huggingface.co/MiniMaxAI/MiniMax-H3); the original is in diffusers shards that the worker does not load) — 44.4 GB

| File | Folder | GB |
|---|---|---|
| [`minimax_h3_fl2va_pruned_int8_convrot.safetensors`](https://huggingface.co/Comfy-Org/MiniMax-H3/blob/main/diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors) | `diffusion_models` | 21.0 |
| [`minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors`](https://huggingface.co/Comfy-Org/MiniMax-H3/blob/main/loras/minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors) (8 steps) | `loras` | 2.0 |
| [`qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors`](https://huggingface.co/Comfy-Org/MiniMax-H3/blob/main/text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors) | `text_encoders` | 15.7 |
| [`minimax_h3_video_vae_fp16.safetensors`](https://huggingface.co/Comfy-Org/MiniMax-H3/blob/main/vae/minimax_h3_video_vae_fp16.safetensors) | `vae` | 5.2 |
| [`minimax_h3_audio_vae_fp32.safetensors`](https://huggingface.co/Comfy-Org/MiniMax-H3/blob/main/vae/minimax_h3_audio_vae_fp32.safetensors) | `vae` | 0.6 |

**H3 Ref2VA**, faces from photos (the same repository, except the 768p LoRA, which comes from its authors, [lightx2v](https://huggingface.co/lightx2v/Minimax-h3-Turbo); the encoder and VAE are shared with H3) — 24.9 GB

| File | Folder | GB |
|---|---|---|
| [`minimax_h3_ref2va_pruned_int8_convrot.safetensors`](https://huggingface.co/Comfy-Org/MiniMax-H3/blob/main/diffusion_models/minimax_h3_ref2va_pruned_int8_convrot.safetensors) | `diffusion_models` | 21.0 |
| [`minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors`](https://huggingface.co/Comfy-Org/MiniMax-H3/blob/main/loras/minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors) (4 steps) | `loras` | 2.0 |
| [`minimax_h3_ref2v_turbo_8step_v1.1_768p_comfyui_bf16.safetensors`](https://huggingface.co/lightx2v/Minimax-h3-Turbo/blob/main/minimax_h3_ref2v_turbo_8step_v1.1_768p_comfyui_bf16.safetensors) (8 steps, for faces at the final size) | `loras` | 2.0 |

**The writer** ([ggml-org/gemma-4-E4B-it-GGUF](https://huggingface.co/ggml-org/gemma-4-E4B-it-GGUF), Apache-2.0) — 8.6 GB

| File | Folder | GB |
|---|---|---|
| [`gemma-4-E4B-it-Q8_0.gguf`](https://huggingface.co/ggml-org/gemma-4-E4B-it-GGUF/blob/main/gemma-4-E4B-it-Q8_0.gguf) | `llm` | 8.0 |
| [`mmproj-gemma-4-E4B-it-Q8_0.gguf`](https://huggingface.co/ggml-org/gemma-4-E4B-it-GGUF/blob/main/mmproj-gemma-4-E4B-it-Q8_0.gguf) (so it can see photos) | `llm` | 0.6 |

**Krea 2**, pictures ([Comfy-Org/Krea-2](https://huggingface.co/Comfy-Org/Krea-2)) — 19.0 GB

| File | Folder | GB |
|---|---|---|
| [`krea2_turbo_int8_convrot.safetensors`](https://huggingface.co/Comfy-Org/Krea-2/blob/main/diffusion_models/krea2_turbo_int8_convrot.safetensors) | `diffusion_models` | 13.5 |
| [`qwen3vl_4b_fp8_scaled.safetensors`](https://huggingface.co/Comfy-Org/Krea-2/blob/main/text_encoders/qwen3vl_4b_fp8_scaled.safetensors) | `text_encoders` | 5.2 |
| [`qwen_image_vae.safetensors`](https://huggingface.co/Comfy-Org/Krea-2/blob/main/vae/qwen_image_vae.safetensors) | `vae` | 0.3 |

**FLUX.2 Klein 4B**, pictures by reference ([Comfy-Org/Flux-2-Klein-4B](https://huggingface.co/Comfy-Org/Flux-2-Klein-4B), Apache-2.0; the text encoder comes from [Comfy-Org/z_image_turbo](https://huggingface.co/Comfy-Org/z_image_turbo)) — 13.7 GB

| File | Folder | GB |
|---|---|---|
| [`flux-2-klein-4b.safetensors`](https://huggingface.co/Comfy-Org/Flux-2-Klein-4B/blob/main/split_files/diffusion_models/flux-2-klein-4b.safetensors) | `diffusion_models` | 7.8 |
| [`qwen_3_4b_fp8_mixed.safetensors`](https://huggingface.co/Comfy-Org/z_image_turbo/blob/main/split_files/text_encoders/qwen_3_4b_fp8_mixed.safetensors) (Comfy-Org/z_image_turbo) | `text_encoders` | 5.6 |
| [`flux2-vae.safetensors`](https://huggingface.co/Comfy-Org/Flux-2-Klein-4B/blob/main/split_files/vae/flux2-vae.safetensors) | `vae` | 0.3 |

**FLUX.3 Klein**, optional in place of FLUX.2 Klein ([black-forest-labs/flux-3-image-klein-comfy](https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy), FLUX Kommunity License; the repository is gated: accept the license on the model page, add a Hugging Face token in the settings and download the file yourself — the installer does not; it takes its encoder from Krea 2 and its VAE from FLUX.2 Klein) — 5.8 GB

| File | Folder | GB |
|---|---|---|
| [`flux3-image-klein-int8-convrot.safetensors`](https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy/blob/main/diffusion_models/flux3-image-klein-int8-convrot.safetensors) | `diffusion_models` | 5.8 |

**MOSS Image**, optional in place of Krea 2 for pictures from words ([Comfy-Org/MOSS-Image](https://huggingface.co/Comfy-Org/MOSS-Image), Apache-2.0; the installer does not install it — download it in the settings; the VAE is FLUX.2 Klein's) — 15.2 GB

| File | Folder | GB |
|---|---|---|
| [`moss_image_sft_int8_convrot.safetensors`](https://huggingface.co/Comfy-Org/MOSS-Image/blob/main/diffusion_models/moss_image_sft_int8_convrot.safetensors) | `diffusion_models` | 5.4 |
| [`qwen3.5_9b_int8_convrot.safetensors`](https://huggingface.co/Comfy-Org/MOSS-Image/blob/main/text_encoders/qwen3.5_9b_int8_convrot.safetensors) | `text_encoders` | 9.7 |

**LTX 2.5** ([Lightricks/LTX-2.5](https://huggingface.co/Lightricks/LTX-2.5); gated: accept the license on the model page, then add a Hugging Face token in the settings) — 39.7 GB

| File | Folder | GB |
|---|---|---|
| [`ltx-2.5-22b-distilled-transformer-comfy-int8-convrot.safetensors`](https://huggingface.co/Lightricks/LTX-2.5/blob/main/diffusion_models/ltx-2.5-22b-distilled-transformer-comfy-int8-convrot.safetensors) | `diffusion_models` | 21.5 |
| [`gemma4-12b-with-proj-ltx-2.5-comfy-int8-convrot.safetensors`](https://huggingface.co/Lightricks/LTX-2.5/blob/main/text_encoders/gemma4-12b-with-proj-ltx-2.5-comfy-int8-convrot.safetensors) | `text_encoders` | 15.4 |
| [`ltx-2.5-video-vae-bf16.safetensors`](https://huggingface.co/Lightricks/LTX-2.5/blob/main/vae/ltx-2.5-video-vae-bf16.safetensors) | `vae` | 1.5 |
| [`ltx-2.5-audio-vae-bf16.safetensors`](https://huggingface.co/Lightricks/LTX-2.5/blob/main/vae/ltx-2.5-audio-vae-bf16.safetensors) | `vae` | 0.4 |
| [`ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors`](https://huggingface.co/Lightricks/LTX-2.5/blob/main/latent_upscale_models/ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors) | `latent_upscale_models` | 1.0 |

**LTX 2.3**, music videos — 42.3 GB

| File | Folder | GB |
|---|---|---|
| [`ltx-2.3-22b-dev-fp8.safetensors`](https://huggingface.co/Lightricks/LTX-2.3-fp8/blob/main/ltx-2.3-22b-dev-fp8.safetensors) (Lightricks/LTX-2.3-fp8) | `checkpoints` | 29.1 |
| [`gemma_3_12B_it_fp4_mixed.safetensors`](https://huggingface.co/Comfy-Org/ltx-2/blob/main/split_files/text_encoders/gemma_3_12B_it_fp4_mixed.safetensors) (Comfy-Org/ltx-2) | `text_encoders` | 9.4 |
| [`ltx_2.3_22b_distilled_1.1_lora_dynamic_fro09_avg_rank_111_bf16.safetensors`](https://huggingface.co/Comfy-Org/ltx-2.3/blob/main/split_files/loras/ltx_2.3_22b_distilled_1.1_lora_dynamic_fro09_avg_rank_111_bf16.safetensors) (Comfy-Org/ltx-2.3) | `loras` | 2.7 |
| [`ltx-2.3-spatial-upscaler-x2-1.1.safetensors`](https://huggingface.co/Lightricks/LTX-2.3/blob/main/ltx-2.3-spatial-upscaler-x2-1.1.safetensors) (Lightricks/LTX-2.3) | `latent_upscale_models` | 1.0 |

**WAN 2.2 5B** (Apache-2.0) — 18.1 GB

| File | Folder | GB |
|---|---|---|
| [`wan2.2_ti2v_5B_fp16.safetensors`](https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/blob/main/split_files/diffusion_models/wan2.2_ti2v_5B_fp16.safetensors) | `diffusion_models` | 10.0 |
| [`umt5_xxl_fp8_e4m3fn_scaled.safetensors`](https://huggingface.co/Comfy-Org/Wan_2.1_ComfyUI_repackaged/blob/main/split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors) | `text_encoders` | 6.7 |
| [`wan2.2_vae.safetensors`](https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/blob/main/split_files/vae/wan2.2_vae.safetensors) | `vae` | 1.4 |
| [`Wan2_2_5B_FastWanFullAttn_lora_rank_128_bf16.safetensors`](https://huggingface.co/Kijai/WanVideo_comfy/blob/main/FastWan/Wan2_2_5B_FastWanFullAttn_lora_rank_128_bf16.safetensors) (optional, for «WAN · FastWan»; not in the total) | `loras` | 0.7 |

The FastWan LoRA is a community repack ([Kijai/WanVideo_comfy](https://huggingface.co/Kijai/WanVideo_comfy)), so the installer does not install it: if you want the fast WAN, download it in the settings.

**Music and clip checks** — about 3 GB; the `.exe` installer fetches them, the scripts leave them to the first use

| What | Source | Size |
|---|---|---|
| Whisper large-v3 (a song's words) | [Systran/faster-whisper-large-v3](https://huggingface.co/Systran/faster-whisper-large-v3) | 3.1 GB |
| Demucs `htdemucs` (voice from music) | [adefossez/HTDemucs](https://huggingface.co/adefossez/HTDemucs), by Demucs itself | ~0.3 GB |
| WeSpeaker ResNet34 (is the voice the same) | [Wespeaker/wespeaker-voxceleb-resnet34-LM](https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM) | 25 MB |
| YuNet, SFace (faces and lips) | [opencv/opencv_zoo](https://github.com/opencv/opencv_zoo) | ~40 MB |

The minimum to shoot is **the writer and LTX 2.3**, about 51 GB; **MiniMax H3 is optional** (see [the H3 license note](#minimax-h3-is-optional)). All the installer's sets are about 211 GB. Style LoRA are never downloaded by the app: put your own into the model's LoRA folder.

---

## From an idea to a film

![The home page «What shall we shoot?»: one form — what you get, what it is about, who and what is in it, how it looks and what happens next](docs/screenshots/en/01-idea.png)

1. **Home.** «A girl in a red coat walks along the night embankment in the rain, stops by a lamp and smiles at the camera». The more concrete the place, light, clothes and ending, the more coherent the scenes. A 30 s video is 6 scenes of 5 s, on LTX 3 scenes of 10 s. Press «Make the video» and the studio goes through the steps by itself; by default it stops and asks you at the key steps (which hero to take and whether the storyboard before the shoot is right), or after every step, or never. At a stop the studio waits as long as you like, after a restart too.
2. **Script, cast and places.** The writer takes 20–30 s. Every edit is saved at once. Rewrite a scene, lock the good ones, add a new one or write your own prompt for it. «Update the story from this scene» rewrites only the scenes that no longer agree with your edit. In the cast you approve one try as the hero's portrait; in the places each has one picture.
3. **Frames and shooting.** Before shooting, the first frames of the new scenes are drawn. A 30 s draft takes about 10 minutes on H3 and 3.5–4 minutes on LTX. Before shooting you can open «Storyboard» and mark the frames, afterwards go through the video in «Review». You can stop after the current scene and continue later: what is shot stays in the cache. «Shoot the final» re-shoots the same scenes with the same seeds at the final size.
4. **Montage** (optional). Trim, reorder, transitions, a track, one colour, then «Assemble the video». Nothing is re-shot.
5. **Finish.** As shot, 1080p, 4K, HDR10 or 48 fps. Changing the output only reprocesses the film and never re-shoots it.
6. **Release** (optional). A cover, the words of the post and the files for posting. The studio sends them nowhere.

**The scene's camera.** A scene can have a shot size (seven, from extreme wide to detail), a lens, an aperture and an emotion. If a new scene has no picture of its own and the camera is set, the studio draws the first frame from these settings before shooting (you can turn this off). «Angles» draw the same moment from other viewpoints — from the side, from behind, from above, from below, close, wide: the one you pick becomes the first frame or a new scene.

![The video's screen: the steps, the scenes and the scene panel on the right](docs/screenshots/en/02-storyboard.png)

![Storyboard before the shoot: the frame large, marks on the scenes, the shooting settings and «Shoot»](docs/screenshots/en/14-storyboard-check.png)

![The finished video: the shot scenes, the output and the player](docs/screenshots/en/03-film.png)

![Review: the shot scenes in order, «Use it», «Shoot again», «Remove» and notes by the second](docs/screenshots/en/15-review.png)

![Release: what is missing, the cover and the words for the post](docs/screenshots/en/16-release.png)

---

## Music video from a song

![A music video's storyboard: the song's parts, the scenes cut to its bars](docs/screenshots/en/04-music-video.png)

Drop a song into the box on the main screen (the clip's whole form is under «More ways in» in the «Pro» mode). The song is analyzed in about a second: tempo, bars, quiet and loud parts, the chorus. The words are recognized with their timing: the voice is separated by Demucs, the words come from Whisper large-v3, about 40 s on the GPU. Scenes are cut to whole bars, about 3 s in loud parts and twice that in quiet ones. There are three kinds: **singing** (the face in close-up, only where the voice is), **performance** and **insert** (a detail without a face). The writer first writes a treatment (format, palette, a motif that grows towards the chorus), then the scenes.

**Song → clip** is the same in one button: drop the song into «What shall we shoot?», pick the piece (the whole song, the best minute, your own piece or 30 s; the piece's edges drag on the song's wave, on the bars, never shorter than 4 s) and press «Make the video», and one job runs the whole way (the song's analysis, the words, the treatment, the scenes, the singer's face, the shots, the face check with reshoots, the montage) to a finished clip; by default the studio stops at the key steps and waits for your answer; with «never» it does everything by itself. Singers push in or orbit so the face is held; about half of the scenes are inserts without a face, placed so that two of them never stand side by side while it can be helped. You can still open the storyboard afterwards and change anything.

LTX 2.3 hears its piece of the track and moves the lips to the voice, so it shoots music videos by default. Without a singer's photo, Krea 2 draws the singer from the writer's description, and the singing scenes start from that face. FLUX.2 Klein draws each new scene's start frame with that face, in the scene's place.

---

## Library

![Library: videos with categories, tags and favourites](docs/screenshots/en/17-library.png)

The «Library» button in the header. What you make once serves every video:

- **Videos and songs** — everything you have shot, and the songs uploaded or written for clips.
- **Order among videos** — favourites, categories, tags, playlists («Play all»), a trash; «Select» takes several at once (Shift — a range, Ctrl+A — all).
- **Actors** — a wall of portraits and a card for each: a person, an animal, a robot or a creature. A new actor comes from a photo, a description or the hero of a past video; FLUX.2 Klein draws a turnaround sheet (the face close up and the figure), tries show the same face in other looks. A character LoRA can be attached to an actor, and it comes into the video with them.
- **Items** — clothes and props from one photo (or from a description, then the picture model for words draws the photo). Clothes are put on the hero, a prop appears in the shot.
- **Looks** — the built-in ones and your own: your words and optionally a style LoRA.
- **LoRA** — a catalogue of the files in the model folders: type (style, character, motion), trigger, strength and what it is attached to.

You can call an actor or an item right in the idea's text with «@».

---

## Cloud GPU

An optional mode for when your card is too small or a long shoot should be faster. The studio, the projects and the montage stay on your computer; only the models (the video worker and the writer) run on a rented GPU server. Open the cloud chip in the header and choose where the models run:

- **RunPod** (Vast.ai is coming soon): paste your own API key (it stays on this computer, sealed with Windows DPAPI), pick a card and the model sets, press «Deploy». The studio rents the server and the disk with the models itself.
- **Your own server**: the address and the token of a worker you run yourself (https only for a remote machine).
- **«To PC» / «To the cloud»** in the header switches back and forth; the jobs are checked first.

What it costs, from our own tests (prices change, the panel shows the live ones before you confirm anything):

| | RunPod |
|---|---|
| Card used | RTX 5090 32 GB, about $1.19/h; RTX PRO 6000 96 GB, about $2.49/h |
| First deploy | about 7 min |
| 4 scenes of 5 s, final 1080p | 6 – 13 min, about $0.25 |
| Disk with the models | about $0.07 per GB a month |

A server that is not working costs nothing per hour: it **stops by itself** after the idle time you set (5, 15, 30, 60 min or never; 15 by default), and the models stay on the disk, so the next shoot starts it in about a minute. A failed deploy, a stalled download or a hung job also stops the server. Your key never goes to the server. Costs of the current run (time and sum) are in the header.

---

## Montage

![Montage: the player, the timeline with transitions and sound, the film's color](docs/screenshots/en/05-montage.png)

- One main button: «Build video», then «Open video». The panel is in tabs: Clip, Color, Sound, Words, Output.
- Drag the clip edges to trim. **S** splits at the playhead, **Ctrl+D** duplicates, speed is set per clip (0.5–2×, the sound keeps its pitch).
- A chain moves as one block, and the icon above each cut says whether it is seamless, a jump or a new scene.
- Transitions: cut, white flash (4 frames, the default into a loud part of a music video), dissolve, through black.
- Takes: if a scene has several, a clip can use any of them without changing the storyboard.
- **Over**, a lane for cutaways: a piece of another scene or take covers the picture on its stretch, while the sound and the length stay as they were.
- Sound: the scene's own sound with its volume per clip, your music track (volume, start, fades, «scene sound under it»), a «Sounds» lane for your files. The **beat magnet** snaps trims and sounds to the track's beats, and «Cuts on beats» moves every cut onto a beat. If the found beats are off, play the video and press **B** on the real beats: the found beats move and stretch onto your taps.
- **Words on screen**: a «Words» lane and a tab of styles — Clean, Poster, Plate, Marker, Cinema, Neon. The words come from the video's song or are typed by hand and are burnt in at the build; the .srt is a separate download.
- Color: «As shot», «Film», «Warm», «Cold», «Teal and orange», «Black and white» or your own `.cube` LUT, with its strength, a vignette and film grain; «Before / after» shows the picture with and without the color. «Match scenes' color» evens out color and contrast across the film.
- **Ctrl+Z / Ctrl+Y** for any edit. The player plays the montage in the browser with the transitions and the sound.
- **For DaVinci Resolve:** an FCPXML timeline with the files it plays, in a folder you choose. Scenes not shot yet become named gaps of their length.

---

## Graph

![The graph: prompts, frames, scenes, the join and the output on one canvas](docs/screenshots/en/06-graph.png)

A storyboard is one chain of scenes. The graph is a canvas where scenes, pictures, sound and outputs connect any way you like: two videos from shared scenes, a scene that starts from a frame in the middle of another, a voice from one scene given to the hero in another, one LoRA style over a whole chain. Each node does one thing, ports of the same type connect, and only what the outputs need gets shot. A graph has its own model (H3, LTX or WAN), and a scene can have its own.

**What a graph is made of**

| Node | What it does |
|---|---|
| **Idea**, **Hero**, **Writer** | The idea and the heroes' looks go to the Writer: it writes the scenes, and «Expand into scenes» builds prompts, scenes, a join and an output from them |
| **Prompt** | The text for the model, whole or by fields as in the Lab; «Lines» is who says what |
| **Photo**, **Picture** | Your own shot, or a picture drawn by a picture model: from a prompt — Krea 2, MOSS Image or FLUX.2 / FLUX.3 Klein, from references — FLUX.2 / FLUX.3 Klein, up to five: for example two people, their clothes and the place |
| **Your own video** | Your video (mp4, mov, webm, mkv, up to 500 MB, a piece of up to 180 s) as a clip for «Video → video», joins and the beat montage |
| **Item** | A thing from the Library: clothes for the hero or a prop in the shot |
| **Scene** | Shoots the prompt with the chosen model; starts from a frame, ends at a frame (LTX), takes with different seeds |
| **Frame**, **Scene sound** | A frame from any moment of a shot scene; its sound, so the hero speaks with the same voice elsewhere |
| **Faces** | Sharpens small far faces in a shot scene and keeps them the same from frame to frame (LTX 2.3 and Krea 2) |
| **Video → video** | Reshoots a clip through LoRA that read the clip itself: another angle, a 3D render, no background |
| **LoRA** | One LoRA set over several scenes; any scene can be disconnected |
| **Join**, **Montage** | Scenes in order, or a timeline with trims and transitions |
| **Track**, **Music** | Your file over the video: volume, start, «scene sound under it» |
| **Output** | The finished video: size, 1080p / 4K / HDR, 48 fps; a graph may have several |
| **Note**, **Group** | To keep a big canvas readable |

A node's unused inputs are folded away, and the cards switch between «Preview» (with pictures) and «Compact». «Picture» can put a look together from separate pieces: the first reference is the person, the rest are clothes. Checks are built into the nodes: a «Scene» with a fault (black frames, frozen video, a jump, the wrong face, a singer who does not move) is shot again and the best take is used, and a «Picture» with the hero's face is drawn in several variants, keeping the likest.

**Build a graph** (experiment) is its own item in the header: one form (what it will be, what about, who and what is in the frame, how it looks) builds such a graph for you. Open and edit it, or shoot it at once.

**Make the video on the canvas.** One button above the canvas writes the script, draws the frames and shoots. It stops after the script and after the frames (you can turn that off), and «Continue» goes on from what is ready.

**Templates**

![Canvas gallery: built-in and your own templates](docs/screenshots/en/graph-templates.png)

«Templates» on the canvas opens the «Canvas gallery» with search and tags, showing what to give, which models are used and how long your graphics card will work. It has two shelves: **ready graphs** (19) and **pieces** (13) that connect to the selected node. Any graph of yours can also be saved as a template and moved as a JSON file.

| Ready graph | What for |
|---|---|
| Story | An idea and a hero → the writer → a finished video |
| Shot by shot | Photos of a person and a place → a frame per scene → a video |
| Animate a photo | Your photo is the first frame, the prompt says what happens next |
| Dialogue | Two people talk, each with their own face from a photo |
| Try-on | A person, the pieces and a place in one video |
| Fashion walk | A vertical fashion clip: five looks on one person |
| Item ad | A thing from the Library: close-up, in hands, in a place |
| A clip to a song | A clip in parts: scenes on the song's bars |
| Beat clip | A clip to the drop of a song, 3 s shots |
| Photos on the beat, Your footage to the beat, Looks on the beat | Your photos, videos or looks cut to a song (little tried with different songs of your own) |
| A looping cover for a track | A seamless loop from a picture drawn from words, plus your track (LTX) |
| Before and after | A «before» photo turns into «after» (LTX) |
| A bridge between two videos | A transition between two of your videos (LTX) |
| Remake your own video | Another person or another look through «Video → video»; needs a suitable LoRA |
| Remaster your video | Restores an old or murky video; needs the Restore LoRA for LTX 2.5 |
| One scene, three styles | One text with three of your LoRA in a row |
| Episode | An episode from a screenplay: a shot per line |

Pieces: another angle, continue a scene, short and long, arrive at a frame, two endings, one face, fix faces, an item in the hands, loop, your style (LoRA), picture → scene, three takes, two in one frame. LoRA for «Video → video» and styles are not shipped.

**Three examples**

![Two endings: shared scenes and two branches to two outputs](docs/screenshots/en/graph-two-endings.png)

*Two endings.* Scenes 1 and 2 are shared; two different third scenes branch off the second, each with its own join and output. The shared scenes are shot once, and rewriting either ending reshoots only that ending.

![A clip to your own track: scenes, a join, the track and music before the output](docs/screenshots/en/graph-music-video.png)

*A clip to your own track.* Three scenes with their prompts go into a join; «Track» is your file, «Music» lays it over and mutes the scene sound; «Output» gives 1080p at 48 fps. Swap the prompts and the track and it is your clip.

![Picture → scene: Krea 2 draws the frame, the scene brings it to life](docs/screenshots/en/graph-picture-start.png)

*Picture → scene.* «Picture» draws the first frame from its own prompt in a few seconds, so you can reroll until you like it; «Scene» starts from it and animates it by a second prompt. The frame and the motion are chosen separately.

---

## Lab

![The lab: one scene by hand on any model](docs/screenshots/en/07-lab.png)

One scene by hand, outside any film: a prompt by fields (style, place, who, action, camera, sound, lines) or as one text, a start frame, LoRA and any model. The writer turns a description in your language into the chosen model's English prompt, and «Shoot on all models to compare» compares H3, LTX and WAN on the same prompt and seed. Presets cover the usual cases: bring a photo to life, a line to the camera, a dialogue, a dance for a music video, nature, a 3D cartoon, old film and more.

## Settings and models

![Settings: model weights by role, downloads and folders](docs/screenshots/en/08-models.png)

The gear in the header. **General** — who draws pictures from words, the video models' weights, the engine's fast attention, folders and tools, the writer's model and context, the language, the defaults of a new video (models, format, length, quality). **Where the models run** — this computer or a server. Then a card per model: about it, the weights by role (where each lies or would go, its size and source on Hugging Face), parameters and its LoRA. Downloads run in the background, one file at a time, and resume after a stop; a file put into the folder by hand shows up by itself. The measured speed on this machine is here too, and in the desktop app an «Add model sets» button.

---

## Built with

Remiqora Video is the UI, the writer's prompts, the storyboard, the render pipeline and the montage on top of third-party engines and models. None of them is vendored into this repository:

| Project | What's used | License |
|---|---|---|
| [ComfyUI](https://github.com/comfyanonymous/ComfyUI) (core only) | The engine for every video model, Krea 2, MOSS Image and FLUX.2 / FLUX.3 Klein, imported as a library by our own worker at a pinned commit (`engine/core.txt`); no ComfyUI server, frontend or custom nodes | GPL-3.0 |
| [MiniMax H3](https://huggingface.co/MiniMaxAI/MiniMax-H3) (ComfyUI repack: [Comfy-Org/MiniMax-H3](https://huggingface.co/Comfy-Org/MiniMax-H3)) | Video with sound, Ref2VA | MiniMax H3 Community License |
| [LTX 2.5](https://huggingface.co/Lightricks/LTX-2.5) / [LTX 2.3](https://huggingface.co/Lightricks/LTX-2.3) | Video with sound, music videos, ID-LoRA, IC-LoRA | LTX-2 Community License |
| [WAN 2.2 5B](https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged), [FastWan](https://huggingface.co/Kijai/WanVideo_comfy) (optional) | Video without sound | Apache-2.0 |
| [Krea 2](https://huggingface.co/Comfy-Org/Krea-2) | Pictures from words | Krea 2 Community License |
| [MOSS Image](https://huggingface.co/Comfy-Org/MOSS-Image) (optional) | Pictures from words instead of Krea 2 | Apache-2.0 |
| [FLUX.2 Klein 4B](https://huggingface.co/Comfy-Org/Flux-2-Klein-4B) | Pictures by reference: scene start frames, places | Apache-2.0 |
| [FLUX.3 Image Klein](https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy) (optional) | Pictures by reference in place of FLUX.2 Klein | FLUX Kommunity License |
| [Minimax-h3-Turbo](https://huggingface.co/lightx2v/Minimax-h3-Turbo) | 8-step LoRA for Ref2VA at 768p | Apache-2.0 |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) (or [LM Studio](https://lmstudio.ai)'s signed engine) | The writer's local server | MIT |
| [Gemma 4 E4B](https://huggingface.co/ggml-org/gemma-4-E4B-it-GGUF) | The default writer (any GGUF works) | Apache-2.0 |
| [Demucs](https://github.com/adefossez/demucs), [faster-whisper](https://github.com/SYSTRAN/faster-whisper) | A song's voice and words, a scene's voice | MIT |
| [OpenCV](https://opencv.org) YuNet / SFace, [WeSpeaker](https://github.com/wenet-e2e/wespeaker) | Clip checks: faces, lips, voice similarity | Apache-2.0 / CC-BY-4.0 (model) |
| [RIFE](https://github.com/nihui/rife-ncnn-vulkan) (ncnn-vulkan) | 48 fps | MIT |
| [NVIDIA RTX Video SDK](https://developer.nvidia.com/rtx-video-sdk) | 1080p / 4K (VSR) and HDR10 (TrueHDR), through our small pipe tool `rtx_vsr` | NVIDIA proprietary license |
| [FFmpeg](https://ffmpeg.org) | Assembly, sound, encoding | LGPL / GPL |
| [FastAPI](https://fastapi.tiangolo.com), [Vue 3](https://vuejs.org), [Vue Flow](https://vueflow.dev), [PyTorch](https://pytorch.org) | Server, page, graph canvas, engine runtime | MIT / BSD |

---

## License & liability for generated content

Remiqora Video's own code (this repository) is licensed under [GPL-3.0](LICENSE), the same as the ComfyUI core it runs. The license covers the app only. It does not cover a *video* you make with it: the videos come from third-party models, so:

- **The author of Remiqora Video takes no responsibility** for what you make with it or how you use it afterwards, commercially or not, published or private.
- **Local laws are your responsibility.** Some models, MiniMax H3 among them, may be banned or restricted in some countries. The installer and the settings download the weights straight from the rights holders' pages on Hugging Face; Remiqora Video does not host or distribute them. Before installing or using a model, make sure it is legal where you live. The author takes no responsibility for installing or using any model where it is prohibited.
- **Real people need their consent.** Don't make or share videos of a real person (a face from a photo, a voice from a sample) without their permission, and don't make anything illegal.
- **A generated video falls under the license of the model that made it.** The licenses differ:
  - **MiniMax H3**: the MiniMax H3 Community License. Read its terms before any commercial use. See the note below.
  - **LTX 2.5 / 2.3**: the LTX-2 Community License, free for companies with under US $10M annual revenue.
  - **WAN 2.2 5B**: Apache-2.0, commercial use allowed.
  - **Krea 2**: the Krea 2 Community License.
  - **MOSS Image**: Apache-2.0.
  - **FLUX.2 Klein 4B**: Apache-2.0, commercial use allowed.
  - **FLUX.3 Klein** — FLUX Kommunity License; read its terms on the model page.
  - **The writer** writes only text; check the license of the GGUF model you use.
### MiniMax H3 is optional

The MiniMax H3 Community License **does not apply in the United States, the European Union, the United Kingdom and South Korea**. H3 stays installable everywhere, but only after you accept the statement «the MiniMax H3 license does not apply in the US, the EU, the UK and South Korea; by installing H3 you are responsible for complying with its terms; the author of Remiqora Video bears no responsibility». If you live there, do not use H3: the studio works without it (LTX 2.5 / 2.3 and WAN 2.2 5B shoot, Krea 2 and FLUX.2 Klein draw), and the installer's **Minimum** profile does not include it. Only faces from photos (Ref2VA) need H3. The license also asks that «MiniMax H3» stays visible in the interface where the model is used. This is a summary, not legal advice: the license text on the model's page is what counts.

- Before publishing or monetizing a video, **check the current terms on the model's page**: they belong to the model's rights holder and can change independently of this repository.
- The NVIDIA RTX Video SDK files are NVIDIA's property under NVIDIA's license, not this repository's. They are never committed here.
- Remiqora Video is provided "as is", without warranty of any kind.
- **Attribution:** if you fork or build on this code, keep the credit: a link to this repository and to Nikolay Cherkashin ([inikolax](https://github.com/inikolax)) as the original author. GPL-3.0 also requires keeping the copyright and license notices and publishing the source of your version if you distribute it.

---

## 📦 Installation

Requirements: **Windows 11**, an **NVIDIA RTX GPU with 16 GB** of video memory (tested on an RTX 4080 16 GB, 62 GB RAM, driver 617), and room for the weights. The minimum set (the writer and LTX 2.3) is about 51 GB, all the sets about 211 GB ([Models to download](#models-to-download)).

There are two ways to install, as in Remiqora: the `.exe` installer or the scripts from source. Both download **only the official weights** of the model authors (or Comfy-Org's official ComfyUI repacks) from one list, [`install/manifest.json`](install/manifest.json). Your own files (other quants, fine-tunes) go into the models folder and are picked in **Settings**.

Model sets:

| Set | What it gives | Size |
|---|---|---|
| H3 | The main video model (official, with its 8-step turbo LoRA) | 44 GB |
| Writer | Gemma 4 E4B and llama.cpp: prompts, lines, storyboards | 9 GB |
| Krea 2 | Pictures: the heroes' casting, places, «Picture» from a prompt | 19 GB |
| FLUX.2 Klein | Scene start frames from the hero's and the place's pictures; «Picture» by reference | 14 GB |
| Ref2VA | Heroes' faces from a photo (with H3) | 23 GB |
| Ref2VA 768p | Faces from photos at the final size (on top of Ref2VA) | 2 GB |
| LTX 2.5 | The second video model; needs a Hugging Face token and its license accepted | 40 GB |
| LTX 2.3 | Music videos to a finished track | 42 GB |
| WAN 2.2 5B | A fast model without sound | 18 GB |

H3 is not ticked in advance. Picking H3 or Ref2VA adds a separate «I have read and accept» for the statement above. The same acceptance is asked in «Add model sets» in the settings and in the cloud panel; `setup_models.ps1` asks «y/N» (`-AcceptH3` for unattended runs), `tools\install_models.py` needs `--accept-h3`, and the server refuses H3 without it. The default video model is the first installed one (H3, LTX 2.5, LTX 2.3, WAN).

Profiles: **Minimum** (the writer and LTX 2.3, ~51 GB, no Hugging Face token needed), **H3** (H3 and the writer, ~53 GB), **Pictures and faces** (+ Krea 2, FLUX.2 Klein and Ref2VA, ~111 GB), **Everything** (~211 GB). The installer always adds the engine (~6 GB), Whisper and Demucs for song words, the clip checks' models, RIFE and RTX Video; the scripts install the engine and leave the rest to the first use.

### Way 1: the installer

![The installer: the computer check and the profiles (Minimum, H3, Pictures and faces, Everything) with the sets under them](docs/screenshots/en/09-installer.png)

![The installer: downloading the engine and the sets, with pause and resume](docs/screenshots/en/10-installer-download.png)

**Download:** [Remiqora-Video-Setup-0.5.0.exe](https://github.com/inikolax/remiqora-video/releases/download/v0.5.0/Remiqora-Video-Setup-0.5.0.exe) (v0.5.0, pre-release; SHA-256 sums on the [Releases](https://github.com/inikolax/remiqora-video/releases) page).

`Remiqora-Video-Setup-<version>.exe` installs per user, without administrator rights. On the first start the wizard:

1. checks the graphics card, the driver (580 or newer), disk space and the connection;
2. offers a profile or sets one by one, links to their licenses, and the folders: the app's (`%LOCALAPPDATA%\RemiqoraVideo` by default) and the models'. «Add a folder» connects weights already downloaded for ComfyUI, Comfy Desktop or Remiqora: files matching by name and size are not downloaded and stay where they are;
3. downloads uv, Python 3.13 from python.org (signed), FFmpeg, the ComfyUI core, the environments from their lock files, llama.cpp, RIFE and the picked sets itself, with pause, resume and sha256 checks. A set that fails does not stop the others: «Try again» continues where it stopped;
4. opens the app in its own window. Later starts go straight into the app; missing sets are added with «Add model sets» in **Settings**.

To build the installer: `cd frontend && npm ci`, then `cd desktop && npm ci && npm run dist` → `desktop\dist\Remiqora-Video-Setup-<version>.exe`. RTX Video goes inside when `tools\rtxvsr\build.ps1 -SdkDir <NVIDIA RTX Video SDK folder>` has been run first (VS 2022 Build Tools and the CUDA Toolkit needed). The installer is not signed: Windows shows a SmartScreen warning.

### Way 2: from source

```cmd
install.bat
```

On a new machine it first runs `setup_prereqs.bat`, which checks for Git, uv, Python 3.13, Node.js and FFmpeg and installs the missing ones with winget. Then close the window, open a new one and run `install.bat` again. Install the NVIDIA driver yourself from [nvidia.com/drivers](https://www.nvidia.com/drivers).

`setup_models.bat` then asks for the models folder (a path, `B` for a folder picker, Enter for the default). An existing ComfyUI or Comfy Desktop folder works: the files stay in place and the path goes into `.env`. The script pins the ComfyUI core, creates the environments from the lock files, checks PyTorch/CUDA and finally offers a model profile. Switches:

- `-Profile minimum|h3|faces|all` or `-Sets h3,writer,krea,flux2,ref2va,ref2va768,ltx25,ltx23,wan` — no questions asked;
- `-Find "D:\ComfyUI\models"` — more folders with downloaded weights;
- `-SkipWeights` — no models; `-DryRun -ModelsDir <folder>` — only check the folder choice.

Running it again skips what is done and resumes what is not. For LTX 2.5 put a Hugging Face token into `data\hf_token` (or set `HF_TOKEN`) and accept the license on the model's page. The scripts do not install llama.cpp for the writer: put a build into `tools\llama` or install LM Studio.

### Running from source

```cmd
dev.bat
```

Builds the page (served at [http://127.0.0.1:8810](http://127.0.0.1:8810) too), starts the API on port 8810 and the Vite development page at [http://127.0.0.1:5173](http://127.0.0.1:5173). Frontend edits hot-reload in the browser; Python edits restart the API automatically. An active shoot is interrupted when the API restarts. The video worker starts by itself on the first shot (log: `data\h3worker.log`). Close the «Remiqora API» and «Remiqora UI» windows to stop the development servers.

### Models after the install

Open **Settings** (the gear in the header). For every model it shows the files it needs, where they lie or would go, and a link to Hugging Face. **Download** fetches them in the background, one at a time, and resumes a stopped download. You can also put files into the folders by hand, and they show up by themselves. A Hugging Face token is needed only for gated repositories (LTX 2.5: accept its license on the model page first).

**The writer** needs `llama-server` and any GGUF model. The server is looked for in `LLAMA_SERVER_BIN`, then in `tools\llama`, then in an installed **LM Studio** (its signed CUDA engine). GGUF files are looked for in LM Studio's download folder and in `LLM_DIRS`. The default writer is Gemma 4 E4B.

**LoRA** are never downloaded: put `.safetensors` into the model's LoRA folder (they are listed in the settings).

### Smart App Control

On a clean Windows 11 install, Smart App Control may switch itself on after a few days of evaluation. Then it blocks unsigned files that Microsoft's cloud does not know. Right now it hits torch's DLLs, llama.cpp releases and Python builds from uv or conda for many people ([ComfyUI #15117](https://github.com/Comfy-Org/ComfyUI/issues/15117), [PyTorch #199711](https://github.com/pytorch/pytorch/issues/199711), [llama.cpp #30258](https://github.com/ggml-org/llama.cpp/issues/30258)). Remiqora Video uses signed builds where they exist (python.org Python, LM Studio's engine) and explains what to do when the writer's server is blocked. If something is still blocked (Code Integrity events 3033 / 3077 in the Event Viewer, WinError 4551 or 0xC0E90002):

- wait and try again: a file sometimes gains reputation within an hour or a day;
- or turn Smart App Control off: Windows Security → App & browser control → Smart App Control. Since the April 2026 update it can be turned back on without reinstalling Windows.

---

## ⚙ Configuration (.env)

The installer writes the selected model directory into `.env`. Paths and folders can also be changed in **Settings**: they are saved to `data\settings.json` and apply without a restart. To configure manually, set at least the weights folder:

```ini
H3_MODEL_ROOTS=D:\models\comfyui          # the weights of every model; ; separates several
LORA_DIRS=D:\models\loras\h3
LTX23_LORA_DIRS=D:\models\loras\ltx23
LTX25_LORA_DIRS=D:\models\loras\ltx25
LLM_DIRS=D:\models\llm
RTX_VSR=D:\tools\rtxvsr\rtx_vsr.exe
RIFE_BIN=D:\tools\rife\rife-ncnn-vulkan.exe
```

- `H3_MODEL_ROOTS`: folders with `diffusion_models`, `text_encoders`, `vae`, `loras`, `checkpoints`, `latent_upscale_models`. Every model's weights are looked up there.
- `H3_UNET`, `LTX25_UNET`, `KREA_UNET` and the like: file names by role, also chosen in the settings.
- `WAN_LORA_DIRS`, `KREA_LORA_DIRS`, `MOSS_LORA_DIRS`, `FLUX2_LORA_DIRS` — LoRA folders for WAN, Krea 2, MOSS Image and FLUX.2 Klein.
- `PIC_REF_MODEL=flux3` — draw by reference with FLUX.3 Klein (`flux2` by default; the settings have the same switch).
- `COMFY_DIR`, `COMFY_PYTHON`: the engine. By default it is our own `engine\` from `install.bat`; Comfy Desktop's is the fallback.
- `LLAMA_SERVER_BIN`, `LLM_DIRS`, `LLM_MODEL`, `LLM_CTX`: the writer.
- `FFMPEG`, `FFPROBE`, `RIFE_BIN`, `RTX_VSR`: the tools. ffmpeg on PATH is enough.
- `HOST`, `PORT`: `127.0.0.1:8810` by default. The app has no authentication, so do not expose it outside a trusted network.

The full list with comments is in [`.env.example`](.env.example) and in the app's help («Settings in .env»).

---

## Known limitations

- Windows and NVIDIA only. 16 GB of video memory is the target: LTX peaks at 15.7 GB and keeps the rest in Windows' shared memory.
- The writer and a video model do not fit in video memory together, so they take turns. After the writer, the video model loads again, which takes up to half a minute.
- Every scene composes its own music. For one melody across the film, put your own track on top and switch on «No music in the scenes, only sounds».
- Only H3 keeps faces from photos (Ref2VA). LTX and WAN keep a face through the description and the start frame.
- MOSS Image does not work in the cloud yet. The engine the installer sets up is fine; your own ComfyUI core must be 0.47 or newer.
- «Build a graph» is an experiment, and FLUX.3 Klein is new and less tried: expect rough edges.
- With people in the frame, chains are kept short (the face drifts over long continuations).
- 1080p / 4K through RTX Video and HDR10 need `rtx_vsr` with NVIDIA's RTX Video SDK files. They are not in git: the installer carries them, from source `tools\rtxvsr\build.ps1` builds them.
- Without NVIDIA RTX Video (another GPU, or a build without its files) 1080p / 4K are scaled by ffmpeg (lanczos) instead, and there is no HDR10.
- The installer is not signed yet: Windows shows a SmartScreen warning ("More info" → "Run anyway"), and Smart App Control may block unsigned files (see above).
- Kaspersky may restrict the unsigned installer: it then stops with «NSIS Error — Error writing temporary file». Running it as administrator or allowing it in Kaspersky helps.
