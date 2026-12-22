# Roodini for PhotoCraft

Roodini, formerly OpenFill’s Baby, adds five tools to the [PhotoCraft](https://github.com/storytold/photocraft) image editor. **Remove**, **Select**, **Edit**, **Expand** and **Generate** share a toolbar at the bottom of the picture. Run models on your computer, use a ComfyUI server on your network or choose an optional paid service.

[First removal](#your-first-removal) · [First edit](#your-first-edit) · [First picture](#your-first-picture) · [Cloud setup](#choose-a-cloud-model) · [Reference pictures](#reference-images-and-panel-layout) · [Shortcuts](#help-shortcuts-and-versions) · [Technical details](#technical-details)

## Before you start

1. Install [PhotoCraft and Python 3.10 or newer with Pillow](#what-you-need). Unzip `roodini-photocraft-*.zip` from [Releases](https://github.com/Omegadarling/Roodini/releases/latest). On Windows, double-click **Install Roodini for PhotoCraft.cmd**. On Linux or macOS, run `sh install.sh`. Open **PhotoCraft with Roodini** from Start or Applications. On Linux, use PhotoCraft’s icon.
2. If you need an engine, the **Set up Roodini** card opens by itself. On Windows, choose **Download the AI engine** or **I already have ComfyUI**. On Linux and macOS, follow the card’s instructions. Click **Get both** for the suggested models. For another computer, use **Settings › Computer**.
3. Open a picture in PhotoCraft. The Roodini toolbar appears on the picture. A green light on the right means the selected computer is ready.

## Your first removal

1. Pick **Remove** in the toolbar.
2. In PhotoCraft, draw a selection around the thing you want gone, a little larger than the thing itself. Or use **Select** (below) to select it for you.
3. Click **Remove**. Roodini paints in the background where the thing was.
4. Results appear on the picture and in a card with thumbnails. Click a thumbnail to see another result, then click **Keep**, or **Discard** to throw them all away.

Leave **Include shadows and reflections** on to look for the object’s shadow. If a shadow doesn’t touch the object, select it yourself.

## Your first edit

1. For a local change, select just the area you want to change, such as a coat.
2. Pick **Edit**, write what should change, for example *make the coat blue*, and press **Enter** (or click **Run edit**).
3. Choose a result and click **Keep**, as for a removal.

To change the whole scene, use **Select › All** with ComfyUI. With a [compatible cloud model](#edit-the-whole-picture), clear the selection and look for **Edit whole picture**. Try *turn this sunny afternoon into a moonlit night, keeping the camera angle and composition*.

**Expand** adds space around the picture. Enter the pixels to add on each side, describe the new area if you like and click **Expand**.

## Your first picture

1. Pick **Generate** and describe the picture, for example *a lighthouse at dusk*.
2. Choose **New image** for a picture of its own, or **New layer** to add it to the picture that is open. Pick the shape and size if you like.
3. Click **Generate**. If there’s a selection, the new layer fills it by default. In Canvas, click **Whole picture** beside **This fills only the selection** to use the full canvas instead.

## Select

Pick **Select**, then click an object, drag a box around it or type its name. **Include attached parts** picks up details like a kite’s string. The selection is ready for Remove or Edit. For AI selection, install [WeVisOne-VL](#select-an-object) from **Manage models**. You can also use PhotoCraft’s lasso.

## Where results go

Results appear above the current layer, keeping text and logos above it intact. Choose **Whole picture** in the *layer menu* to read all visible layers and place the result on top. The *Edit card* controls the area to change.

Click a thumbnail to compare results. **Keep** accepts your choice. **Discard** removes the results in one History step.

## Settings

Open **Settings** on the toolbar. Choose **Settings › Computer** for ComfyUI or **Settings › Cloud services** for [provider keys and permissions](#choose-a-cloud-model). **Manage models** controls which models appear in each tool. **Settings › Generation** changes defaults. **Settings › Toolbar placement** moves the tools and **Settings › Interface size** changes their size.

## Help, shortcuts and versions

**Settings › Help and shortcuts** shows the tools, shortcuts and version. After an update, Roodini shows what changed on the first start. The public installer keeps no earlier version, so **Go back to the previous version** stays greyed out. To go back, reinstall the earlier release.

| Keys | What they do |
| --- | --- |
| **Ctrl+Alt+O** (Control+Option+O on a Mac) | Hide Roodini or show it again |
| **Enter** / **Shift+Enter** | Run / start a new line in a prompt |
| **Up**, **Down** in a prompt | Bring back earlier prompts |
| **Esc** | Stop a running job, or close a card |
| **Ctrl+Z** in PhotoCraft (**Cmd+Z** on Mac) | Bring back results you discarded |

Right-click a toolbar or card to reset its position. **Settings › Toolbar placement** docks the toolbar or switches to the compact one.

---

# Technical details

In **Automatic**, removal compares the surface inside and alongside the selection to catch halos and excessive smoothing. Replacement edits check the immediate edge as well as the wider background. For a two-color change, name both colors and the parts to recolor. Single-color edits keep the smaller coverage limit.

In **Generate**, choose **New image** to set an aspect ratio and a target in megapixels. You can pick from 21 ratios, including 1:1, 3:2, 4:5, 16:9, 9:16 and 2.39:1. Enter a decimal such as 2.25. The preview shows the pixel dimensions and actual MP after fitting the chosen model. Generate on a layer still uses the canvas or selection.

Canvas puts movable controls over PhotoCraft. Click **Joey** or the **Roodini** name to hide them. Click the small Joey logo to restore them. The **×** on the computer toolbar also hides the controls. Your prompt and toolbar positions stay in place, and jobs keep running.

Use the dropdown arrows to pick a model, computer, zoom action or Grow amount. Select an item to close the menu, or dismiss it with Escape or a click outside. Choosing a pixel amount sets the next **Grow** step. **Custom…** lets you type an exact amount. **Model details…**, **Manage models…** and **Computer settings…** open their full controls when you need them.

Press **Ctrl+Alt+O** on Windows or Linux, or **Control+Option+O** on macOS. On Windows use the left Alt key. On Windows and macOS the shortcut also works from the PhotoCraft window launched by Roodini. On Linux focus Roodini first. The browser view remains available separately.

Open **Settings → Generation** for generation options. Use **Settings → Computer** to choose an engine. **Set up this computer** appears there for Roodini's own AI engine. If PhotoCraft is too small for Canvas, only Joey appears until the window is enlarged. Deliberately hidden controls stay hidden when you resize the editor.

Roodini builds on [upstream OpenFill](https://github.com/beckettharriman/openfill). See [installation and requirements](#what-you-need) or the [archived browser screenshots and credits for 0.20.3](https://github.com/Omegadarling/Roodini/blob/photocraft-v0.43.1/docs/screenshots/README.md#photocraft-0203).

## Choose a cloud model

Cloud services start **off**. To try one paid model while keeping Automatic on your own computers, follow these steps in the desktop Canvas toolbar.

1. Open **Settings › Cloud services**. Find your provider, paste its API key in the masked **Paste key** box and click **Save**. The box clears and shows **Saved**. **Forget** removes the saved key. Both actions take effect immediately.
2. Check the provider and **Use cloud services**. Leave **Let Automatic use paid services** off to choose each paid run yourself.
3. For a first test with words alone, leave **Allow sending the image and mask** off. Turn it on for Edit, Remove, Expand or any reference pictures, including in Generate. Click **Save settings** to apply the switches.
4. Open **Generate**, pick a model marked **(cloud)** and describe the picture. If your provider is missing, [add a model](#cloud-providers-and-models) first. Read the paid service notice on the card before clicking **Generate**. A submitted request can incur a charge even if you cancel it.

**What leaves your computer?** Generate sends your words and any references you attach. Placing the result on a layer or in a selection does not attach the open document. Edit, Remove and Expand can send the entire picture, including pixels outside the selection, and a mask where needed. Only use pictures you have permission to share with that service.

**Where keys live.** Roodini uses Windows DPAPI, macOS Keychain or Linux Secret Service. It checks the old environment variables once on first start and keeps any key you already saved. After import, use **Save** to replace a key. Later changes to those variables are ignored. On Linux, saving requires `secret-tool` and an unlocked keyring.

In the browser view, open **Engine → Cloud services → Set up…**. Switches save as you change them. Use desktop Canvas for cloud reference pictures and whole-picture instruction edits.

### Cloud providers and models

Open **Settings › Manage models** and choose a **Provider**. **Added** shows the models set to appear in your menus. Most providers start with a short list of recommended models, sometimes including a cheaper, faster option. Updates preserve your choices, including models you removed.

| Provider | Models you can choose in Roodini 0.51 | What Automatic can use |
| --- | --- | --- |
| Runware | FLUX 3.1 for Generate and both kinds of Edit, FLUX 3 Klein for Generate, FLUX Erase for Remove and FLUX Outpainting for Expand. Find Seedream 5.5 in the catalog. | Generate, selection and whole-picture edits, Remove and rectangular outpainting |
| fal.ai | FLUX 3.1 and FLUX 3 Klein for Generate, Nano Banana 3 for Edit, FLUX Erase for Remove and FLUX 2 Pro Outpaint for Expand | Generate, selection and whole-picture edits, Remove and outpainting |
| OpenAI | Use **Add** for GPT Image 2.6 Flare or Sunburst. Direct OpenAI models start off. | GPT Image 2.5 for Generate, selection and whole-picture edits, Remove and outpainting |
| Magnific | Magnific One for Generate, Ideogram Edit for a selection or Remove, Nano Banana 2.1 for the whole picture and FLUX Pro Expand for the edges | Generate and rectangular outpainting |
| Banana API | Nano Banana 3 for Generate from words alone. This provider receives no picture, mask or references. | Generate from words alone |
| OpenRouter | Nano Banana 3 starts in Generate. New models in 0.51 start off. **Refresh** checks the public catalog without sending your key, prompt or picture. | Text advice and Generate |
| Anthropic | No image models to add | Text advice only |

In **Catalog**, search by name or ID. Choose **All tools** or filter by tool before clicking **Add**. Under **Added**, change individual tools or click **Remove**. These choices affect the menus only. They never enable a provider or tell Automatic which model to pick.

You can browse without a key or a paid request. Drag either bottom corner of **Manage models** to see more rows or columns. **Not checked live yet** flags a feature that hasn’t been verified with a real request.

### Edit the whole picture

For a change across the scene, clear the selection in PhotoCraft. Choose **Edit** and a compatible cloud model such as **Runware · FLUX 3.1**. Check that the card says **Edit whole picture**, describe the change and click **Run edit**. The provider receives the picture and your instruction without a selection mask.

- **Keep a selection for later.** If the model can do both kinds of edit, click **Whole picture** beside **This changes only the selection**. Click **Only the selection** to switch back.
- **Protect the rest of the picture.** Check that the card says **Edit selection**. A model that only edits whole pictures can change the entire scene even when you have a selection. Switch models if necessary.
- **Work on your computer.** Use **Select › All** in PhotoCraft and pick a ComfyUI model. This gives the model a selection covering the full canvas.

## Optional cloud services for Automatic

To let Automatic choose paid services, [set up a provider](#choose-a-cloud-model), check **Let Automatic use paid services** and click **Save settings**. Picture tasks still need **Allow sending the image and mask**. To turn off all three switches without losing keys or model choices, click **Your computers only**, then **Save settings**.

Automatic can make up to **one paid request for advice and one paid image request** per run. The text advisor sees the available choices and up to 4,000 characters of your request. It receives no pictures. If both Anthropic and OpenRouter are enabled, Roodini uses Anthropic for advice. Leave both off to use Roodini’s built-in rules.

- **Generate, selection edits and removals.** Automatic can use an enabled service or your own computers. Multiple results, fixed seeds, negative prompts and custom strengths keep the job on your own computers when those settings apply. Small removals and recognized local color or lettering changes stay there too. If a paid request fails, Automatic can fall back to your engine. It never tries another paid provider for that run.
- **Whole-picture instructions.** Automatic can use OpenAI, fal.ai or Runware. If only one can make the edit, Automatic uses it without asking for advice. Starting in 0.51.1, an enabled text advisor can choose among two or more eligible providers. Only the chosen image provider receives the picture. If the request fails, Automatic stops without trying another model or running locally. In 0.51.2, the [error message](#if-a-cloud-model-is-missing-or-a-run-stops) names the service and gives the reason when available.
- **References.** Automatic never sends reference pictures to a paid provider. For [cloud references](#reference-images-and-panel-layout), pick a compatible model by name.
- **Extra canvas.** To let Automatic extend an image, enlarge the canvas in PhotoCraft, select its empty edge and run **Edit** with a description of the extension. In **Expand**, choose a cloud model explicitly to use a paid service.

### If a cloud model is missing or a run stops

| What you see | What to check |
| --- | --- |
| Only local models, or **Cloud model unavailable** | Check **Use cloud services**, the provider checkbox and its saved key. Click **Save settings**, then check **Added** for this tool. Roodini won’t pick a paid model just because no local model is available. |
| Generate works but Edit is missing | Turn on image sending if you want to share your picture. Check that the model supports the kind of edit you want. Banana API only generates from text. |
| **Automatic has no paid service that changes the whole picture** | No service can make this edit with the current settings. In **Settings › Cloud services**, check **Use cloud services**, **Let Automatic use paid services** and **Allow sending the image and mask**. Enable OpenAI, fal.ai or Runware with a saved key, then click **Save settings**. Remove references and reset **Advanced settings**. You can also [pick a model directly](#edit-the-whole-picture) or make a selection to use ComfyUI. |
| **Reset Advanced settings** | Click the sliders button, then **Reset → Done**. Use one result, a random seed, default strength and no negative prompt. |
| A cloud edit rejects the canvas | Check the full canvas, even for a small selection. Stay within 20 megapixels and 8,192 pixels per side. Individual models can have tighter limits. |
| **No other model was run.** | The image service failed during an Automatic whole-picture edit or a run with a model you picked. Read the preceding message, such as “Your OpenAI account needs credit.” Check the named provider’s key, credit balance or prompt and image restrictions before trying again. |
| **… could not choose a service for this edit, so no picture was sent.** | The text advisor (Anthropic or OpenRouter) failed before Roodini sent your picture. In **Settings › Cloud services**, check the named advisor’s key or uncheck that advisor and click **Save settings**. Leave both advisors off to use Roodini’s built-in rules. |
| **Automatic runs on your computer instead.** | For Generate, edits inside a selection and removals, Automatic can continue on your own engine after a paid request fails or returns a picture it can’t use. Wait for the result before starting another run. |

If you still use 0.50, update to 0.51 or later for fixes to Banana API requests, Magnific downloads and Runware selection edits.

## Generate a picture

Choose **Generate** and describe your picture. For [reference pictures](#reference-images-and-panel-layout), choose a compatible ComfyUI model or a named cloud model. Generate and Edit keep separate lists.

- Choose **New image** to create a separate document, even if you have another picture open. Choose an aspect ratio and enter the target megapixels.
- Choose **New layer** to place the picture on the current canvas. If you have a selection, Roodini uses its soft edges as a layer mask. Choose **Whole picture** beside **This fills only the selection** to fill the canvas instead.

With ComfyUI, request up to five variations. A named cloud model returns one result. The first layer is visible when results arrive. In a new Generate document, click its **Recent** thumbnails to switch pictures. Shift-click to recall the prompt. If the document changes, the shortcuts return to prompt recall. You can also use PhotoCraft’s Layers panel.

Generate lists the models that can start from a description. On an existing ComfyUI server these are FLUX 3 Image Klein, Qwen Image 2.1 (full and Lightning), MiniMax H3 Image, FIBO 2.0, [MOSS Image](#moss-image) and [Ideogram 4.6 Dev](#ideogram-46-dev), as far as the server has them, and any 4-channel [SDXL](#sdxl) checkpoint a custom build has registered (the public registry starts empty). On the managed engine they are the installed SD 1.5 and SDXL models that Create uses. When using ComfyUI, Generate uses the [computer assigned to it](#use-a-different-engine-for-each-mode) and starts on FLUX 3 Image Klein if available. Canvas remembers your local model choice separately from Edit. The browser keeps the choice until you reload the page.

A server's model draws at the size it was made for, in the layer's proportions: about 1 megapixel for FIBO, MOSS Image and a registered SDXL checkpoint, 1 to 1.8 for Qwen, 1 to 4 for FLUX 3 and Ideogram, and always about 4 for H3. A layer of such a size is drawn as it is; any other is fitted to the layer afterwards, so a very large canvas gets a softer picture.

With local models, **Automatic** is an optional Generate choice on engines with plain Ideogram 4.6 Dev and another ordinary generator. Put each piece of required text in its own quotes. Automatic favours FLUX 3 Image Klein for general pictures, many short inscriptions and photos of several simply labelled objects. It favours Ideogram for longer copy, complex lettering, multiple lines and designed layouts. It chooses one visible model and leaves Magic Prompt off. Check the [Ideogram terms](#ideogram-46-dev) before using it. If you enable [paid services for Automatic](#optional-cloud-services-for-automatic), it can also choose a cloud provider. Pick a named model for a specific generator.

## Select an object

In Canvas, choose **Select** and click the object on the picture. For small or overlapping objects, drag a tight box around the one you want. Press **Esc** to cancel the drag. You can also enter a description such as *the teaspoon beside the cup*. To bring the panel back, choose **Filter → Plug-ins → Roodini**.

In the browser view, click or draw a box on the preview. **Select by description** can narrow a click or box to a particular part. After refining the selection in PhotoCraft, use **Show selection overlay** to refresh the blue mask.

Use **Add** to include another object or **Subtract** to take one out. To expand the selection, move the **Grow selection** slider or type **1–500** in the pixel field beside **Grow**. Click **Grow** or press **Enter** in the field. Each press expands the outline by that many document pixels and gives you one Undo step. Both panels remember the last amount you applied, starting at 4 px. Grow also works with a PhotoCraft lasso or marquee, even without ComfyUI. Switch straight to **Edit** or **Remove** to use the selection.

Leave **Include attached parts** on in Canvas (**With its attached parts** in the browser) to include a bin’s wheel, skis, an umbrella, a kite’s string or a leash. Turn it off to pick just one part. Inspect fine lines such as rigging and add any missing pieces by hand.

The preview is read from PhotoCraft while you are at the Roodini panel (the pointer over it, or typing in it) and after a click on **Show selection overlay**. While you work in PhotoCraft the last preview stays, and for a document not shown yet a line asks you to move the pointer to the panel. A layered document is read through a merged copy, which is in front in PhotoCraft for a moment and then closed; this is why deleting or moving layers with Select open no longer brings up PhotoCraft's "Saved ... with 1 warning" notices. On Linux in a Wayland session the pointer cannot be followed once it leaves the panel, so there the preview is read while the panel has the keyboard, and the line asks for a click in the panel instead.

**Local AI selection.** In **Settings › Manage models**, install WeVisOne-VL on **This computer**. The 2B INT8 download is about 2.7 GB. For cards with at least 8 GB of graphics memory, the 2B BF16 download is about 4.6 GB. Roodini’s ComfyUI 0.45 includes the required node.

**Existing server.** Use a ComfyUI build with the [WeVisOne-VL Detect node](https://github.com/Comfy-Org/ComfyUI/pull/17632). Put a [Comfy-Org WeVisOne-VL encoder](https://huggingface.co/Comfy-Org/WeVisOne-VL/tree/135355350443103e34089dd39264fe0651691929/text_encoders) in the server’s `models/text_encoders` folder. Use the ComfyUI conversion with the mask decoder. The 4B BF16 file is 9.7 GB. Roodini also discovers 2B and INT8 files by their loader names.

For clearly separated objects in a row or column, try “the second chair from the left”, “the first and third chairs from the right”, “the middle two chairs” or “all chairs except the leftmost one”. Select can reuse the matches as you refine the request. When it cannot tell the order, it sends the original description to the model. Check the selection overlay if objects overlap or one is missing.

A short description of a garment on its own, a specified group like “the two leftmost chairs”, or quoted wording like “the word ‘OPEN’” limits the attached-parts search. This helps keep the wearer, a third object, or adjacent lettering out of the selection.

## Find or add a ComfyUI server

**In Canvas**, open **Settings › Computer → Add a computer**. Enter a name and address, click **Save computer**, then select it under **Computer for every tool**. Click **Check** to confirm that it answers.

**In the browser**, open **Engine → Find servers**. Roodini checks this computer and the nearby IPv4 network on ports 8188 and 8000, plus saved addresses on their configured ports. Choose **Add** beside a result, name it and click **Save server**. Choose it under **Shared engine**. Both views share the saved list.

**Add a computer** also accepts a hostname and port, a full HTTP(S) address, or an existing SSH alias such as `ssh://studio:8188`. For SSH, use an alias that already connects with your key and whose host key you trust. The port in the address is the ComfyUI port on that computer. An offline server can be saved and checked when it comes online. On a managed installation, choosing **Managed ComfyUI** returns to the previous local setup.

## Use a different engine for each mode

By default the tools share one computer. In **Settings › Computer**, turn on **Choose a computer for each tool**. In the browser, use **Engine → Multi-engine**. Pick a server for **Generate**, **Select**, **Edit** and **Remove**. Two tools can share a server. **Other ComfyUI URL…** accepts another address or a local forwarded port. Assignments save immediately and return when you turn this option back on. **Check** tests the computer for the current tool.

Start the selected ComfyUI servers and install each model on the server assigned to its mode. After the first use, switching tabs leaves the servers running so ComfyUI can reuse loaded models as its GPU memory permits. Separate GPUs give each mode its own memory. Grow and Local removal run inside PhotoCraft.

An existing `selection-engine.json` adds **Local WeVisOne** to the Select picker. It specifies `port`, absolute paths to `python`, `comfy_dir` (contains `main.py`) and `data_dir` (contains `models`), and an optional `cuda_device` index. Choosing this helper in Multi-engine starts it on demand. When Multi-engine is off, Select uses the shared server even if this file exists.

## Edit with an existing ComfyUI

1. Start ComfyUI on the computer with the [compatible model files](#existing-server-models).
2. Open **Settings › Computer** in Canvas and [select your server](#find-or-add-a-comfyui-server). In the browser, use **Engine → Shared engine**. Click **Check** in Edit.
3. Select the area to change and choose a ComfyUI model in **Edit**. Use **Select › All** for a selection covering the full canvas. If a model is missing, check its files and nodes on that server and its visibility in **Manage models**. For an instruction with no selection, see [Edit the whole picture](#edit-the-whole-picture).

### Automatic Edit

On ComfyUI, **Automatic** in Edit’s Model menu picks complementary methods and labels each result. For an appearance change it usually starts with Qwen. For a new or replacement object it usually starts with FIBO Turbo. For a selection covering the full canvas, it uses Qwen and H3. When FIBO is available you can compare Preserve and Replace, or two replacement seeds for a new object in a box. Automatic appears when at least two of the three model families are available. You can always select a model yourself.

For an object swap with the default settings, a preview may appear before the other options finish. Automatic can put Qwen first for a large subject, a weak replacement, a repair that spills beyond your selection or one with excessive detail. You can still compare all the results.

Automatic runs with the settings its edits were rated with (Auto-feather, FIBO's boundary match and context), whatever is saved in the panel, and saves nothing. It also gives the edit room: a tight object selection is grown so that Auto-feather's soft band lies outside the object, and a different object (a scooter for a bicycle) gets the hull of the old one's outline, a little enlarged. Pick a model yourself to use reference images or one model only. Keep and Discard add one line to `edit-choices.jsonl` in the profile with the models offered and the one kept; no pixels or prompts are stored.

For lettering, select the letters and try **Change the word COFFEE to MATCHA**. If the mask traces a single line of contrasting letters, Automatic can include the spaces inside that line. For mixed case or several words, quote both strings, as in **Replace the text “Day One” with “Day Two”**. For precise control, select the desired area and choose a specific model.

Some edits offer an additional **Local color** or **Local text** result. These run on the CPU when the original pixels and the instruction are suitable. Local text uses available system fonts for simple block capitals. Check letter shapes, old ink and edge colour before keeping a result. The normal model results remain available. A completed thumbnail can appear in the existing progress area while the other versions render. The first preview can differ from the final first choice.

### Outpaint a grown canvas

Grow the canvas in PhotoCraft (Crop past the picture's edge, or Canvas Size), select the new empty area along a side with the marquee, and run **Edit** with Automatic, or with FIBO Edit or FLUX 3 Klein picked yourself. An edit of empty canvas is an outpaint: the picture is carried on into the area, as many results as **Variations** says, drawn at the picture's own resolution with no line along the old edge. A long band is painted in parts, and bands on several sides can be selected together. It works whether the new area is the background colour (a document with a Background layer) or empty.

FIBO's results alternate between two views of the picture, and each label starts with its view. **Wide** has more of the picture in view, so it stays closer to its style and layout; it is drawn as a draft and then redrawn at full resolution, and it may show something from the picture a second time. **Close** sees only what is beside the new area. Two variations give one of each; on a picture of about a megapixel the two views are the same, so each result is drawn once. Type what the new area should show to steer it ("more beach and dunes"); "outpaint" alone works too. A band deeper than about 1400 px comes out softer, and the panel says by how much: grow the canvas in steps.

An area counts as empty canvas by what its pixels show: one flat colour, or nothing, along at least half of a side and out to the canvas's edge. A picture's own perfectly flat margin is treated the same; pick another model (Qwen, H3) to edit such an area as before. A corner is painted with the side beside it.

### Remove an object

1. Lasso the whole object and a narrow margin of background. Leave some unselected background for Roodini to sample. For a named cloud model, include the shadows and reflections you want removed in the selection. For local removal, leave **Include shadows and reflections** on to have Roodini look for them.
2. Open **Remove** and choose **Automatic** under **Kind of removal**. When the models are available, the usual two results for a selection under 1% of the picture come from RORem and LaMa. Without LaMa, Automatic can use two RORem variations. For larger selections the usual pair is FLUX 3 and RORem, with [Ideogram 4.6 Dev](#ideogram-46-dev) as a third when available. A broad subject can put Ideogram first. A thin object crossing a quiet background can put RORem first. The engine skips a repair that kept the grey guide and tries other methods if an object remains. If only some models are available, **Kind of removal** explains the choices. When none of the usual methods is available, Automatic can use H3 or choose a method based on the surrounding picture.

   For large objects on a graded backdrop, stripes or a repeating print, Automatic can show a Local preview early. It checks the proposed repair against the visible background and needs enough exposed pattern to confirm a repeat. The model alternatives still run. Leave **With its shadow and reflection** on to catch a dark contact shadow under the object. Turn it off if a neighbouring detail needs to stay outside the repair.
3. Choose **Variations** (1–5), press **Remove**, then click each result thumbnail to compare it on the canvas. You can also run another method on the same selection to add alternatives.
4. Choose **Keep** under the result you want, or **Discard** to return to the original.

**With its shadow and reflection** asks the selection model for the selected object's own shadow and its reflection, checks each find against the picture, and removes them with the object; the panel says when it took one along. On plain surroundings it also takes the object's own edge and contact shadow just outside the selection, which every method would otherwise leave as a dark line. A shadow that does not touch the object, and a reflection in a mirror beside it, are not found; select those yourself, or untick the box to remove only what you selected. When the engine is not running, the look-up starts it only if the removal needs it anyway, and if the engine is busy the removal goes ahead and the panel says the shadow was not looked for. Like Automatic Edit, Automatic Remove runs with the settings its repairs were rated with. Where the surroundings are plain (a studio backdrop, a wall, a clear sky), it also shows Local's repair as a third choice, because the other methods tend to leave a ghost or a blob there.

Remove adds a small, softly blended margin around the selection to clear outlines. The original selection stays available. Local tries different ways to continue the surrounding light or texture. On a patterned backdrop with similar colors around the lasso, Local limits its texture samples to matching background patches. This helps keep a nearby person or other object out of the repair. If several attempts produce identical visible pixels, the panel shows one copy and tells you how many distinct repairs it found.

| Situation | Method to try | What the comparison showed |
| --- | --- | --- |
| Smooth studio backdrop | Local background repair | Continued the lighting behind a character and a bottle. Works offline. |
| Wires, paving or small clutter | LaMa (Big-LaMa) | Removed a cable across a launch pad and continued paving joints. |
| Reflective object on overlapping surfaces | RORem (SDXL removal) or LaMa | Both removed a spoon from a cup and saucer. |
| Missing recognizable shape | Qwen Image 2.1 Lightning | Reconstructed a plausible wheel and a cat's eye. Other scenes retained the object or showed artifacts. |
| Water and surface bubbles | Rebuild background (FIBO Dev) | Continued bubbles behind a diver. Inspect for invented details or a visible boundary. |
| Covered lettering | Original artwork or retyping | All tested models changed or lost letters beneath an opaque label. |

Automatic advice samples the rectangular extent of a lasso and the nearby background. The removal itself uses the full selection mask. The samples describe visible lighting and texture. For a recognizable hidden feature or lettering, the situation menu lets you supply that context.

**Existing ComfyUI servers.** The chooser checks the selected server. For Big-LaMa, install [ComfyUI-RMBG](https://github.com/1038lab/ComfyUI-RMBG) there. Its LaMa Remover uses `models/RMBG/Lama/big-lama.pt` and can download the roughly 206 MB checkpoint on first use. LaMa keeps the normal repair first. For additional choices, it processes the same image and mask from different orientations and aligns each result back to the canvas. For [RORem](https://huggingface.co/LetsThink/RORem/tree/22d02de974c8dc92c717cd3431f8b0fe0eeecc3b), use these loader names. Subfolders are supported.

| Downloaded file | ComfyUI model path |
| --- | --- |
| `unet/diffusion_pytorch_model.safetensors` | `models/diffusion_models/RORem-unet.safetensors` |
| `text_encoder_2/model.safetensors` | `models/text_encoders/RORem-clip-g.safetensors` |
| `vae/diffusion_pytorch_model.safetensors` | `models/vae/RORem-sdxl-vae.safetensors` |
| Standard [CLIP-L](https://huggingface.co/comfyanonymous/flux_text_encoders/blob/main/clip_l.safetensors) | `models/text_encoders/clip_l.safetensors` |

Qwen removal uses the four-step Lightning model described above with the original image and a guide: a second copy with the selected place filled from its surroundings and outlined in red just outside the selection. The outline never reaches the result. With the object only tinted red in the guide, Qwen often left it in place. FIBO removal uses Dev with its original encoder and a locally repaired guide. If its reconstruction differs sharply from that guide, Roodini returns the local repair and identifies the fallback in the job notice. **Manage Models** controls visibility. The managed engine retains its existing removal choices.

### Connect to ComfyUI on your LAN

For a server that already accepts LAN connections, enter its address in **Add a computer**. For a server bound to its own loopback interface, enter an existing SSH alias such as `ssh://studio:8188`. Roodini opens the local forward when you connect. Each saved SSH server gets its own local port.

If you already maintain an SSH tunnel yourself, save its local HTTP address in **Add a computer**. The ComfyUI server you choose processes the image, mask, prompt and references for the job. [OpenSSH port forwarding](https://man.openbsd.org/ssh#L) · [ComfyUI server routes](https://docs.comfy.org/development/comfyui-server/comms_routes)

## Existing-server models

Edit discovers the supported MiniMax H3 Image, MOSS AnyPaint, FLUX 3 Image Klein, Qwen and FIBO checkpoints when their companion weights and nodes are available. [Generate](#generate-a-picture) offers those of them that can start from a description (all but MOSS AnyPaint and SDXL inpainting checkpoints), and [MOSS Image](#moss-image) and [Ideogram 4.6 Dev](#ideogram-46-dev). Use the [managed model catalog](#managed-engine-models) for the original Fill, Remove, Expand, and Create tools.

### MiniMax H3 Image

On an existing ComfyUI server with the native `MiniMaxH3ImageConditioning` node, use `minimax_h3_image_pruned_int8_convrot.safetensors`, `minimax_h3_image_vae_fp16.safetensors`, and either `qwen3vl_32b_minimax_h3_int8_convrot.safetensors` or `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors`. INT8 is preferred when both encoders are visible; NVFP4 requires compatible hardware. The model appears in both Edit and Remove. It uses six steps, processes a crop near 4 megapixels, and protects the area outside the selection. For Remove, **Automatic** selects H3 when it is available and visible on the current engine. The **Method** field shows which model will run. Roodini clears the selected object using nearby background, then H3 refines that area. Remove uses the selection’s feather and a small outward blend to match the surrounding surface. The completed job shows the model and server used. This discovery applies to existing servers; managed-engine installation does not install these files. [Model files](https://huggingface.co/Comfy-Org/MiniMax-H3-Image)

### MOSS AnyPaint

MOSS AnyPaint repaints the selection with MOSS-Image Base and the community AnyPaint adapter. Write a description of the finished picture, not an instruction: for example, “a green metal sign with a white arrow on a brick wall” rather than “make the sign green.” It uses eight Euler steps at CFG 1, samples a crop of about one megapixel, and protects the area outside the selection. It does not accept reference attachments. It is also a manual **Method** in Remove: Roodini writes its own empty-background description, and the model never sees the removed object, so it cannot copy it back. On frozen test scenes it removed every object without inventing a new one, but LaMa and Qwen Lightning matched the clean backgrounds more closely, especially on fine gravel and grass. **Automatic** keeps choosing H3. Because it repaints the whole selection instead of adjusting what is there, select a little background around the object and keep **Auto-feather** small; a wide inward feather lets the original show through near the selection edge.

Install the [moss-anypaint](https://github.com/alexw5702-afk/moss-anypaint) node pack (v0.2.0, MIT) on a ComfyUI build with native MOSS-Image support (v0.43.0 or later), then add these files. The AnyPaint adapter is an unofficial community release, not endorsed by the MOSS-Image authors.

| Folder | File | Source |
| --- | --- | --- |
| `models/diffusion_models` | `moss_image_base_int8_convrot.safetensors` or `moss_image_base_bf16.safetensors` | [Comfy-Org MOSS-Image](https://huggingface.co/Comfy-Org/MOSS-Image) (Apache-2.0) |
| `models/text_encoders` | `qwen3.5_9b_int8_convrot.safetensors` or `qwen3.5_9b_bf16.safetensors` | Comfy-Org MOSS-Image |
| `models/vae` | `flux2-vae_small.safetensors` | Comfy-Org MOSS-Image |
| `models/loras` | `moss_anypaint_rank32.safetensors` | [yijunwang2/moss-anypaint](https://huggingface.co/yijunwang2/moss-anypaint) (Apache-2.0) |
| `models/loras` | `lora_dmd2.safetensors` | [lodestones/MOSS-Image-Base-8-steps-dmd](https://huggingface.co/lodestones/MOSS-Image-Base-8-steps-dmd) (Apache-2.0) |

INT8 files are preferred when both precisions are visible. Use the Base model, not SFT, and the DMD2 adapter, not the older `lora.safetensors` in the same repository. KroMOSS installs that already have `kromoss_8-step_dmd2.safetensors` can use it: it is the same file as `lora_dmd2.safetensors`.

### MOSS Image

MOSS Image makes a picture from a description in [Generate](#generate-a-picture). It does not edit or remove. It runs on its own, without the AnyPaint adapter: 25 steps at CFG 2.5 with the `er_sde` sampler and skip-layer guidance, at about one megapixel. It needs a ComfyUI build with native MOSS-Image support and the `SkipLayerGuidanceDiTSimple` node, and three of the files above: a text encoder, `flux2-vae_small.safetensors` and a diffusion model. `moss_image_sft_int8_convrot.safetensors` or `moss_image_sft_bf16.safetensors` is used when the server has it, otherwise the Base file. It needs neither the moss-anypaint node pack nor the two adapters. [Model files](https://huggingface.co/Comfy-Org/MOSS-Image)

### Ideogram 4.6 Dev

Ideogram 4.6 Dev makes a picture from a description in [Generate](#generate-a-picture) and is a method in [Remove](#remove-an-object). It does not edit a selection. It is the model to pick for lettering, logos, posters and layouts: it prints the words you put in quotation marks and keeps to hex colours you name. It draws in 12 steps at 1 to 4 megapixels and takes no negative prompt.

It is listed once for each version the server has. **INT8** is the smaller one (9.6 GB, for cards from 24 GB); **BF16** is the full-precision model (18.6 GB, for cards with 48 GB or more). In tests the two drew the same picture from the same description, BF16 with slightly cleaner fine detail (a hand). On one test server INT8 took about half the time (about 3 s against 6 s for a megapixel, 14 s against 30 s for 4 megapixels); on another the two took the same time. Each version is listed again as **Magic prompt** where the server has that LoRA: the text encoder first rewrites your description into the long caption the model was trained on. That gives fuller layouts from a short description, takes about 15 s longer on a fast card and over a minute on a slow one, and adds things you did not ask for (a tagline, a date, an extra object), so use the plain entry when the wording must be exact. With the plain entry, name the background of a flat design, or it may come with a painted transparency checkerboard.

In Remove, the plain entries are a **Method**, and **Automatic** adds Ideogram's repair once a selection covers 1% of the picture, beside its other two, so you choose among three there. The model is shown the selection as flat grey and asked for the background. A blind panel of AI raters rated 129 of its removals: together with FLUX 3's and RORem's repairs it gave a good one on more pictures than those two alone (15 of 27 pictures that were kept back for the test, against 8). It rebuilds railings, grass and court lines that other methods smear. It can also put a new object where the old one stood, and it is weaker on 3D renders, on selections over a fifth of the picture and on thin parts under 1%, where Automatic does not use it. Now and then it keeps the grey instead of painting background (4 of the 129): Automatic drops such a repair, says so, and goes on to the next method. Removal runs at up to 4 megapixels, and Automatic uses the INT8 version where a server has both, because full precision made the same pictures in one and a half times the time or more. The Magic prompt entries are offered in Generate only.

It needs ComfyUI 0.48.0 or newer: an older one is not offered the model, because it would load the file as Ideogram 4. Accept the licence on the [model page](https://huggingface.co/ideogram-ai/Ideogram-4.6-dev-Comfy) to get the files; each may sit in a subfolder of its model folder.

| ComfyUI model path |
| --- |
| `models/diffusion_models/ideogram_4.6_int8_convrot.safetensors` or `ideogram_4.6_bf16.safetensors` |
| `models/text_encoders/qwen3vl_8b_int8_convrot.safetensors` or `qwen3vl_8b_bf16.safetensors` |
| `models/vae/flux2-vae.safetensors` |
| `models/loras/qwen3vl_8b_ideogram_4.6_magic_prompt_lora_bf16.safetensors` (for Magic prompt) |

Each version runs with the text encoder of its own precision where the server has both; otherwise the one it has serves both. The licence is named Ideogram 4.6 Non-Commercial; it allows commercial use only for businesses under US$1M annual revenue.

### FLUX 3 Image Klein

FLUX 3 Image Klein edits the selection in 16 steps. The selection is greyed in the picture the model sees, and the area outside it is protected. Write an instruction, such as “change the sign to bright green.” It works at about 4 megapixels and does not accept reference attachments. In blind ratings its edits scored lower than Qwen and FIBO (2.1 of 5 stars; it often changed too much).

It is also a **Method** in Remove, where it is the best-rated method on selections covering 1% of the picture or more (3.9 stars on 46 pictures, against 3.2 for RORem). Removal keeps the original surroundings fixed while the model fills the selection, so the repair matches them. It takes about 35 s on a recent NVIDIA GPU, or about a minute on large selections. **Automatic** shows its repair first once a selection covers 1% of the picture, with RORem beside it.

It needs a ComfyUI build with native FLUX 3 Klein support (the `ReferenceMultiLatent` node and the `flux3` text-encoder type) and an NVIDIA GPU that runs NVFP4 models. Accept the license on the [model page](https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy), then put the three files in a `FLUX-3-Image-Klein` subfolder of each model folder. Roodini only offers the model when all three are found at these paths.

| ComfyUI model path |
| --- |
| `models/diffusion_models/FLUX-3-Image-Klein/flux3-image-klein-nvfp4.safetensors` |
| `models/text_encoders/FLUX-3-Image-Klein/qwen3vl_4b_bf16.safetensors` |
| `models/vae/FLUX-3-Image-Klein/flux2-vae.safetensors` |

Its FLUX Kommunity License limits commercial use of the output to companies under US$5M annual revenue.

### Qwen Image 2.1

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

Both Qwen variants return a masked layer and preserve pixels outside the selection. Leave room in the selection for inserted objects and their shadows. A tight selection can clip the generated object.

### FIBO 2.0

Use a ComfyUI build that exposes `TextEncodeFibo2` and supports the `fibo2` CLIP loader and NVFP4 checkpoints. Put `qwen3vl_4b_bf16.safetensors` in `models/text_encoders` and `flux2-vae.safetensors` in `models/vae`. Put `fibo2_edit_turbo_nvfp4.safetensors`, `fibo2_dev_nvfp4.safetensors`, or both in `models/diffusion_models`. The optional `qwen3_vl_4b_nvfp4_full.safetensors` encoder adds Heretic choices alongside Original in the model dropdown. [Encoder and VAE](https://huggingface.co/Comfy-Org/Fibo-2.0) · [Edit Turbo checkpoint](https://huggingface.co/BennyDaBall/Fibo-2.0-edit-turbo-NVFP4) · [Dev checkpoint](https://huggingface.co/BennyDaBall/Fibo-2.0-dev-NVFP4)

In **Generation**, choose **Surrounding area** to give FIBO an adjustable crop around the selection, or **Full image** when the rest of the scene matters to the edit. The selection controls where PhotoCraft displays the generated layer in either case. Use **Preserve structure** to retain more of the original form, or **Replace selected content** for a larger change. Optional boundary color matching adjusts colors near the selection edge to help the edit blend in.

### SDXL

For SDXL out of the box, use the [managed engine](#managed-engine-models). Edit on an existing ComfyUI also supports verified full SDXL checkpoints with 4-channel base or 9-channel inpainting architectures. The public build’s registry starts empty. To add a checkpoint in a custom build, audit the SafeTensors header, verify the sampling workflow, and register the exact ComfyUI loader path and source ID. For the public loopback connection, including a LAN tunnel, the source ID is `local`. SDXL uses prompt and selection editing. Reference attachments are available with Qwen 2.1 and FIBO 2.0. In a Roodini source checkout, see `gimp-roodini/roodini/verified_sdxl.json` and `remote_sdxl.py` in the same folder.

### Reference images and panel layout

**Add references in Canvas.** In Generate or Edit, pick a compatible model. Click **Reference → + Add image** and choose still PNG, JPEG or WebP files (up to 16 MB and 40 megapixels each). Use the arrows to put them in prompt order, **×** to remove one or **Clear list** to start again. Click **Done**. Each tool keeps its own list for the current session.

**Try a reference edit.** Select a chair in PhotoCraft and attach a photo of patterned fabric. Ask to *reupholster the chair in the fabric from the reference, keeping the chair’s shape and the light on its folds*. Check the selection and model before running.

**For cloud models**, [allow image sending](#choose-a-cloud-model) and pick the model by name. The table shows how many reference pictures you can attach per task. Roodini accepts up to 15 attachments per list. An OpenAI edit counts the canvas as one of 16 input pictures.

| Example model in Roodini 0.51 | Generate | Edit a selection | Edit the whole picture without a selection |
| --- | --- | --- | --- |
| Runware · FLUX 3.1 | 10 | 8 | 9 |
| Runware · Nano Banana 3 | 14 | 13 | 13 |
| OpenAI · GPT Image 2.6 | 15 | 15 | 15 |
| Banana API · Nano Banana 3 | Words only | Unavailable | Unavailable |

If you exceed the model’s limit, Roodini tells you how many references it takes and stops before sending them. Remove extras or change models. If Edit offers **Run without references**, click **Choose a model that can** to keep using them. Pressing **Enter** never silently drops them.

**Automatic** never uploads attachments to a cloud service. In Generate, it looks for a visible ComfyUI model that can take the whole list. In Edit, pick a model yourself to use the attachments.

**With ComfyUI**, references go to the server you selected. In the browser, open **Reference Images** to choose or drop files. Use the labels shown beside the images in your prompt.

| ComfyUI model | Generate, first attachment | Edit, first attachment after the open picture |
| --- | --- | --- |
| Qwen Image 2.1 | `<image1>` (up to 15) | `<image2>` (up to 15) |
| FIBO 2.0 | `<image_1>` (up to 15) | `<image_2>` (up to 15) |
| MiniMax H3 Image | `<Picture 1>` (up to five) | `<Picture 2>` (up to four) |
| FLUX 3 Klein or Ideogram 4.6 with the required nodes | Describe up to four pictures in order | No attachments |

**Choose where a model appears.** For ComfyUI in **Manage models**, leave a model on **Global** to show or hide it everywhere it works. Switch to **Per mode** and check only the tools that should offer it. For a Generate-only model, leave just **Generate** checked. Automatic follows these choices. Expand shares Edit visibility. Select uses its own engine and has no model picker. Switching back to Global shows the model if any mode was checked. Existing global choices are preserved until you change them.

**Change all installed models at once.** Open **Manage models → ComfyUI → Installed** and click **Per mode for all**. This includes models hidden by search or tool filters on the selected engine. A mixed state switches all eligible models to Per mode. Existing tool choices stay in place, hidden models start unchecked and visible models start with their supported tools checked. Switch off for Global, then on to restore the saved tool choices. Changing a model individually takes precedence over that saved choice. Cloud models keep their separate controls.

Drag the Canvas toolbars to move them or choose **Settings → Toolbar placement** to reset them.

Open **Settings → Generation** and click **Save settings** to change the defaults for future jobs.

**Auto-feather selection** in **Generation** softens the layer mask inward, so the transition blends into the original along the selection edge. Adjust **Auto-feather area (%)** to control the amount. Pixels outside the selection stay untouched.

[Archived browser example of a Qwen Lightning edit](https://github.com/Omegadarling/Roodini/blob/photocraft-v0.43.1/docs/screenshots/photocraft-edit-0.20.3.png) · [Demo inputs from LightX2V](https://huggingface.co/lightx2v/Qwen-Image-2.1-Lightning-v2-RL#multi-reference-generation-1)

## What you need

- **PhotoCraft** from its [releases page](https://github.com/storytold/photocraft/releases). The upstream companion documented compatibility with PhotoCraft 0.12 to 0.16.
- **Windows 10 or 11, Linux, or macOS on Apple Silicon.**
- **A compatible GPU for local models.** 8 GB is enough for many standard SDXL and FLUX workflows. LaMa (Remove) and SD 1.5 can use less. The Qwen 2.1 and FIBO weights have higher memory and disk requirements. [AMD graphics cards](https://github.com/beckettharriman/openfill/blob/main/docs/install.md#amd-graphics-cards)
- **ComfyUI for local AI tools.** On Windows, Roodini can download ComfyUI 0.45. The main NVIDIA package is about 2 GB to download and 4.7 GB unpacked. The AMD download is about 1.7 GB. If you use Roodini for GIMP, it can find the same ComfyUI folder.
- **Python 3.10 or newer with Pillow.** You can use ComfyUI's existing Python on Windows, macOS or Linux without installing another one. Tk is optional: with it, you get a separate Roodini panel; without it, you get a tab in your default browser.
- **Disk space for local models.** LaMa is about 0.2 GB. Large checkpoints and encoders can take tens of gigabytes. [Cloud models](#choose-a-cloud-model) run at the provider and require no model download.

## Install on Windows

1. Install PhotoCraft (the `.msi`).
2. If you already have ComfyUI, you can use its Python without installing another one; see [using ComfyUI's Python](#use-comfyuis-python). Otherwise, install Python from [python.org](https://www.python.org/downloads/windows/).
3. Unzip the [PhotoCraft installer](https://github.com/Omegadarling/Roodini/releases/latest) and double-click **Install Roodini for PhotoCraft.cmd**. It adds **PhotoCraft with Roodini** to the Start menu and the desktop.
4. Open **PhotoCraft with Roodini**. The Canvas controls appear over PhotoCraft.
5. For Roodini's own AI engine, the **Set up Roodini** card opens by itself the first time (later: **Settings → Computer → Set up this computer**).
   - **AI engine not found**: press **Download the AI engine**. It downloads and unpacks in the background (a few minutes) into `%LOCALAPPDATA%\Roodini\ComfyUI`. With an AMD card it gets ComfyUI's version for AMD cards. If you already have ComfyUI, press **I already have ComfyUI** (or **Browse**) and pick the folder that has `main.py` in it (or the portable folder).
   - **No models installed**: open **Settings → Manage models**. LaMa (removing things, 0.2 GB) and DreamShaper 8 Inpainting (fill, expand and create, 2 GB) cover every tool.

If the selected Python has no Tk, the Roodini panel opens in a tab in your default browser. PhotoCraft stays in its own window. No browser is installed or chosen for you. See [using ComfyUI's Python](#use-comfyuis-python).

To remove it, run `Install Roodini for PhotoCraft.cmd --uninstall` from a command prompt in the unzipped folder. PhotoCraft stays installed, and your settings and models stay where they are.

## Use ComfyUI's Python

You do not need a second Python installation. Roodini can run in ComfyUI's Python environment on Windows, macOS and Linux. It needs Python 3.10 or newer and Pillow, which ComfyUI normally already has. Selecting this interpreter does not change ComfyUI's packages.

Open a terminal in the unzipped Roodini folder. Set the path to the Python you already use for ComfyUI, then run the installer.

Windows portable ComfyUI, in **Command Prompt**:

```bat
set "ROODINI_PYTHON=C:\ComfyUI_windows_portable\python_embeded\python.exe"
"Install Roodini for PhotoCraft.cmd"
```

macOS or Linux, for example:

```sh
ROODINI_PYTHON="$HOME/ComfyUI/.venv/bin/python" sh install.sh
```

Change the example path to match your installation. A virtual environment may be named `venv` instead of `.venv`; Windows virtual environments use `Scripts\python.exe`. Paths with spaces work. The launcher remembers the chosen Python. If you move or remove that environment, rerun the installer with its new path.

With Tk available, Roodini shows the movable Canvas controls. Without Tk, it opens the browser interface in a normal tab in your default browser on all three platforms. The page runs locally. Keep PhotoCraft open while using it. To try this without installing launchers on macOS or Linux, set the same variable and run `sh roodini-photocraft.sh`.

### After updating PhotoCraft

The launcher looks for PhotoCraft each time it starts, rather than storing a version number. An update in the usual installed location should be found automatically. Roodini keeps its ComfyUI folder setting and models separate from the PhotoCraft installation. Explicit `--photocraft` or `PHOTOCRAFT_BIN` paths take priority. Portable copies, moved apps or old symlinks may still point to an older version, so keep one intended copy in the standard location or update that explicit path. A future PhotoCraft API change may still need a Roodini update.

## Install on Linux

1. Unzip the [PhotoCraft installer](https://github.com/Omegadarling/Roodini/releases/latest) and run `sh install.sh` in the unzipped folder.
   - No PhotoCraft yet? The installer offers to download it for you (the official Linux build, SHA-256 checked, no admin rights).
2. Open PhotoCraft the usual way: from the app menu, or by opening an image in the file manager. Roodini comes with it.
3. For the managed engine, choose your ComfyUI folder or follow ComfyUI's [manual install](https://github.com/comfyanonymous/ComfyUI#manual-install-windows-linux), then use **Open model manager** to install models. [AMD on Linux](https://github.com/beckettharriman/openfill/blob/main/docs/install.md#amd-on-linux)

The installer gives PhotoCraft's menu entry to Roodini (a copy in `~/.local/share/applications` that starts PhotoCraft through Roodini). If you'd rather keep them apart, run `sh install.sh --separate-icon` and use "PhotoCraft with Roodini" instead.

To remove it: `roodini-photocraft-uninstall`. Your settings and models stay.

## Install on macOS

The upstream installer was tested with PhotoCraft 0.16.0 on an M3 MacBook Air. [Upstream test results](https://github.com/beckettharriman/openfill/tree/main/docs/evidence/macos-photocraft-2026-10-26)

1. Install PhotoCraft from its [macOS DMG](https://github.com/storytold/photocraft/releases) in `/Applications` or `~/Applications`.
2. Install Python 3.10 or newer from [python.org](https://www.python.org/downloads/macos/), which includes Tk, then run `python3 -m pip install Pillow`. You can instead use your existing ComfyUI Python with Pillow; Tk is optional. See [using ComfyUI's Python](#use-comfyuis-python).
3. Set up ComfyUI using the [Mac engine steps](https://github.com/beckettharriman/openfill/blob/main/docs/install.md#macos), or use your existing ComfyUI and models.
4. Unzip the [PhotoCraft installer](https://github.com/Omegadarling/Roodini/releases/latest) and run `sh install.sh` from the unzipped folder.
5. Open `~/Applications/PhotoCraft with Roodini.app`. For the managed engine, use **Engine** to choose your ComfyUI folder and **Manage Models** to install models such as LaMa and DreamShaper 8.

The panel floats independently; following PhotoCraft when it moves or minimizes is Windows-only. To remove Roodini, open `~/Applications/Uninstall Roodini for PhotoCraft.app`, or run `sh install.sh --uninstall`. PhotoCraft, settings and models stay.

## Using it

Choose a tool on the Canvas toolbar. To bring the panel back, use **Filter > Plug-ins > Roodini** in PhotoCraft or press **Ctrl+Alt+O** (**Control+Option+O** on Mac).

| Mode | What it does |
|---|---|
| Generate | Make a new document or layer from words and optional [reference pictures](#reference-images-and-panel-layout). Use ComfyUI or a named cloud model that accepts them. |
| Select | Click or describe an object, add or subtract matches, or grow the current selection. |
| Edit | Change a selection with ComfyUI or a cloud model. To [edit the whole picture by instruction](#edit-the-whole-picture), clear the selection and choose a compatible cloud model in Canvas. |
| Edit → Fill | Fills the selection from your prompt, or from the surroundings with no prompt. Up to 5 variations. |
| Remove | Rebuild the background behind a selected object. Try Automatic, a local patch, a ComfyUI model or a cloud removal method. |
| Expand | Add space on any side and paint the new edges. Choose a local model or a cloud model that supports expansion. In the browser, use **Edit → Expand**. |
| Edit → Create | Text to Image as a new image (square, landscape or portrait), or as a layer in the open image. With a selection, the layer fills the selection. |

Click result thumbnails to compare them in PhotoCraft. When available, **+ More** adds alternatives to the current set. Use **Keep**, **Keep all** or **Discard** to finish.

Every generated image result is a new layer with a mask (variations go into a group), and it is **one step** in PhotoCraft's history: one Undo takes a fill or a whole expand back. Keep leaves it one step, and Discard takes it back completely. Your selection stays as it was, and the clipboard is never touched.

In Canvas, use **Settings › Manage models** for model files and visibility, **Settings › Computer** for ComfyUI and **Settings › Generation** for defaults. Use **Settings › Cloud services** for provider keys and permissions.

In managed mode, Roodini starts ComfyUI in the background and stops it when PhotoCraft closes. In existing-server mode, you control the ComfyUI process.

## Managed engine models

**Downloading a model that requires a Hugging Face login?** Accept its license on Hugging Face and create a read token with the same account. Choose **This computer**, open **Settings › Manage models** and paste it into **Hugging Face key**. Click **Save**, then retry the download. Use **Forget** to remove the saved key. This key is for downloads. Paid image services have [separate provider keys](#choose-a-cloud-model).

The model manager shows what fits your graphics card. Each model has its own license; the model manager links to it. On an AMD card it marks the GGUF models (FLUX.1 Fill GGUF, Qwen Image Edit), which have been reported to give only noise on some Radeon cards.

| Model | Size | For | License |
|---|---|---|---|
| LaMa | 0.2 GB | Remove (default) | Apache-2.0 |
| MAT Places512 | 0.1 GB | Remove | **CC BY-NC 4.0, non-commercial** |
| RORem (SDXL eraser) | 6.5 GB | Remove | Apache-2.0 |
| FLUX.1 Fill object removal LoRA | 0.3 GB, on FLUX.1 Fill | Remove | MIT for the LoRA, but it runs on FLUX.1 Fill: **non-commercial** |
| DreamShaper 8 Inpainting | 2.0 GB | Fill, Expand, Create | CreativeML OpenRAIL-M |
| SD 1.5 Inpainting, Realistic Vision V6 Inpainting | 4.0 / 2.0 GB | Fill, Expand, Create | CreativeML OpenRAIL-M |
| RealVisXL V5, Juggernaut XL v9, SDXL base (with the Fooocus inpaint patch, 1.2 GB) | 6.5 GB each | Fill, Expand, Create | CreativeML OpenRAIL++-M / OpenRAIL-M |
| FLUX.1 Fill dev (GGUF Q4, GGUF Q6, full) | 10 to 27 GB | Fill, Expand | **FLUX.1 [dev] Non-Commercial License** |
| Qwen Image Edit 2511 (GGUF Q4) | 21 GB | Fill, Expand | Apache-2.0 |

The managed engine also scans your own model files. Put compatible SD 1.5 inpainting or 4-channel SDXL `.safetensors` checkpoints in `models/checkpoints`. SDXL fill uses the Fooocus inpaint patch. Put compatible FLUX.1 Fill `.safetensors` or `.gguf` weights in `models/diffusion_models` or `models/unet`. Recognized models appear as “your file.”

## Good to know

- **Use Roodini's way to open PhotoCraft** ("PhotoCraft with Roodini", or the menu entry the installer set up on Linux). A PhotoCraft opened another way has no control channel; Roodini notices and asks you to close it and open it again.
- **Images opened while it runs** (double-click in the file manager) open as tabs in the same PhotoCraft, as long as they are in your home folder.
- **8-bit round trip.** Pixels travel as 8-bit PNG files, because PhotoCraft's control channel doesn't offer direct pixel access yet ([storytold/photocraft#7779](https://github.com/storytold/photocraft/issues/7779)). On 16-bit documents the generated layer is 8-bit.
- **FLUX on 8 GB is slow.** A FLUX.1 Fill fill took about 3 minutes on the RTX 4070 Laptop GPU, and the FLUX removal LoRA about 4. RealVisXL took 25 to 45 seconds, LaMa about 5.
- **Linux on Wayland:** PhotoCraft answers Roodini only while its window is drawing. If it's minimized or fully covered when a result is ready, the panel says so and Roodini waits until you bring it back. On Windows a minimized PhotoCraft keeps working.
- **The Filter > Plug-ins entry** needs a pixel layer to be active (PhotoCraft greys out filters on groups and text). The panel works with any layer.
- **Where things are kept** — the Roodini profile is `%APPDATA%\Roodini for PhotoCraft` on Windows, `~/.config/roodini-photocraft` on Linux (or under `$XDG_CONFIG_HOME`), and `~/Library/Application Support/Roodini for PhotoCraft` on macOS. The settings file is `roodini/config.json` inside the profile. Models stay in the ComfyUI model folders.

## Known limits

Local texture synthesis and managed native LaMa work at the crop's own resolution. Existing-server Big-LaMa uses the crop at up to 1536 pixels on its longest side. Smooth-background completion estimates lighting at a smaller working size and restores it to the crop dimensions. FIBO Dev reconstructs at about one megapixel, so large repairs can look softer than their surroundings.

- **Fill** with SD 1.5 or SDXL works at no less than 60 % (SD 1.5) or 75 % (SDXL) of full resolution, in overlapping windows when the selection is large. With **FLUX** or Qwen there are no windows yet: a large selection is drawn at about 1024 px on its long side and scaled up, so a 2000 px selection comes back at about half resolution.
- **Managed Expand** draws the new area at about 1024 px and scales it up. On a 3000 px canvas the new edges can look soft. Expand in stages on large images.
- **Create** makes images of up to 1024 px on the long side with SDXL (768 px with SD 1.5), in the shape you pick. As a layer in a larger selection it is scaled up to fit.
- **Generate** draws at the model's own size and fits the picture to the layer, so a layer much larger than the model's size looks soft; on the managed engine it draws at Create's sizes. With a server's model, a canvas or selection narrower than 1:4 or wider than 4:1 is drawn at 4:1 and stretched. Variations have no picker: they all go in as layers. The job stops if the document changes while it runs.
- **Select's preview** is not read while you work in PhotoCraft, so it can be out of date until the pointer is back over the panel. With two open documents of the same size that also look the same at every checked point (two nearly empty canvases, two versions of one picture), the preview cannot tell which one PhotoCraft copied.
- **Variations** of a Remove with LaMa or MAT are all the same, so Remove makes one.
- **Shadows and reflections** are found by the selection model and can be wrong: a metal rail under a glass table can be taken as an object's reflection, and a shadow that does not touch the object, or a reflection in a mirror beside it, is not found. FLUX 3 and RORem can paint a removed object's outline back on a plain backdrop; the patch without AI, shown third there, usually does not.
- **Attached parts** can include a small patch of the object's own shadow, and very fine lines (painted rigging, power lines) are often left out.
- **ComfyUI's picture loader** can run out of address space after a few hundred different pictures in one session (ComfyUI 0.46). Roodini then clears the server's picture cache, keeping models loaded, and repeats the job once.

## How it works

PhotoCraft has no plug-in system that can reach an AI backend yet, so Roodini runs next to it:

- The launcher starts PhotoCraft with its **control channel** switched on (a local, password-protected connection for automation) and shows the Roodini panel.
- The Filter menu entry is a tiny WebAssembly filter that changes nothing. Picking it leaves a history step named after it; Roodini sees it, removes it, and brings the panel up.
- For an edit, Roodini reads the picture and selection through a merged duplicate. It runs the chosen method, builds the result layers in a scratch document and copies them back in one command.

| Step | PhotoCraft commands |
|---|---|
| Read the image and selection | `image.duplicate` (merged), `select.saveSelection` into the duplicate, `channel.duplicate`, `app.save` |
| Build the result | `app.open` of a canvas-sized PNG per layer, `layer.copyToDocument`, `select.loadSelection`, `select.modify.expand` / `feather`, `layer.layerMask.revealSelection`, `layer.new.group` |
| Put it in the document | one `layer.copyToDocument` |
| Expand | `image.crop` past the canvas edges, then the steps made into one with `history.newSnapshot` and `history.selectSnapshot` |
| Keep and Discard | `history.deleteState` (only while the history is as Roodini left it) |
| Menu entry | `plugin.install`, then `document.inspect` and `history.deleteState` |

Run `python -m unittest photocraft/tests/test_companion.py` locally without PhotoCraft. With PhotoCraft running, `photocraft/e2e/run_e2e.py` exercises the panel API and `photocraft/e2e/run_bar_e2e.py` exercises the panel and Filter menu. Use a test installation for `photocraft/e2e/smoke_install.py`, which installs, starts and uninstalls the companion.

## Credits and license

Roodini for PhotoCraft is Apache-2.0 (see `LICENSE`). It runs on [ComfyUI](https://github.com/comfyanonymous/ComfyUI), [comfyui-inpaint-nodes](https://github.com/Acly/comfyui-inpaint-nodes) by Acly (LaMa, MAT and the Fooocus inpaint patch) and [ComfyUI-GGUF](https://github.com/city96/ComfyUI-GGUF) by city96 (the FLUX and Qwen GGUF files), which Roodini adds to ComfyUI when a model needs them. The models belong to their authors under the licenses above. PhotoCraft is by its own authors; Roodini is not affiliated with it.

The installer adds **Uninstall Roodini for PhotoCraft** to the Windows Start menu, Linux app menu and macOS `~/Applications`. Open it and confirm; PhotoCraft, settings and models stay. The Mac installer and command-line uninstall passed on an M3; the confirmation dialog still needs a hands-on check.
