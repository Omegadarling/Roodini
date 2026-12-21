<div align="center">

<img src="photocraft/roodini_photocraft/static/joey.png" width="104" height="104" alt="Mint kangaroo and joey beneath an orange sun">

# Roodini

[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE) ![Python + ComfyUI](https://img.shields.io/badge/made%20with-Python%20%2B%20ComfyUI-orange.svg)

*Select, remove, edit, expand and generate images in PhotoCraft. Use generative fill, expansion and text to image in GIMP 3.*

**[Releases and downloads](https://github.com/Omegadarling/Roodini/releases/latest)** · [PhotoCraft quick start](photocraft/README.md#before-you-start) · [Cloud setup](photocraft/README.md#choose-a-cloud-model) · [GIMP setup](docs/install.md#roodini-for-gimp-3)

<table>
<tr><th>Select</th><th>Remove</th></tr>
<tr>
<td valign="top"><a href="docs/screenshots/photocraft-select-0.20.3.png"><img src="docs/screenshots/photocraft-select-0.20.3.png" width="350" alt="OpenFill 0.20.3 Select: object preview, Replace/Add/Subtract, description, selection overlay and adjustable Grow controls."></a></td>
<td valign="top"><a href="docs/screenshots/photocraft-remove-0.20.3.png"><img src="docs/screenshots/photocraft-remove-0.20.3.png" width="350" alt="OpenFill 0.20.3 Remove: Kind of removal set to Automatic, MiniMax H3 Image selected as the method, and one to five variations."></a></td>
</tr>
</table>

**Select an object, refine its outline, then edit or remove it.**<br>
<sub>Archived 0.20.3 browser view, captured November 15, 2026 with saved example data. Click an image for full size. <a href="docs/screenshots/README.md#photocraft-0203">Screenshot details and credits</a>.</sub>

</div>

**Roodini** is the new name for **OpenFill’s Baby**. It builds on [Beckett Harriman’s OpenFill](https://github.com/beckettharriman/openfill). Earlier releases still use the original names on their installers and menus.

## What this fork adds

- **Generate from a prompt or reference images.** Choose a new image or a layer in the open document. Set the aspect ratio and megapixels for a new image and preview the dimensions supported by the model. [Generate](photocraft/README.md#generate-a-picture).
- **[Select by click, box or description](photocraft/README.md#select-an-object).** WeVisOne-VL finds the outline. Turn on **Include attached parts** for a leash, a kite’s string or an object the subject holds. Refine the selection in PhotoCraft or use **Grow** to add 1–500 pixels at a time. Grow works without ComfyUI.
- **[Remove without a prompt](photocraft/README.md#remove-an-object).** Select the object and a small margin. **Include shadows and reflections** can pick up details you missed. Use **Automatic** to compare repairs or choose a method yourself. Try **Patch without AI** for a plain studio backdrop, even offline.
- **Edit a selection or the whole picture.** Select a coat and ask for a different fabric. To change the lighting across the scene, clear the selection and choose a [cloud model that can edit the whole picture](photocraft/README.md#edit-the-whole-picture). With ComfyUI, use **Select › All** for a full-canvas selection. [Automatic Edit](photocraft/README.md#automatic-edit) can compare local results from several models.
- **Use [reference pictures](photocraft/README.md#reference-images-and-panel-layout) in Generate and Edit.** Choose a compatible model on ComfyUI or pick a cloud model by name. Roodini accepts up to 15 attachments, with lower limits for some models. An OpenAI edit can use 16 images in all, counting your picture. For a MiniMax H3 edit on ComfyUI, add up to four references.
- **Softer removal edges.** Remove preserves a feathered selection and blends the repair into a small margin of background. H3 refines a background-filled guide to match the surrounding lighting; on a smooth surface it can continue a narrow seam when matching segments are visible on both sides.
- **[Expand the picture](photocraft/README.md#outpaint-a-grown-canvas).** Use **Expand** to add space on any side. If you’ve already enlarged the canvas in PhotoCraft, select the empty border and run **Edit** to continue the scene into it.
- **Automatic feathering** softens the mask inward so an edit blends into the original along the selection edge.
- **FIBO 2.0 context controls** give the model either the full image or an adjustable crop around the selection. The selection still controls where the edit appears. Optional boundary color matching helps blend it into the original.
- **Movable Canvas controls.** Drag the toolbars into place. Click Joey or press **Ctrl+Alt+O** (**Control+Option+O** on macOS) to hide or restore them. Choose which models to show globally or for each mode.
- **Optional paid services.** Save provider keys in **Settings › Cloud services**. [Choose models](photocraft/README.md#choose-a-cloud-model) in **Settings › Manage models**. You decide separately whether to send pictures and whether [Automatic can use paid services](photocraft/README.md#optional-cloud-services-for-automatic). All three switches start off.
- **Compare more results.** Click a thumbnail to preview it on the canvas. Where **+ More** is available, use it to add alternatives. Choose **Keep**, **Keep all** or **Discard**.
- **[Use a computer on your network](photocraft/README.md#find-or-add-a-comfyui-server).** Save a ComfyUI address or trusted SSH alias under **Settings › Computer**. Share one computer across tools or choose a different one for each.

## Edit with references and choose where it runs

<table>
<tr><th>Reference-guided Edit</th><th>Engine assignments</th></tr>
<tr>
<td valign="top"><a href="docs/screenshots/photocraft-edit-0.20.3.png"><img src="docs/screenshots/photocraft-edit-0.20.3.png" width="350" alt="Archived Edit panel with a labeled teapot reference, saved Qwen Lightning result, and Keep, Keep all and Discard controls."></a></td>
<td valign="top"><a href="docs/screenshots/photocraft-engine-0.20.3.png"><img src="docs/screenshots/photocraft-engine-0.20.3.png" width="350" alt="Archived Engine panel with Find servers, Add server, and separate Select, Edit and Remove assignments under Multi-engine."></a></td>
</tr>
<tr><td>The document is image 1; attachments follow in order. This example replays a saved Qwen Lightning edit using <a href="https://huggingface.co/lightx2v/Qwen-Image-2.1-Lightning-v2-RL#multi-reference-generation-1">LightX2V demo inputs</a>.</td><td>Example server names and assignments. Models and GPU work stay on the server selected for the tool.</td></tr>
</table>

The screenshots show the earlier browser view. For [cloud references](photocraft/README.md#reference-images-and-panel-layout) and [whole-picture instructions](photocraft/README.md#edit-the-whole-picture), use the movable Canvas controls in PhotoCraft.

<details>
<summary>Watch the reference-edit walkthrough</summary>

<img src="docs/screenshots/photocraft-demo.gif" width="720" alt="Earlier screenshot walkthrough of a saved Qwen Lightning reference edit, review controls, and panel layout settings.">

This earlier walkthrough shows the reference workflow. The screenshots above show the browser view in 0.20.3.

</details>

## Fill, expand, and create

The managed engine also supports the original tools.

<table>
<tr><td><b>Fill with a prompt</b></td><td>Select, type "a red door with brass handles", Enter. The fill lands on a new layer with a soft mask.</td></tr>
<tr><td><b>Remove object</b></td><td>Select, press Remove. No prompt. It erases the selection at your image's own resolution.</td></tr>
<tr><td><b>Generative Expand</b></td><td>Drag the canvas edges outward or pick a ratio, and it paints the new border. The prompt is optional.</td></tr>
<tr><td><b>Create</b></td><td>A new image or a new layer from a prompt, sized to the selection if there is one.</td></tr>
</table>

Edits and removal results go on new layers, with Keep, Discard and Undo available. Your existing layers are never painted over. In PhotoCraft, open the panel from `Filter > Plug-ins > Roodini`.

## Where generation runs

The managed engine runs ComfyUI locally for Fill, Remove, Expand, Create and Generate (with its SD 1.5 and SDXL models), and for **Select** with its WeVisOne-VL model from **Manage models** (the ComfyUI 0.45 it downloads has Select's node; an older ComfyUI says how to update it). The newer **Edit**, **Remove** and **Generate** models use a compatible ComfyUI server you run yourself, either on the PhotoCraft computer or another computer on your LAN. **Grow** and **Patch without AI** run inside PhotoCraft without a GPU model.

For a server you already run, start ComfyUI and open **Settings › Computer** in PhotoCraft. Choose **Add a computer**, enter its address or a trusted SSH alias such as `ssh://studio:8188`, then click **Save computer** and select it. In the browser view, use **Engine → Find servers**. [Connect to ComfyUI](photocraft/README.md#find-or-add-a-comfyui-server)

For a [paid cloud model](photocraft/README.md#cloud-providers-and-models), the provider runs the model. Generate from words alone sends the prompt. Sending reference pictures or working on an existing image requires your permission. A selection limits the area you change, but the provider can receive the full picture.

## Install

Install on Windows 10 or 11, Linux, or Apple Silicon macOS. For the standard tools, 8 GB of graphics memory covers many SDXL and FLUX configurations, and LaMa and SD 1.5 can use less. H3, Qwen 2.1 and FIBO require a compatible ComfyUI server and more memory. AI selection needs the optional WeVisOne-VL weights on its server. On Windows, the managed engine can download ComfyUI for NVIDIA or AMD cards. [Platform instructions](photocraft/README.md#what-you-need)

1. Install PhotoCraft. You can [reuse ComfyUI's Python](photocraft/README.md#use-comfyuis-python), or install Python from [python.org](https://www.python.org/downloads/) if you need it.
2. Download and unzip the PhotoCraft archive from [Releases](https://github.com/Omegadarling/Roodini/releases/latest). Roodini packages use `roodini-photocraft-*.zip`. On Windows, run **Install Roodini for PhotoCraft.cmd**. On Linux or macOS, run `sh install.sh`.
3. Open **PhotoCraft with Roodini**. For the standard tools, set up the managed engine and use **Manage Models** to install models. For H3, Qwen 2.1 or FIBO 2.0, follow the [existing ComfyUI setup](photocraft/README.md#edit-with-an-existing-comfyui). For AI selection, follow the [WeVisOne-VL setup](photocraft/README.md#select-an-object).

For GIMP 3, use the [GIMP installer or manual installation steps](docs/install.md#roodini-for-gimp-3). The PhotoCraft ZIP contains only the companion.

## Models

Install ComfyUI models on the computer running the engine. For cloud models such as FLUX 3.1, Nano Banana 3, GPT Image 2.6, Seedream 5.5 and Magnific One, see [cloud providers and models](photocraft/README.md#cloud-providers-and-models).

| Engine | Models |
| --- | --- |
| **Existing ComfyUI** for Select | WeVisOne-VL with the ComfyUI mask decoder; discovers compatible 2B/4B BF16 and INT8 encoders. |
| **Existing ComfyUI** for Edit | MiniMax H3 Image, MOSS AnyPaint, FLUX 3 Image Klein, Qwen Image 2.1 Full BF16 and Lightning v2 RL, FIBO 2.0 Edit Turbo and Dev Edit NVFP4. SDXL needs a registered checkpoint. The public registry starts empty. |
| **Existing ComfyUI** for Remove | MiniMax H3 Image, MOSS AnyPaint, FLUX 3 Image Klein, Ideogram 4.6 Dev, Big-LaMa through ComfyUI-RMBG, RORem, Qwen Image 2.1 Lightning and FIBO Dev with the required weights and nodes. **Patch without AI** works without ComfyUI. |
| **Managed ComfyUI** for Fill, Remove, Expand, and Create | SDXL (including RealVisXL V5 and Juggernaut XL v9), SD 1.5 inpainting (including DreamShaper 8), FLUX.1 Fill, Qwen Image Edit 2511 GGUF, and removal models such as LaMa, MAT, and RORem. Available tools depend on the model. |
| **Managed ComfyUI** for Select | WeVisOne-VL 2B from **Manage models**: INT8 (2.7 GB) for cards under 8 GB, BF16 (4.6 GB) from 8 GB. |

[Existing-server model files](photocraft/README.md#existing-server-models) · [Managed model catalog](photocraft/README.md#managed-engine-models)

The following timings are for the original managed tools, not H3 or the existing-server models:

| Job | Example model | Graphics memory | Time (RTX 4070 Laptop) |
|---|---|---|---|
| Remove object | LaMa (RORem and a FLUX eraser to compare) | 2 GB | about 5 s |
| Fast fill | DreamShaper 8 Inpainting | 4 GB | about 9 s |
| Quality fill | RealVisXL V5 with the Fooocus inpaint patch | 8 GB | 20 to 45 s |

Each model has its own license. MAT and the FLUX.1 Fill models are **non-commercial**. Details in [docs/models.md](docs/models.md).

## Status

Where it still falls short:

- **Original managed FLUX and Qwen fills, Expand and Create work at about 1024 px** and are scaled up, so on big images they come back softer. Dedicated removal models use their own working resolutions.
- **SD 1.5 often ignores the prompt** on flat areas and small selections. Pick an SDXL model.
- **FLUX on 8 GB is slow.**
- **Removal reconstructs a plausible background.** Hidden lettering, complex geometry and missing details may need manual repair. Select shadows and reflections the selection model does not find (a shadow that does not touch the object, a reflection in a mirror beside it) and inspect each result. H3 works near 4 megapixels and resizes to the selected crop; other models have their own working resolutions.

PhotoCraft changes are in the [companion changelog](photocraft/CHANGELOG.md).

## Where it came from

OpenFill started as a GIMP 3 port of [Torben Giesselmann's GIMP plug-in](https://github.com/thndrbrrr/gimp-stable-boy). The backend is [ComfyUI](https://github.com/comfyanonymous/ComfyUI). Acly's [comfyui-inpaint-nodes](https://github.com/Acly/comfyui-inpaint-nodes) do the inpainting, and his [krita-ai-diffusion](https://github.com/Acly/krita-ai-diffusion) was the reference for how to build the graphs and manage the server. Roodini is not affiliated with PhotoCraft.

The [original OpenFill project](https://github.com/beckettharriman/openfill) and the Roodini fork share the Apache 2.0 license.

## License

[Apache-2.0](LICENSE) © 2026 Beckett Harriman.
