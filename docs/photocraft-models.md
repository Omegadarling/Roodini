# Model files for your own ComfyUI (PhotoCraft)

Roodini for PhotoCraft can use a ComfyUI that you set up yourself, on this computer or on another one. This page says which files go where. For the models Roodini downloads for you, open **Settings › Manage models**, or see [Models and their licenses](models.md#models-and-their-licenses).

[Connect it first](../photocraft/README.md#help-computers): start ComfyUI yourself, then choose **Local ComfyUI** for this computer, or add the other one by its address. Roodini then lists every model whose files and nodes it finds there. Picking the folder with **I already have ComfyUI** is not enough: that way Roodini offers only the models in **Settings › Manage models**. If one is missing from a tool’s list, check its files, its nodes, and whether **Settings › Manage models** hides it.

| Model | Select | Remove | Edit, Expand | Generate |
| --- | --- | --- | --- | --- |
| [WeVisOne-VL](#wevisone-vl) | ✓ | shadows | | |
| [LaMa](#lama) | | ✓ | | |
| [RORem](#rorem) | | ✓ | | |
| [FLUX 3 Image Klein](#flux-3-image-klein) | | ✓ | ✓ | ✓ |
| [Qwen Image 2.1](#qwen-image-21) | | Lightning | Edit | ✓ |
| [FIBO 2.0](#fibo-20) | | Dev | ✓ | ✓ |
| [MiniMax H3 Image](#minimax-h3-image) | | ✓ | Edit | ✓ |
| [Ideogram 4.6 Dev](#ideogram-46-dev) | | ✓ | | ✓ |
| [MOSS AnyPaint](#moss-anypaint) | | ✓ | Edit | |
| [MOSS Image](#moss-image) | | | | ✓ |
| [SDXL](#sdxl) | | | Edit, registered files | registered files |

**A good set for Automatic:** WeVisOne-VL for Select and shadows, FLUX 3 and RORem for Remove, Qwen and FIBO for Edit, FIBO or FLUX 3 for Expand. Expand on your own ComfyUI needs one of those last two. Most of these models want a graphics card with 24 GB of memory. In Generate, **Automatic** appears with Ideogram 4.6 Dev and one other model: it takes Ideogram for lettering and layouts, and the other one for the rest. Put the words to print in quotes, and read Ideogram’s license first.

**Before you use them for paid work:** of this set, only WeVisOne-VL and RORem allow that without a limit. FIBO and Qwen Image 2.1 do not allow it, and FLUX 3 and Ideogram only for smaller companies. MiniMax H3 may not be used in every country. Each section below names the license.

**What each one draws at.** FIBO, MOSS, SDXL and RORem draw at about 1 megapixel or less. So does Qwen in Edit and Remove; in Generate it goes up to 1.8. FLUX 3 and Ideogram draw at up to 4, MiniMax H3 at about 4, and LaMa at up to 1,536 pixels on the long side. Larger areas are enlarged to fit.

<a id="how-far-an-edit-reaches"></a>**How far an edit reaches.** Outside the selection your picture stays as it is, but for a narrow rim: where the selection follows an object, an edit reaches past it by about 2% of its width on each side, so that no line of the old object is left. A box that you drew stays exact. So does every selection once **Auto-feather** is off in **Settings › Generation**.

## WeVisOne-VL

Select’s model. It also finds shadows and reflections for Remove.

Use ComfyUI 0.45 or newer, which has the [WeVisOne-VL Detect node](https://github.com/Comfy-Org/ComfyUI/pull/17632). Put a [Comfy-Org WeVisOne-VL encoder](https://huggingface.co/Comfy-Org/WeVisOne-VL/tree/135355350443103e34089dd39264fe0651691929/text_encoders) in `models/text_encoders`. Use the ComfyUI conversion, which includes the mask decoder. The 4B BF16 file is 9.7 GB; Roodini also finds the 2B and INT8 files by their names.

To run Select on a second graphics card of this computer, put a `selection-engine.json` in Roodini’s folder with `port`, `python`, `comfy_dir` (it holds `main.py`), `data_dir` (it holds `models`) and `cuda_device`. **Choose a computer for each tool** then offers **This computer, for Select**.

## LaMa

Install [ComfyUI-RMBG](https://github.com/1038lab/ComfyUI-RMBG). Its LaMa Remover uses `models/RMBG/Lama/big-lama.pt` and can download that file (about 206 MB) the first time.

## RORem

Take the files from [RORem](https://huggingface.co/LetsThink/RORem/tree/22d02de974c8dc92c717cd3431f8b0fe0eeecc3b) and give them these names. They may sit in subfolders.

| Downloaded file | ComfyUI model path |
| --- | --- |
| `unet/diffusion_pytorch_model.safetensors` | `models/diffusion_models/RORem-unet.safetensors` |
| `text_encoder_2/model.safetensors` | `models/text_encoders/RORem-clip-g.safetensors` |
| `vae/diffusion_pytorch_model.safetensors` | `models/vae/RORem-sdxl-vae.safetensors` |
| Standard [CLIP-L](https://huggingface.co/comfyanonymous/flux_text_encoders/blob/main/clip_l.safetensors) | `models/text_encoders/clip_l.safetensors` |

## FLUX 3 Image Klein

FLUX 3 Image Klein edits the selection in 16 steps. The selection is grayed in the picture the model sees, and the area outside it is protected, but for a [narrow rim](#how-far-an-edit-reaches). Write an instruction, such as “change the sign to bright green.” It works at up to about 4 megapixels. In Edit it takes no reference pictures, in Generate up to four. In blind ratings its edits scored lower than Qwen and FIBO (2.1 of 5 stars; it often changed too much).

In Remove it is the best-rated method on selections covering 1% of the picture or more (3.9 stars on 46 pictures, against 3.2 for RORem). Removal keeps the original surroundings fixed while the model fills the selection, so the repair matches them. It takes about 35 s on a recent NVIDIA GPU, or about a minute on large selections. **Automatic** uses it once a selection covers 1% of the picture, with RORem beside it, and often shows it first. Ideogram can go first on a broad subject, RORem on a thin one.

It needs a ComfyUI build with native FLUX 3 Klein support (the `ReferenceMultiLatent` node and the `flux3` text-encoder type) and an NVIDIA GPU that runs NVFP4 models. Accept the license on the [model page](https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy), then put the three files in a `FLUX-3-Image-Klein` subfolder of each model folder. Roodini only offers the model when all three are found at these paths.

| ComfyUI model path |
| --- |
| `models/diffusion_models/FLUX-3-Image-Klein/flux3-image-klein-nvfp4.safetensors` |
| `models/text_encoders/FLUX-3-Image-Klein/qwen3vl_4b_bf16.safetensors` |
| `models/vae/FLUX-3-Image-Klein/flux2-vae.safetensors` |

Its FLUX Kommunity License limits commercial use of the output to companies under US$5M annual revenue.

## Qwen Image 2.1

Qwen 2.1 uses `qwen3vl_8b_fp8_scaled.safetensors` in `models/text_encoders` and `qwen_image_2.1_vae_bf16.safetensors` in `models/vae`. Put one or both diffusion checkpoints in `models/diffusion_models`.

| Model | Diffusion filename | Sampler |
| --- | --- | --- |
| Qwen Image 2.1 | `qwen_image_2.1_bf16.safetensors` | 25 Euler steps at CFG 1 |
| Qwen Image 2.1 Lightning v2 RL | `qwen_image_2.1_lightning_v2_rl_bf16.safetensors` | Four Euler steps using the published sigma schedule |

The Qwen Image 2.1 release provides the full BF16 model and VAE. The encoder comes from the Comfy-Org Qwen3-VL release. ComfyUI needs the native `TextEncodeQwenImage21` and `QwenImage21Cache` nodes. [Model files](https://huggingface.co/Comfy-Org/Qwen-Image-2.1) · [Encoder files](https://huggingface.co/Comfy-Org/Qwen3-VL) · [ComfyUI guide](https://docs.comfy.org/tutorials/image/qwen/qwen-image-2-1)

For Lightning v2 RL, download the pinned full FP32 transformer and convert it with the optional conversion script from the source repository. Run the script with a Python environment that has NumPy, such as the ComfyUI virtual environment. [LightX2V model and license](https://huggingface.co/lightx2v/Qwen-Image-2.1-Lightning-v2-RL/tree/682b2529ffb5ae9ba39ceb81a31ce99e602da2ee) · [Conversion script](https://github.com/Omegadarling/Roodini/blob/main/tools/convert_qwen21_lightning.py)

```text
python tools/convert_qwen21_lightning.py diffusion_pytorch_model.safetensors qwen_image_2.1_lightning_v2_rl_bf16.safetensors
```

Both Qwen variants return a masked layer and preserve the pixels outside the selection, but for a [narrow rim](#how-far-an-edit-reaches). When you ask for a cut-out, and now and then for another wish, Qwen cuts something out and leaves the rest see-through; the photo shows there. Roodini puts such a result last and says so. For a cut-out, use **Select › What now?** Leave room in the selection for inserted objects and their shadows. A tight selection can clip the generated object.

The [Qwen Research License](https://huggingface.co/Qwen/Qwen-Image-2.1/blob/main/LICENSE) allows research and evaluation only, for Lightning too. Paid work needs a license from Qwen.

## FIBO 2.0

Use a ComfyUI build that exposes `TextEncodeFibo2` and supports the `fibo2` CLIP loader and NVFP4 checkpoints. Put `qwen3vl_4b_bf16.safetensors` in `models/text_encoders` and `flux2-vae.safetensors` in `models/vae`. Put `fibo2_edit_turbo_nvfp4.safetensors`, `fibo2_dev_nvfp4.safetensors`, or both in `models/diffusion_models`. The optional `qwen3_vl_4b_nvfp4_full.safetensors` encoder (Heretic) adds each FIBO model to the list once more, marked **fewer refusals**. [Encoder and VAE](https://huggingface.co/Comfy-Org/Fibo-2.0) · [Edit Turbo checkpoint](https://huggingface.co/BennyDaBall/Fibo-2.0-edit-turbo-NVFP4) · [Dev checkpoint](https://huggingface.co/BennyDaBall/Fibo-2.0-dev-NVFP4)

In **Settings › Generation**, choose **Surrounding area** to give FIBO an adjustable crop around the selection, or **Full image** when the rest of the scene matters to the edit. The selection controls where PhotoCraft displays the generated layer in either case. Use **Preserve structure** to retain more of the original form, or **Replace selected content** for a larger change. For a new or different object it always replaces. Optional boundary color matching adjusts colors near the selection edge to help the edit blend in. These settings count only when you pick FIBO yourself in Edit.

A perfectly flat strip along the edge of the picture, such as a pure white background, counts as empty canvas: FIBO, FLUX 3 and Automatic continue the picture into it. To change such an area, pick Qwen or MiniMax H3.

FIBO 2.0 is under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/), so not for paid work without an [agreement with BRIA](https://platform.bria.ai/licensing/pricing?model=fibo-2).

## MiniMax H3 Image

Read its [license](https://huggingface.co/MiniMaxAI/MiniMax-H3-Image/blob/main/LICENSE) first. It does not cover the USA, the European Union, the United Kingdom and South Korea: there you may not run the model, nor use or show its pictures.

On an existing ComfyUI server with the native `MiniMaxH3ImageConditioning` node, put `minimax_h3_image_pruned_int8_convrot.safetensors` in `models/diffusion_models`, `minimax_h3_image_vae_fp16.safetensors` in `models/vae`, and either `qwen3vl_32b_minimax_h3_int8_convrot.safetensors` or `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` in `models/text_encoders`. INT8 is preferred when both encoders are visible; NVFP4 requires compatible hardware. The model appears in Edit, Remove and Generate. It uses six steps, processes a crop near 4 megapixels, and protects the area outside the selection, but for a [narrow rim](#how-far-an-edit-reaches). In Remove, Automatic uses H3 only when none of the methods rated for a selection of that size is installed. Roodini clears the selected object using nearby background, then H3 refines that area. Remove uses the selection’s feather and a small outward blend to match the surrounding surface. Roodini does not download these files for you. [Model files](https://huggingface.co/Comfy-Org/MiniMax-H3-Image)

## Ideogram 4.6 Dev

Ideogram 4.6 Dev makes a picture from a description in **Generate** and is a method in **Remove**. It does not edit a selection. It is the model to pick for lettering, logos, posters and layouts: it prints the words you put in quotation marks and keeps to hex colors you name. It draws in 12 steps at 1 to 4 megapixels and takes no negative prompt.

It is listed once for each version the server has. **Ideogram 4.6** is the smaller one (INT8, 9.6 GB, for cards from 24 GB); **Ideogram 4.6 large** is the full-precision model (BF16, 18.6 GB, for cards with 48 GB or more). In tests the two drew the same picture from the same description, BF16 with slightly cleaner fine detail (a hand). On one test server INT8 took about half the time (about 3 s against 6 s for a megapixel, 14 s against 30 s for 4 megapixels); on another the two took the same time. Each version is listed again with **magic prompt** in its name where the server has that LoRA: the text encoder first rewrites your description into the long caption the model was trained on. That gives fuller layouts from a short description, takes about 15 s longer on a fast card and over a minute on a slow one, and adds things you did not ask for (a tagline, a date, an extra object), so use the plain entry when the wording must be exact. With the plain entry, name the background of a flat design, or it may come with a painted transparency checkerboard.

In Remove you can pick the plain entries by hand, and **Automatic** adds Ideogram's repair once a selection covers 1% of the picture, beside its other two, so you choose among three there. The model is shown the selection as flat gray and asked for the background. A blind panel of AI raters rated 129 of its removals: together with FLUX 3's and RORem's repairs it gave a good one on more pictures than those two alone (15 of 27 pictures that were kept back for the test, against 8). It rebuilds railings, grass and court lines that other methods smear. It can also put a new object where the old one stood, and it is weaker on 3D renders, on selections over a fifth of the picture and on thin parts under 1%, where Automatic does not use it. Now and then it keeps the gray instead of painting background (4 of the 129): Automatic drops such a repair, says so, and goes on to the next method. Removal runs at up to 4 megapixels, and Automatic uses the INT8 version where a server has both, because full precision made the same pictures in one and a half times the time or more. The magic prompt entries are offered in Generate only.

It needs ComfyUI 0.48.0 or newer: an older one is not offered the model, because it would load the file as Ideogram 4. Accept the license on the [model page](https://huggingface.co/ideogram-ai/Ideogram-4.6-dev-Comfy) to get the files; each may sit in a subfolder of its model folder.

| ComfyUI model path |
| --- |
| `models/diffusion_models/ideogram_4.6_int8_convrot.safetensors` or `ideogram_4.6_bf16.safetensors` |
| `models/text_encoders/qwen3vl_8b_int8_convrot.safetensors` or `qwen3vl_8b_bf16.safetensors` |
| `models/vae/flux2-vae.safetensors` |
| `models/loras/qwen3vl_8b_ideogram_4.6_magic_prompt_lora_bf16.safetensors` (for Magic prompt) |

Each version runs with the text encoder of its own precision where the server has both; otherwise the one it has serves both. The license is named Ideogram 4.6 Non-Commercial; it allows commercial use only for businesses under US$1M annual revenue.

## MOSS AnyPaint

MOSS AnyPaint repaints the selection with MOSS-Image Base and the community AnyPaint adapter. Write a description of the finished picture, not an instruction: for example, “a green metal sign with a white arrow on a brick wall” rather than “make the sign green.” It uses eight Euler steps at CFG 1, samples a crop of about one megapixel, and protects the area outside the selection, but for a [narrow rim](#how-far-an-edit-reaches). It does not accept reference attachments. You can also pick it by hand in Remove: Roodini writes its own empty-background description, and the model never sees the removed object, so it cannot copy it back. On frozen test scenes it removed every object without inventing a new one, but LaMa and Qwen Lightning matched the clean backgrounds more closely, especially on fine gravel and grass. Because it repaints the whole selection instead of adjusting what is there, select a little background around the object. In Edit, also keep **Feather area (%)** small in **Settings › Generation**; a wide inward feather lets the original show through near the selection edge.

Install the [moss-anypaint](https://github.com/alexw5702-afk/moss-anypaint) node pack (v0.2.0, MIT) on a ComfyUI build with native MOSS-Image support (v0.43.0 or later), then add these files. The AnyPaint adapter is an unofficial community release, not endorsed by the MOSS-Image authors.

| Folder | File | Source |
| --- | --- | --- |
| `models/diffusion_models` | `moss_image_base_int8_convrot.safetensors` or `moss_image_base_bf16.safetensors` | [Comfy-Org MOSS-Image](https://huggingface.co/Comfy-Org/MOSS-Image) (Apache-2.0) |
| `models/text_encoders` | `qwen3.5_9b_int8_convrot.safetensors` or `qwen3.5_9b_bf16.safetensors` | Comfy-Org MOSS-Image |
| `models/vae` | `flux2-vae_small.safetensors` | Comfy-Org MOSS-Image |
| `models/loras` | `moss_anypaint_rank32.safetensors` | [yijunwang2/moss-anypaint](https://huggingface.co/yijunwang2/moss-anypaint) (Apache-2.0) |
| `models/loras` | `lora_dmd2.safetensors` | [lodestones/MOSS-Image-Base-8-steps-dmd](https://huggingface.co/lodestones/MOSS-Image-Base-8-steps-dmd) (Apache-2.0) |

INT8 files are preferred when both precisions are visible. Use the Base model, not SFT, and the DMD2 adapter, not the older `lora.safetensors` in the same repository. KroMOSS installs that already have `kromoss_8-step_dmd2.safetensors` can use it: it is the same file as `lora_dmd2.safetensors`.

## MOSS Image

MOSS Image makes a picture from a description in **Generate**. It does not edit or remove. It runs on its own, without the AnyPaint adapter: 25 steps at CFG 2.5 with the `er_sde` sampler and skip-layer guidance, at about one megapixel. It needs a ComfyUI build with native MOSS-Image support and the `SkipLayerGuidanceDiTSimple` node, and three of the files above: a text encoder, `flux2-vae_small.safetensors` and a diffusion model. `moss_image_sft_int8_convrot.safetensors` or `moss_image_sft_bf16.safetensors` is used when the server has it, otherwise the Base file. It needs neither the moss-anypaint node pack nor the two adapters. [Model files](https://huggingface.co/Comfy-Org/MOSS-Image)

## SDXL

For SDXL out of the box, use the AI engine that Roodini sets up itself. Your own ComfyUI can also run verified full SDXL checkpoints with 4-channel base or 9-channel inpainting architectures. The list of these that comes with Roodini is empty. To add a checkpoint, audit the SafeTensors header, verify the sampling workflow, and write the exact ComfyUI loader path into a list of your own: a file `verified_sdxl.json` in the folder `roodini` of [Roodini’s settings](photocraft-design.md#what-it-keeps-on-this-computer), in the form of the empty one. The source ID in it is the computer’s name as Roodini shows it, such as `Local ComfyUI`. Leave the file in Roodini’s program folder as it is: an update replaces it. SDXL uses prompt and selection editing and takes no reference pictures. The [guide](../photocraft/README.md#help-references) lists the models that do. In a Roodini source checkout, see `gimp-roodini/roodini/verified_sdxl.json` and `remote_sdxl.py` in the same folder.
