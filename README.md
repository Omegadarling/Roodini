<div align="center">

# [Download Roodini for Windows](https://github.com/Omegadarling/Roodini/releases/latest/download/Roodini-for-PhotoCraft-Windows.zip)

### [Install on a Mac](docs/install.md#photocraft-on-macos) · [Install on Linux](docs/install.md#linux)

On Windows: open the downloaded file, then the folder in it, and double-click **Install Roodini for PhotoCraft**. That gets everything else.<br>On a Mac and on Linux it takes some steps in the Terminal, and you set up the program that runs the AI yourself.<br>You need neither the green **Code** button nor any of the files listed on this page: those are for people who build Roodini.

<img src="photocraft/roodini_photocraft/static/joey.png" width="104" height="104" alt="Mint kangaroo and joey beneath an orange sun">

Roodini takes people and things out of your photos, changes them, makes a photo larger and makes new pictures. It is free, the AI runs on your own computer, and it works inside the free photo editor PhotoCraft.

[Guide with pictures](photocraft/README.md) · [Questions about your privacy](photocraft/README.md#help-privacy) · [Roodini for GIMP 3](docs/install.md#roodini-for-gimp-3)

<img src="photocraft/roodini_photocraft/help/first-removal.jpg" width="820" alt="Three steps: a person on a beach and the shadow, painted over in pink; the green button Remove it; and the beach without both.">

<img src="photocraft/roodini_photocraft/help/edit-result.jpg" width="820" alt="Before, a gray sofa. After, the same sofa in dark green velvet, with its cushions unchanged.">

</div>

Roodini works in two editors. In [PhotoCraft](https://github.com/storytold/photocraft) it puts a toolbar with five tools over your picture. In GIMP 3 it adds three tools to **Filters › Roodini**: **Generative Fill** paints what you describe in a selection or removes what is there, **Generative Expand** makes the picture larger, and **Text to Image** makes a new one.

## The five tools in PhotoCraft

| Tool | What it does |
| --- | --- |
| **[Select](photocraft/README.md#help-select)** | What you point at lights up, and one click selects it: the whole thing, or a part such as an arm or an eye. Or drag a box, type its name, or draw roughly around it. On Linux and macOS you click in a small preview instead. |
| **[Remove](photocraft/README.md#help-remove)** | Takes a thing out and paints in what was behind it, with its shadow if you like. No words needed. |
| **[Edit](photocraft/README.md#help-edit)** | Changes what you selected: *make the sofa dark green velvet*. |
| **[Expand](photocraft/README.md#help-expand)** | Makes the picture larger and continues the scene. |
| **[Generate](photocraft/README.md#help-generate)** | Makes a new picture, or a new layer in yours, from a description. |

Every result is a new layer. Your own layers are never painted over, and you compare before you keep one.

<img src="photocraft/roodini_photocraft/help/toolbar.jpg" width="820" alt="Roodini's toolbar over a photo in PhotoCraft, with the Remove bar open.">

## How it works

Roodini runs beside the editor and hands the work to [ComfyUI](https://github.com/comfyanonymous/ComfyUI), a free program that runs AI models. On Windows, Roodini downloads and starts it for you. It can also use a ComfyUI you already have, on this computer or on another one in your network.

**Your pictures stay on your computers.** They go to a company only if you turn on [Cloud services](photocraft/README.md#help-cloud), which start switched off. [Where your pictures go](photocraft/README.md#help-privacy) · [What happens behind the toolbar](docs/photocraft-design.md)

## What you need

- 64-bit Windows 10 or 11, Linux, or a Mac with Apple silicon
- PhotoCraft, which Roodini gets for you on Windows (this version was checked with 0.24.6, and with 0.25.0 on Windows), or GIMP 3.2. [What was tried, and what not](docs/install.md#what-was-tried)
- A graphics card with 8 GB of memory is a good start. The small models run on less.
- 30 GB of free disk space for everything on Windows. Roodini downloads 15 GB, needs up to 18 GB for it and leaves Windows 10 GB. With less room it takes another drive, or leaves parts out and says which.

## Install

**For PhotoCraft,** [download Roodini for Windows](https://github.com/Omegadarling/Roodini/releases/latest/download/Roodini-for-PhotoCraft-Windows.zip), open the file and the folder in it, and double-click **Install Roodini for PhotoCraft**. It asks one question, gets everything else and opens by itself with [your first removal](photocraft/README.md#help-first-removal). [More about it, and Linux and macOS](photocraft/README.md#help-install). After that, Roodini [updates itself](photocraft/README.md#help-updates) with one click.

**For GIMP 3,** see [Roodini for GIMP 3](docs/install.md#roodini-for-gimp-3).

[Linux, macOS, AMD cards and a ComfyUI of your own](docs/install.md)

## Models

Roodini offers a small set to start with that suits your graphics card. Each model has its own license, and some do not allow commercial use.

- [Models that Roodini downloads, with sizes and licenses](docs/models.md#models-and-their-licenses)
- [Model files for a ComfyUI of your own](docs/photocraft-models.md): FLUX 3, Qwen Image 2.1, FIBO 2.0, MiniMax H3, Ideogram 4.6 and others
- [Paid cloud models](photocraft/README.md#cloud-providers-and-models): FLUX 3.1, Nano Banana 3, GPT Image 2.6 and others

Times on a laptop with an RTX 4070 (8 GB):

| Job | Model | Graphics memory | Time |
| --- | --- | --- | --- |
| Remove something small | LaMa | 2 GB | about 5 s |
| A quick edit | DreamShaper 8 | 4 GB | about 9 s |
| A better edit | RealVisXL 5 | 8 GB | 20 to 45 s |

## Where it falls short

- **It invents what it cannot see.** Hidden lettering, faces and exact shapes may need your own hand.
- **Large areas come out softer,** because every model paints at its own size, often about one megapixel. Roodini shows by how much.
- **The small models are small.** They often ignore words on flat areas, where RealVisXL 5 does better, and LaMa smears large removals, where RORem does better.
- **Some shadows and reflections are missed.** Select those yourself.

## Read more

- [Guide for PhotoCraft](photocraft/README.md), with [help when something goes wrong](photocraft/README.md#help-trouble)
- [Installing](docs/install.md) · [Models](docs/models.md) · [How Roodini works with PhotoCraft](docs/photocraft-design.md)
- What changed: [PhotoCraft](photocraft/CHANGELOG.md) · [GIMP](CHANGELOG.md)
- [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

## Where it came from

Roodini is the new name of OpenFill’s Baby, which builds on [Beckett Harriman’s OpenFill](https://github.com/beckettharriman/openfill). Older releases still have the old names on their installers and menus. OpenFill started as a GIMP 3 port of [Torben Giesselmann’s GIMP plug-in](https://github.com/thndrbrrr/gimp-stable-boy). Acly’s [comfyui-inpaint-nodes](https://github.com/Acly/comfyui-inpaint-nodes) do much of the painting, and his [krita-ai-diffusion](https://github.com/Acly/krita-ai-diffusion) was the reference for building the graphs. Roodini is not affiliated with PhotoCraft or GIMP.

The photos on this page were made and edited with AI models. [About the pictures](docs/screenshots/README.md)

## License

[Apache-2.0](LICENSE) © 2026 Beckett Harriman. Some icons come from [Feather](https://feathericons.com), under the [MIT license](NOTICE).
