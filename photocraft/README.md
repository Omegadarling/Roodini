<a id="help-top"></a>

# Roodini for PhotoCraft

Roodini adds five AI tools to the [PhotoCraft](https://github.com/storytold/photocraft) image editor: **Select**, **Remove**, **Edit**, **Expand** and **Generate**. The AI runs on your own computer, or on another one of yours. Your pictures go to a company only if you turn on [Cloud services](#help-cloud).

[How it works](#help-how) · [Set it up](#help-install) · [First removal](#help-first-removal) · [First edit](#help-first-edit) · [First picture](#help-first-picture) · [Every tool](#help-toolbar) · [Something went wrong](#help-trouble) · [Shortcuts](#help-shortcuts)

<a id="help-how"></a>

## How Roodini works

![Four steps. 1, you show where, with a selection. 2, you pick a tool. 3, an AI model paints. 4, you get new layers and your photo stays as it was.](roodini_photocraft/help/how-it-works.jpg)

PhotoCraft stays your editor. Roodini runs beside it and lays a small toolbar over your picture.

1. **You show where.** Make a selection with any PhotoCraft tool, or let Roodini’s **Select** make one. Roodini works inside it.
2. **You pick a tool.** Some need words.
3. **An AI model paints.** A model is a file that has learned one kind of work. Models run in ComfyUI, a free program that Roodini calls the *AI engine* and starts for you.
4. **You get new layers.** Look at the results and keep one; the others go. Roodini never paints on your own layers.

| Tool | Selection | Words | What you get |
| --- | --- | --- | --- |
| **Select** | Makes one | If you like | An ordinary PhotoCraft selection |
| **Remove** | Needed | None | The background, where the thing was |
| **Edit** | Needed | Needed | The change, or something new such as a cat, inside the selection |
| **Expand** | None | If you like | A larger picture, with the new part painted |
| **Generate** | Fills one if there is one | Needed | A new picture, or a new layer over yours |

<a id="help-install"></a><a id="before-you-start"></a><a id="what-you-need"></a><a id="install-on-windows"></a><a id="install-on-linux"></a><a id="install-on-macos"></a><a id="use-comfyuis-python"></a>

## Set it up

These steps are for 64-bit Windows 10 and 11. On [Linux](https://github.com/Omegadarling/Roodini/blob/main/docs/install.md#linux) or a [Mac with Apple silicon](https://github.com/Omegadarling/Roodini/blob/main/docs/install.md#photocraft-on-macos), follow that page instead.

1. [Download Roodini for Windows](https://github.com/Omegadarling/Roodini/releases/latest/download/Roodini-for-PhotoCraft-Windows.zip), 40 MB.
2. Open the downloaded file, then the folder in it, and double-click **Install Roodini for PhotoCraft**. If Windows asks whether to run it, click **Run**. If it blocks the file instead, [do this](https://github.com/Omegadarling/Roodini/blob/main/docs/install.md#windows).

![Left, the window Set up Roodini with one question and the green button Set it up. Right, a card in PhotoCraft that says: paint over the balloon.](roodini_photocraft/help/set-up.jpg)

That is all. A window says what your computer can do and how much there is to download, and asks one question. After **Set it up**, Roodini gets everything else: PhotoCraft, the AI engine and its models. PhotoCraft opens by itself after a few minutes, with a sample picture for your first removal, while the rest is still loading. If you [have ComfyUI already](https://github.com/Omegadarling/Roodini/blob/main/docs/install.md#use-a-comfyui-you-already-have), or want the AI to run on another computer, choose **Other ways** in that window.

From then on, open **PhotoCraft with Roodini** from the Start menu or the desktop. PhotoCraft’s own icon opens it *without* Roodini, and so does double-clicking a photo.

Roodini starts and stops the AI engine for you; this guide calls it *Roodini’s own engine*. More models are in **Settings › Manage models › Available**. Settings is the sliders button beside Roodini’s **×**.

A graphics card with 8 GB of memory is a good start; **Task Manager › Performance › GPU** shows what yours has. 4 GB is enough for edits and for removing small things; people come out less clean.

You need not wait for all of it. Small things in plain places, such as a sky, can be removed without the AI. The line below **This computer** says how far it is: click it for more. When it says **ready**, everything works. The first run takes longer.

<a id="help-first-removal"></a>

## Your first removal

![1, a loose outline around a person and their shadow. 2, the green Remove button. 3, the beach without the person.](roodini_photocraft/help/first-removal.jpg)

Roodini shows you this once on a picture of its own: a card says each step, a ring marks the button, and **Show me** does it for you. To see it again, open **Settings › Set up Roodini** and click **Show me a removal**.

1. Click **Remove** in Roodini’s toolbar. Take the brush on the bar below it and paint over the whole thing: hair, feet, bag **and shadow**. It need not be neat. A loose line around it with PhotoCraft’s Lasso does the same.
2. Click the green **Remove** on the same bar.
3. The result appears in your photo. Click the small pictures to compare, and hold down **Hold for original** to see the photo as it was.
4. The green button, **Keep only 1** or **Keep result**, keeps the one you see. **Discard** takes them all out.
5. To save or send the new picture: **File › Export › Export As** in PhotoCraft’s menu, then JPG.

Is something left over? Discard, paint over it with the brush on the Remove bar and run again; your selection is still there. If the place looks smeared, get **Remove people and large things** in **Settings › Set up Roodini**.

<a id="help-first-edit"></a>

## Your first edit

1. Select what should change, and nothing else. For a coat, click **Select**, type *the coat* and press **Enter**.
2. Click **Edit**, describe what should be there, such as *a blue wool coat*, and press **Enter**.
3. Keep the result you like.

That is the form for DreamShaper, the small starter model, and for RealVisXL. Qwen and most larger models take an instruction: *make the coat blue*. [More about words](#help-edit-words)

<a id="help-first-picture"></a>

## Your first picture

1. Click **Generate** and describe the picture: *a lighthouse at dusk*. No photo needs to be open.
2. With a photo open, choose **New image** for a picture of its own, or **New layer** to lay it over your photo. To add something *to* the photo, use Edit instead.
3. Click **Generate**.

---

<a id="help-toolbar"></a><a id="technical-details"></a><a id="using-it"></a>

# Every tool

## The toolbar

![The toolbar with numbers: 1 the Roodini name, 2 the five tools, 3 the computer, 4 Settings, 5 the cross, 6 the bar of the tool you picked.](roodini_photocraft/help/toolbar.jpg)

1. **Roodini**: click the name to hide everything. A small kangaroo, Joey, stays; click it to bring the toolbar back. **Ctrl+Alt+O** does both. Hide the toolbar whenever you want to judge a result.
2. **The five tools.** Picking one only opens its bar or card.
3. **The computer** that does the AI work, with a light and a word. Click it to choose another.
4. **Settings.** Help and shortcuts are in there too, and a **?** that opens this guide.
5. **×** hides the toolbar like number 1. Running jobs go on.
6. **The bar or card** of the tool you picked. The green button starts the work.

| The word beside the light | What it means |
| --- | --- |
| **ready** | You can start. |
| **connecting…**, **starting…** | Wait a moment. The engine’s first start takes about a minute. |
| **not installed**, **no model yet** | Click it to get what is missing. Select has [its own model](#help-select), so it can say this while the other tools are ready. |
| **setting up**, **waiting**, **paused** | Roodini is getting its AI. Click the words to see how far it is. You can work meanwhile. |
| **needs you** | Something is in the way that only you can end. Click it: a card says what, and has a button for it. |
| **not running** | Click it, open its settings, tick **Start the AI engine with PhotoCraft** and click **Save settings**. |
| **not answering** | See [If something goes wrong](#help-trouble). |

- **Move it:** drag the toolbar by an empty spot, such as the thin line beside its name. The dots on the lower bar change the place for that tool only: pick another, and the toolbar is back where it was. Right-click for **Reset all positions**, or use **Settings › Toolbar placement**.
- **Hints:** rest the pointer on a control, and a small card says what it does, often with a picture. **F1** then opens this guide at the right place. In **Settings › Hints** you can have words only, or none.
- **Icons without words:** PhotoCraft’s window is small, or **Compact toolbar** is on. Rest the pointer on an icon to read its name.
- **It disappears for a moment:** a PhotoCraft dialog is open. Close it and the toolbar returns.
- **PhotoCraft’s shortcuts do nothing:** the cursor is in one of Roodini’s text boxes, or one of its cards is open. Press **Esc**, or click the picture’s tab in PhotoCraft. On macOS and Linux the keyboard stays with Roodini after every click on it.

<a id="help-selections"></a>

## Selections: show Roodini where

Roodini works on whatever PhotoCraft has selected, no matter which tool made it. It works the other way round too: what Roodini’s **Select** makes is an ordinary PhotoCraft selection. You can add to it, invert it, save it or use it with any PhotoCraft tool.

![Four selections of the same person. Exact and loose are fine. Cut off leaves the feet and the shadow. Far too big repaints everything inside.](roodini_photocraft/help/how-loose.jpg)

Tick **Include shadows and reflections** in Remove when the shadow lies outside the line. With a loose selection Roodini finds it most of the time; to be sure, draw around the shadow too.

| You want to select | Use |
| --- | --- |
| One clear object | Roodini’s **[Select](#help-select)**: click it, or type what it is. Or PhotoCraft’s Object Selection: drag a box around it. |
| Something small or simple | PhotoCraft’s Lasso, drawn loosely |
| The main subject, or the sky | **Select › Subject** or **Select › Sky** in PhotoCraft’s menu |
| Everything but the subject | **Select › Subject**, then **Select › Inverse** |
| An exact edge, from a rough outline | Lasso it, then click **[Make exact](#help-select-exact)** in Roodini’s Select |
| A little more or less | The brush and the eraser on the [Remove bar](#help-remove), or **Grow** |
| Hair, fur and other soft edges | Select it first, then click **[Edges…](#help-select-edges)** in Roodini’s Select, or choose **Select › Select and Mask** in PhotoCraft’s menu. It is the same. |
| The whole picture | **Select › All** in PhotoCraft’s menu |

**Grow** is on the Remove bar. Click the word to widen the selection by the pixels shown beside it. Click the number to change it, up to 500. It needs no AI.

**After you keep a result,** the layer you worked on is chosen again, so PhotoCraft’s Object Selection, Quick Selection and Magic Wand work on your photo. They see it as it was before the change. To select on what you see now, tick **Sample All Layers** in the options bar; each tool has its own tick. **Select › Subject** has none, so use Object Selection instead. Roodini’s Select always sees everything.

<a id="help-select"></a><a id="select-an-object"></a>

## Select

![A toaster lights up under the pointer. One click selects it.](roodini_photocraft/howto/select.jpg)

Click **Select** in Roodini’s toolbar. **Pick** is lit now, and your picture answers:

- **Click it.** What the pointer rests on lights up. If nothing lights up, click all the same: Roodini then looks more closely at that place, and what it finds lights up from then on.
- **Drag a box** or draw a loop around something small, or something that stands close to others.
- **Type it** and press **Enter**. [What you can type](#help-select-words)

![A box dragged around a bowl of lemons, close to its edges.](roodini_photocraft/howto/select-box.jpg)

A click takes the whole thing. For an arm, a wheel or an eye, [move the slider](#help-select-part).

The line below says how much is selected. If a pick went wrong, **Undo** takes it back. You can go on clicking while Roodini works: up to three picks wait their turn.

While **Pick** is lit, PhotoCraft’s own tool rests: its options bar says that the tool has no options, and the button with the three dots is lit. Shortcuts, menus, the wheel and the Space bar work as always, and the right button opens the menu of your own tool. A tablet pen should pick too, with its side button as the right button; that was not tried with a real pen yet. Press **Esc** or **Pick** and your tool is back. Or choose any tool in PhotoCraft: it works at once, and Pick goes off. After you open PhotoCraft, Pick is off until you press it.

Sometimes the line says that the object has more attached to it, such as a leash, a kite’s string or a bin’s wheels. **Add it** takes that along.

To light things up, Roodini reads the picture as soon as the pointer rests on it. If the picture has several layers, PhotoCraft shows a copy of it in front for a moment.

Select needs its own model, WeVisOne-VL. The setup gets it with the others; until then the card says when it is there, and **Get it first** has it downloaded next. If you have never used the setup, Select offers the model with its size. **Settings › Manage models** has it too.

<a id="help-select-part"></a>

### Take a part, not the whole thing

![One place on a toy robot, with the slider at three places. First the whole robot lights up, then its face, then one eye.](roodini_photocraft/howto/select-part.jpg)

**A click takes** is a slider. At the left, a click takes the whole thing, such as a person or a robot. Each step to the right takes a smaller part: the head, then the face, then an eye. What lights up under the pointer is what the click will select.

In a new picture Roodini has to find the parts first. That takes a few seconds, and those it has found light up already. If a part does not light up, rest the pointer on it for a moment, or just click: Roodini then looks at that very place. If there is none, the click selects the whole thing, and Roodini says so. Then drag a box around the part, or [type what it is](#help-select-words).

The slider stays where you put it, also in the next picture. It counts for clicks only: a box and your words say for themselves what you mean.

<a id="help-select-more"></a>

### Add, take away, keep the overlap

![With Shift held, a click on the bowl adds it to the toaster, which is selected already.](roodini_photocraft/howto/select-add.jpg)

The keys are those of PhotoCraft’s own tools:

| Hold | What a click or a box does |
| --- | --- |
| nothing | Starts a new selection |
| **Shift** | Adds |
| **Alt** | Takes away |
| **Shift+Alt** | Keeps only what both have in common |

The four small buttons beside **Pick** do the same without a key, also for what you type.

<a id="help-select-words"></a>

### Say what to select

![Someone typed the lemons, and the lemons in the bowl are selected.](roodini_photocraft/howto/select-words.jpg)

Type it and press **Enter** or **Find**: *the red cup*, *all chairs*, *the second window from the left*, *the person on the right with the backpack*. Roodini looks for it in the whole picture.

<a id="help-select-exact"></a>

### Make a rough selection exact

![Left, a rough lasso around a knife block. Right, exactly the knife block is selected.](roodini_photocraft/howto/select-exact.jpg)

Draw roughly around something with any PhotoCraft tool, such as the lasso. **Make exact** then selects the exact object in it. Two things in one outline become two exact objects. Where nothing clear is in it, your outline stays as it is.

The wand on the [Remove bar](#help-remove) does the same.

<a id="help-select-paint"></a>

### Paint what is missing

![The round Selection Brush paints over a bowl. What it has painted is selected.](roodini_photocraft/howto/select-paint.jpg)

**Paint** switches on PhotoCraft’s Selection Brush, also with nothing selected yet. Paint on the picture to add, hold **Alt** to take away. The keys **[** and **]** change its size. Press **Pick** to go on clicking. Your own tool is back as soon as you press **Paint** again or leave Select.

<a id="help-select-edges"></a>

### Hair and soft edges

![The same person, seen from behind, cut out twice: left with a hard, ragged edge, right with a soft one.](roodini_photocraft/howto/select-edges.jpg)

**Edges…** opens PhotoCraft’s Select and Mask for what is selected. It is made for hair and fur, and it makes an edge a little tighter, wider or softer.

### On macOS and Linux

![The Select card and the Refine mask card, numbered: 1 the text box, 2 the arrow, 3 the box, 4 Replace, Add and Subtract, 5 Select what is inside my selection, 6 the Refine mask card.](roodini_photocraft/help/select-card.jpg)

There Select is a card with a small preview. On Windows you see it only where nothing can light up on the picture: while PhotoCraft’s view is turned, while the picture has a window of its own, or while PhotoCraft is on a second screen with another scale.

- **By words (1).** Type what it is and press **Enter**.
- **By a click (2).** Press the arrow. The **Refine mask** card (6) opens. Click the object in its preview, then press **Select object**.
- **By a box (3).** Press the box button and drag a box around the object there. This is the best way for small or overlapping things.
- **A click takes** is the same slider as on Windows: [the whole thing, or a part of it](#help-select-part). Here nothing lights up, so the first click on a part takes a few seconds longer.
- **Replace**, **Add** and **Subtract** (4) stay as you set them. For a second object choose **Add** and pick again. Shift and Alt do this in PhotoCraft’s tools, but not here.
- **Include attached parts** also takes what belongs to the object: a leash, a kite’s string, a bin’s wheels. Untick it to pick only one part; that is quicker, too.
- **Select what is inside my selection** (5) does what **Make exact** does on Windows.
- **Brush on the picture** switches on PhotoCraft’s Selection Brush, to paint in what is missing. Its size is set in PhotoCraft’s options bar.
- **Overlay** shows the selection in colour, in the small preview. **Refine mask** lets you paint there; click **Apply mask** when you are done.

**The words in the text box are for Enter and the green Select only.** A click, a box and **Select what is inside my selection** do not use them.

<a id="help-remove"></a><a id="remove-an-object"></a>

## Remove

![The Remove bar, numbered: 1 the method, 2 the brush, 3 the eraser, 4 the wand, 5 Grow, 6 Remove.](roodini_photocraft/help/remove-bar.jpg)

Remove also repaints a narrow band around your selection, so that no outline stays.

1. **The method.** Leave it on **Automatic**.
2. **The brush** adds to the selection. It is PhotoCraft’s own Selection Brush, and it works with nothing selected yet: paint over the thing you want gone.
3. **The eraser** takes away from the *selection*. It does not erase the picture.
4. **The wand** [makes a rough selection exact](#help-select-exact).
5. **Grow** widens the selection. Click the word itself; the number beside it only sets by how much.
6. **Remove** starts.

The line below says how much of the picture is selected and how many results to expect. Click *Selected* to correct the edge in a small preview.

**Automatic** tries the methods that did best for a selection of that size, and you keep the best result. How many you get depends on the models you have:

| You have | You get |
| --- | --- |
| LaMa only | One result. It is good for things up to about 1% of the picture, a tenth of its width and height. Larger places can look smeared. |
| RORem as well | Two results |
| FLUX 3 or Ideogram on [your own ComfyUI](#help-computers) | For larger things, FLUX 3 makes one of the two and Ideogram adds a third |

On a plain wall, backdrop or clear sky, Automatic can add a **Patch without AI**. **+ More** on the results card tries one more method.

<a id="help-remove-shadows"></a>

### Shadows and reflections

**Include shadows and reflections** looks for the object’s own shadow and reflection and takes them along. It uses Select’s model, so get that first.

It works best on an exact selection, such as Roodini’s Select makes. After a loose lasso or brush it finds most shadows too, and takes 2 to 4 seconds longer. If one stays, **draw around the shadow yourself**. It usually misses a shadow that does not touch the object, and a reflection in a mirror beside it. With a cloud model you picked it does not look at all.

After the run a line says what was found. *No shadow or reflection was found* can also mean that there is none left. Look at the photo to be sure.

<a id="help-remove-methods"></a>

### Choose a method yourself

Click **Automatic** to see the methods your computer has.

| In the list | Good for |
| --- | --- |
| **LaMa** | Wires, patterns, small things. Fast. |
| **RORem** | People and objects of every size, and shiny things. |
| **FLUX 3** | Medium and large objects |
| **Ideogram 4.6** | Railings, grass and lines |
| **Qwen Lightning** | Shapes hidden behind the object, such as a wheel |
| **FIBO Dev** | Water and bubbles. Slow. |
| **Patch without AI** | Plain backgrounds. Fast, and it needs no engine. |

No method can bring back lettering that was hidden behind the object.

<a id="help-edit"></a><a id="automatic-edit"></a>

## Edit

![The Edit card over a photo of a sofa. The sofa is selected and the text says make the sofa dark green velvet.](roodini_photocraft/help/edit-card.jpg)

![Before, a grey sofa. After, the same sofa in dark green velvet, with its cushions unchanged.](roodini_photocraft/help/edit-result.jpg)

1. Select what should change, and nothing else. The cushions stayed as they were because they were not selected.
2. Click **Edit** and write what you want. The words in the picture suit a larger model. For DreamShaper, write *a dark green velvet sofa*.
3. Press **Enter** or click **Run edit**. **Shift+Enter** starts a new line.

- **The model.** On Roodini’s own engine the button shows the model it will use. With a [ComfyUI of your own](#help-computers) that has at least two of Qwen Image 2.1, FIBO and MiniMax H3, there is also **Automatic**: it tries more than one and lets you compare.
- **Results 1–5** is how many to make. Automatic can make more, also one called **Colour without AI** or **Lettering without AI**.
- **Reference** attaches [pictures to follow](#help-references).
- **History** brings back earlier prompts. So do the **Up** and **Down** keys.
- **The sliders button** on this card opens **Advanced settings**: a fixed [seed](#help-words), things to avoid, and how strong the change is.
- **An amber line** such as *This area will be drawn at 50%* means the result will be [softer than your photo](#help-soft). Roodini’s own engine does not warn you: look for the percentage on the finished result.

<a id="help-edit-words"></a>

### Say it the right way

| Your model | Write | For example |
| --- | --- | --- |
| Qwen, FIBO, FLUX 3, MiniMax H3 and most cloud models | What should **change** | *make the coat blue* |
| DreamShaper, Realistic Vision, RealVisXL, other Stable Diffusion models and FLUX.1 Fill | What should **be there** | *a blue wool coat with a hood* |

- For something new, such as a cat, select the space it needs, with its shadow.
- For lettering, use a model from the first row and quote both texts: *replace the text “Day One” with “Day Two”*.
- For two colours, name each colour and its place: *make the jacket navy and the buttons gold*.

<a id="help-edit-whole"></a><a id="edit-the-whole-picture"></a>

### Change the whole picture

To turn a sunny afternoon into night, the model must see the whole scene.

- **On your computer:** choose **Select › All** in PhotoCraft’s menu. Use **Automatic** or Qwen. MiniMax H3 does it too, where its [license](#help-models) allows that. FIBO does this badly, and the models Roodini downloads would mostly paint a new picture instead.
- **With a cloud model:** clear the selection and pick a model such as **Runware · FLUX 3.1**. The card then says **Edit whole picture**. With a selection, **Whole picture** and **Only the selection** switch between the two. **Some models have no such switch and always change the whole picture**, such as Nano Banana 3 on OpenRouter. Read the title of the card before you run.

<a id="help-expand"></a><a id="outpaint-a-grown-canvas"></a>

## Expand

![The Expand card. The Right field says 400, and the small picture shows the new strip on the right.](roodini_photocraft/help/expand-card.jpg)

![The same room, now 400 pixels wider on the right. A dashed line marks the old edge.](roodini_photocraft/help/expand-result.jpg)

1. Click **Expand**. No selection is needed.
2. Drag an edge or a corner of the small picture outward, or type the pixels for **Left**, **Top**, **Right** and **Bottom**.
3. If you like, say what the new area should show.
4. Click **Expand**.

- **On Roodini’s own engine** the new part of a large photo comes out soft, however narrow it is. Leave the picture alone while it runs. **Cancel** brings the old canvas back. If you changed the picture meanwhile, Roodini leaves it as it is and tells you: press **Ctrl+Z** until the old canvas is back.
- **On a ComfyUI of your own**, Expand needs FIBO or FLUX 3. With FIBO you usually get two results: for **Wide** the model saw more of the picture, for **Close** only the edge beside the new part. If you add a lot at once it comes out softer; add it in two steps.
- **Discard** after Expand brings the old canvas back. **Bring back** returns the Expand, until you run a tool again.

With FIBO or FLUX 3 you can also enlarge the canvas in PhotoCraft, select the empty strip and use **Edit**. Write what it should show, or just *outpaint*.

<a id="help-generate"></a><a id="generate-a-picture"></a>

## Generate

![The Generate card with a prompt about a red vintage bicycle.](roodini_photocraft/help/generate-card.jpg)

![Left, a generated red bicycle against a blue wall. Right, the same picture after asking for flowers in its basket.](roodini_photocraft/help/generate-result.jpg)

1. Click **Generate** and describe the picture: what it shows, where, and in what light.
2. Choose where it goes:
   - **New image** is a picture of its own. Pick a shape, such as 16:9, and a size in megapixels (MP).
   - **New layer** lies over the open picture. If something is selected, it fills only that; **Whole picture** switches to the full canvas. It never looks at the photo below it. To add something that fits into the scene, use Edit.
3. Click **Generate**.

The line under the text shows the size in pixels. In a new layer, *drawn at 31%* means that the model paints it smaller and Roodini enlarges it. Each model has its own size: DreamShaper and other Stable Diffusion models draw small pictures, FLUX 3 and MiniMax H3 up to about 4 MP.

**Change this one** on the results card keeps the picture and opens Edit with all of it selected. With a small model, first select only the part to change.

**Recent** shows the last five pictures since you opened PhotoCraft. After **Keep all**, a click switches between those of the last run. **Shift-click** one to use its words again.

<a id="help-results"></a><a id="where-results-go"></a>

## Choose a result

![The results card, numbered 1 to 7.](roodini_photocraft/help/results.jpg)

1. **The small pictures.** Click one to put that result into your photo.
2. **Hold for original** shows the photo as it was, for as long as you hold it down.
3. **Compare** shows before and after side by side. When other layers lie above the one you work on, 2 and 3 show the picture without them, and say so.
4. **Discard** takes all the results out.
5. **+ More** makes more with the same settings and the same selection, also when you have selected something else since. With a cloud model you pay again.
6. **Keep all** keeps every result as a layer. Only the one you chose is visible.
7. **Keep only 1** keeps the one you see and removes the others. With a single result it says **Keep result**, **Keep edit** or **Keep**.

After Generate the card has **Change this one** instead of 2, 3 and 5.

You can work on while a run goes on, also in another picture. Results that come meanwhile wait until you are back in theirs, or until your hand rests. The card says so, and **Add results** brings them in at once.

**A percentage** on a small picture says how sharp that result is, not how good. Without one it is about as sharp as your photo, except after Generate or from a cloud model: those never show one.

**While results wait, PhotoCraft’s dotted outline is hidden,** so that you can see the edge. Keep or Discard brings it back.

**Did you throw away too much?** **Bring back** is in the line under the tool. On macOS and Linux, click the picture’s tab in PhotoCraft before you undo there.

| You pressed | To get it back |
| --- | --- |
| **Discard** | **Bring back**, until you run a tool again. Selecting and **Grow** do not end it. After an Expand it enlarges the canvas again; after a **New image** from Generate it opens the picture again. |
| **Keep only** | **Bring back**, just as long. **Ctrl+Z** would take out the kept one instead. |

While a job runs you can go on working. **Cancel** stops it and changes nothing. Only while [Expand](#help-expand) runs on Roodini’s own engine, leave the picture alone. With **Automatic**, **Stop and use this one** keeps what is finished. If your picture changed in the meantime, Roodini asks before it adds an edit or a removal.

<a id="help-soft"></a>

### Why a result looks soft

Every model paints at its own size, often about one megapixel. A larger area is painted small and enlarged to fit. *Qwen · 58%* means it was painted at 58% of your picture’s resolution. For a sharper result, select a smaller area or do it in parts.

<a id="help-layers"></a>

## Layers

![PhotoCraft’s Layers panel while results wait: a folder with two results above the photo’s own layer.](roodini_photocraft/help/layers.jpg)

Results arrive as new layers with a mask, directly above the layer you had chosen and the results you kept there. Text and logos above them stay on top.

When a picture has several layers, a button on the bar or card says which ones Roodini looks at:

- *Your layer’s name* **and below** (the default) uses the chosen layer, the results you kept on it, and everything under it.
- **Whole picture** uses everything you see and puts the result on top. It does not change your selection.

After a Keep or a Discard, the layer you worked on is chosen again. A result that covers the whole picture stays chosen, because nothing shows of the layer under it, and so does a new layer from Generate.

Roodini’s results directly above your layer count as part of it, so the next job sees them. Roodini knows them by their names: a layer you rename counts as your own. To go on from one result without those above it, click it in the Layers panel.

PhotoCraft puts a new layer directly above the chosen one, so under the results you kept. Before you add text or a colour layer such as Curves, click the topmost layer in the Layers panel. If you forgot, drag the new layer up: **Edit** and **Remove** say so while it is chosen. To paint or heal on a repaired place, click the layer of that result first: what you paint on your photo lies under it and does not show.

<a id="help-references"></a><a id="reference-images-and-panel-layout"></a>

## Reference pictures

A reference shows the model something words can’t: a fabric, a face, a style.

1. In Edit or Generate, pick a model from the table below: one on your own ComfyUI, or a cloud model. The models Roodini downloads do not take references.
2. Click **Reference › + Add image**. PNG, JPEG and WebP files work, up to 16 MB each.
3. Say how to use them: *reupholster the chair in the fabric from the reference, and keep its shape*.

The arrows change the order and **×** takes one out. Edit and Generate keep separate lists until you close Roodini. In Edit your own picture is number one, so the first reference is number two.

| Model | Call the first reference, in Generate | In Edit | Most you can add |
| --- | --- | --- | --- |
| Qwen Image 2.1 | `<image1>` | `<image2>` | 15 |
| FIBO 2.0 | `<image_1>` | `<image_2>` | 15 |
| MiniMax H3 | `<Picture 1>` | `<Picture 2>` | 5 in Generate, 4 in Edit |
| FLUX 3 and Ideogram 4.6 | “the first picture” | not possible | 4 |
| Runware · FLUX 3.1 (cloud) | “the first picture” | “the reference” | 10 in Generate, 8 or 9 in Edit |
| OpenAI · GPT Image 2.6 (cloud) | “the first picture” | “the reference” | 15 |

**Automatic** in Edit does not use references. Roodini says so and offers **Choose a model that can**. It never sends references to a paid service unless you picked that model yourself.

---

# Settings and services

<a id="help-settings"></a><a id="settings"></a>

## Settings

![The Settings card with its entries.](roodini_photocraft/help/settings-card.jpg)

Click the sliders button beside the computer’s name.

| Entry | What it is for |
| --- | --- |
| **Settings › Set up Roodini** | Every part of the AI on this computer: get one, take one off, **Check everything**, repair the AI engine, or take the AI off. **Show me a removal** is there too. Not in the list if all your tools work on another computer. |
| **Settings › Computer** | [Which computer does the AI work](#help-computers), and Roodini’s own AI engine |
| **Settings › Cloud services** | [Paid services](#help-cloud). Off until you turn them on. |
| **Settings › Manage models** | [Get models](#help-models) or uninstall them, and choose which ones each tool lists |
| **Settings › Generation** | On Roodini’s own engine: how long a model works on a picture (**Steps**), how closely it follows your words, and how the edges blend in. On [a ComfyUI of your own](#help-computers): the edge of an edit and options for FIBO, only for an Edit with a model you picked yourself. |
| **Settings › Toolbar placement** | Nine places for the toolbar, the compact toolbar with icons only, and the way back to the default |
| **Settings › Updates** | [A newer Roodini](#help-updates), and whether Roodini looks for one by itself. When there is one, this entry says **Update to** and its number. |
| **Settings › Help and shortcuts** | What each tool does, the shortcuts, this guide, the version and the way back to the one before |
| **Settings › Rate results** | Stars and notes for your own records. They stay on this computer. After a few ratings, Roodini shows the methods you like first. |
| **Settings › Hints** | The small cards that say what a control does: with pictures, words only, or off |
| **Settings › Interface size** | Larger or smaller toolbars and text, from the next start |

<a id="help-models"></a><a id="managed-engine-models"></a>

## Models

A model is a file that has learned one kind of work. **Settings › Manage models** lists them with their size: yours under **Installed**, the rest under **Available**. **Download** gets a model with everything it needs. The list does not say what fits your graphics card, so compare the last column with your card’s memory.

| Model | Good for | Download | Graphics memory |
| --- | --- | --- | --- |
| **LaMa** | Removing wires and small things | 0.2 GB | 2 GB |
| **RORem** | Removing people and larger things | 6.5 GB | 8 GB |
| **WeVisOne-VL**, smaller | Select, shadows | 2.7 GB | 4 GB |
| **WeVisOne-VL**, more exact | Select, shadows | 4.6 GB | 8 GB |
| **DreamShaper 8** | Edits, Expand and new pictures, fast | 2 GB | 4 GB |
| **Realistic Vision 6** | The same, for photos | 2 GB | 4 GB |
| **RealVisXL 5** | The same, sharper and slower | 6.5 GB, and 1.2 GB for a helper file | 8 GB |
| **FLUX.1 Fill** | Edits and Expand with the finest detail in small areas, slow. Not for commercial use. | 10 to 27 GB | 8 to 16 GB |
| **Qwen Image Edit** | Edits that follow an instruction | 21 GB | 12 GB |

**Settings › Set up Roodini** calls some of these *parts* and names them by what they do: **Remove small things** is LaMa, **Remove people and large things** is RORem, **Select with a click or a word** is WeVisOne-VL, and **Change things, make new pictures** is DreamShaper 8.

Each model has its own license. MAT and everything that runs on FLUX.1 Fill are not for commercial use. [The full list with every license](https://github.com/Omegadarling/Roodini/blob/main/docs/models.md#models-and-their-licenses)

- **Fewer names in the lists.** Leave a model on **Global** to offer it wherever it works, or choose **Per mode** and tick the tools that should list it. **Per mode for all** does that for every installed model. Expand uses Edit’s list. **Automatic** uses only the models a tool lists.
- **Model files of your own.** Put them into the folders of ComfyUI’s `models`, for example `checkpoints`, and click **Refresh**. Those for SD 1.5 inpainting and SDXL then stand under **Installed**, with the name of the file. One for FLUX.1 Fill stands under **Available** until **Download** has got the files it needs.
- **To uninstall a model,** click the trash can beside it. Roodini asks first, and names the files that go and those that stay. Helper files such as `clip_l.safetensors` or `ae.safetensors` can stay: if they were there before Roodini 0.54.2, if Roodini in GIMP brought them, or if another model may need them. If nothing needs such files any more, you can delete them yourself. They lie in ComfyUI’s folder `models`: `clip_l` and `t5…` in `clip`, `qwen_2.5_vl…` in `text_encoders`, `ae` and `qwen_image_vae` in `vae`. **Settings › Computer › AI engine settings** shows where ComfyUI is; on Windows, `models` is often in the folder `ComfyUI` in there.
- **FLUX.1 Fill needs a Hugging Face login.** Without it, **Download** says so and loads nothing. Hugging Face is the website most models come from. Make a free account, accept the license of [FLUX.1-schnell](https://huggingface.co/black-forest-labs/FLUX.1-schnell) for the two smaller versions or of [FLUX.1-Fill-dev](https://huggingface.co/black-forest-labs/FLUX.1-Fill-dev) for the largest, and create a *read* token, a kind of password. Paste it into **Hugging Face key** under **Available**, click **Save**, then **Download**.
- **Newer and larger models**, such as FLUX 3, Qwen Image 2.1, FIBO 2.0, MiniMax H3 and Ideogram 4.6, run on [a ComfyUI of your own](#help-computers). Most of them want a graphics card with 24 GB of memory. Qwen Image 2.1 and FIBO 2.0 are not for commercial use, FLUX 3 and Ideogram only for smaller companies, and MiniMax H3 may not be used in the USA, the EU, the UK and South Korea. [Which files go where, and every license](https://github.com/Omegadarling/Roodini/blob/main/docs/photocraft-models.md)

<a id="help-computers"></a><a id="find-or-add-a-comfyui-server"></a><a id="use-a-different-engine-for-each-mode"></a><a id="edit-with-an-existing-comfyui"></a><a id="connect-to-comfyui-on-your-lan"></a>

## Computers

By default, *Roodini’s own engine* does the work on this computer. That is the ComfyUI Roodini downloaded, or the folder you picked with **I already have ComfyUI**. Roodini starts and stops it.

*A ComfyUI of your own* is one that you start yourself, on this computer or on another one with a stronger graphics card. It can also run [newer and larger models](https://github.com/Omegadarling/Roodini/blob/main/docs/photocraft-models.md), which Roodini’s own engine does not offer.

**On this computer:**

1. Open **Settings › Computer › AI engine settings**. Click **Stop the AI engine**, untick **Start the AI engine with PhotoCraft** and click **Save settings**. Otherwise both want the same port.
2. Start your ComfyUI.
3. In **Settings › Computer**, choose **Local ComfyUI** under **Computer for every tool**, and click **Check**.

**On another computer:**

1. Start ComfyUI there with `--listen` added to its start command, on a network you trust. Without it, ComfyUI answers only its own computer.
2. In Roodini, open **Settings › Computer** and click **Add a computer**.
3. Give it a name and its address, and click **Save computer**. The address is the computer’s name in your network and ComfyUI’s port, such as `studio:8188`.
4. Choose it under **Computer for every tool**, and click **Check**.

The same form lists the computers you added before, each with **Remove**.

By SSH you need no `--listen`. Enter `ssh://`, the alias and ComfyUI’s port, such as `ssh://studio:8188`. SSH must already connect without asking for a password. When the connection breaks, Roodini opens it again by itself.

**Choose a computer for each tool** lets Select, Remove, Edit and Generate work in different places. Roodini never starts or stops a ComfyUI of your own.

<a id="help-privacy"></a>

### Where your pictures go

Roodini sends the AI engine the part of the picture it works on, or all of it for a large area, the selection, your words and any references. Select sends the whole picture, made smaller. On Windows it does so as soon as the pointer rests on the picture while **Pick** is lit, so that things can light up.

- **On this computer** it deletes those copies when the job is done. Only the masks Select makes stay, with the words you typed for it, until ComfyUI starts again.
- **On another computer of yours** they stay in ComfyUI’s temporary folder until ComfyUI restarts there. The result files there also contain your words.
- **To a company** nothing goes unless you turn on [Cloud services](#help-cloud).

**Settings › Computer** shows what is still stored. **Delete them** removes what is left on this computer.

<a id="help-cloud"></a><a id="choose-a-cloud-model"></a>

## Cloud services

Paid services can do the AI work instead of a computer of yours. They are **off** until you turn them on, and you decide separately whether your pictures may be sent.

1. Choose a company from the [list below](#cloud-providers-and-models), make an account on its website and create an *API key* there, a kind of password.
2. Open **Settings › Cloud services**, paste the key into **Paste key** and click **Save**.
3. Tick the provider and **Use cloud services**.
4. Tick **Allow sending the image and mask** for Edit, Remove, Expand and reference pictures. Generate from words works without it.
5. Click **Save settings**. Closing the card without it loses the ticks. The key is saved already.
6. Pick a model marked **(cloud)** in a tool’s list. Is there none? Open **Settings › Manage models**, choose your **Provider**, open **Catalog** and click **Add**.

Before a paid run the card says who gets it and what is sent, in amber. A request can cost money even if you cancel it.

**What is sent.** Generate sends your words and any references. Edit, Remove and Expand can send the **whole picture**, also outside the selection.

**How sharp it is.** Most services work at about 1.5 megapixels for the whole picture. A small area of a large photo can come back soft.

**Where keys are kept.** In Windows’ protected storage, the macOS Keychain or the Linux Secret Service. **Forget** deletes a key.

**To be sure that nothing is sent** to one of these companies, click **Your computers only**, then **Save settings**. The daily question for a newer Roodini has its own switch, under [Settings › Updates](#help-updates).

<a id="cloud-providers-and-models"></a>

### Providers

*Both kinds of Edit* means in a selection and of the whole picture. *Empty edges* means canvas you added in PhotoCraft: select the empty strip and use **Edit**. *Text advice* only helps Automatic choose.

| Provider | Models in the lists | What Automatic can use |
| --- | --- | --- |
| Runware | FLUX 3.1 for Generate and both kinds of Edit, FLUX 3 Klein for Generate, FLUX.1 Fill Dev for Edit in a selection and Expand, FLUX Erase and Object Eraser for Remove, FLUX Outpainting for Expand. Seedream 5.5 is in the catalog. | Generate, both kinds of Edit, Remove, empty edges |
| fal.ai | FLUX 3.1 for Generate, FLUX 3 Klein for Generate and the whole picture, Nano Banana 3 for both kinds of Edit, FLUX Erase for Remove, FLUX 2 Pro Outpaint for Expand | Generate, both kinds of Edit, Remove, empty edges |
| OpenAI | GPT Image 2.6 Flare or Sunburst, after you click **Add** | GPT Image 2.5 for Generate, both kinds of Edit, Remove, empty edges |
| Magnific | Magnific One for Generate, Ideogram Edit for a selection or Remove, Nano Banana 2.1 for the whole picture, FLUX Pro Expand | Generate, empty edges |
| Banana API | Nano Banana 3 for Generate, from words only | Generate |
| OpenRouter | Nano Banana 3 and FLUX 3 Klein for Generate and the whole picture. **Refresh** loads its newest list. | Text advice, Generate |
| Anthropic | None. It can only advise Automatic. | Text advice |

FLUX 2 Pro Outpaint and FLUX Outpainting do not read the description you type in Expand. **Not checked live yet** marks a feature that nobody has tried with a real request.

<a id="optional-cloud-services-for-automatic"></a>

### Let Automatic use paid services

Tick **Let Automatic use paid services** and click **Save settings**. Automatic may then make **one paid picture request** per run, and one request for text advice if OpenRouter or Anthropic is on. The adviser sees your words and never a picture.

It works only where a tool’s list has **Automatic**. With the models Roodini downloads that is Remove alone, and there you need RORem. On your own ComfyUI, Edit needs two of Qwen, FIBO and MiniMax H3, and Generate needs Ideogram 4.6 and one other model. Otherwise pick a **(cloud)** model yourself.

- **Generate, edits in a selection and removals** can still run on your own computers. They always do when **Results** is more than 1, when you set a seed in **Advanced settings**, and for removals under about 12% of the picture. If the paid request fails, they go on there.
- **An edit of the whole picture** needs OpenAI, fal.ai or Runware, and **Results** on 1. If the request fails, Automatic stops.
- **References** are never sent by Automatic.
- **Expand** uses a paid service only if you pick its model yourself.

### If a cloud model is missing or a run stops

| What you see | What to do |
| --- | --- |
| Only local models, or **Cloud model unavailable** | Check **Use cloud services**, the provider’s tick and its key, and click **Save settings**. Then look under **Added** in **Settings › Manage models**. |
| Generate has the model, Edit has not | Tick **Allow sending the image and mask**. Some models only generate. |
| **Automatic has no paid service that changes the whole picture** | Turn on OpenAI, fal.ai or Runware, with all three ticks at the top of the card. Remove references and reset **Advanced settings**. Or make a selection and use your own computer. |
| **Reset Advanced settings** | Click the sliders button on the card, then **Reset** and **Done**. |
| **Cloud jobs support up to 20 MP and 8192 pixels per side.** | The whole picture counts, not the selection. Use a smaller copy, or your own computer. |
| **No other model was run.** | The service failed. The sentence before it says why, such as *Your OpenAI account needs credit.* |
| **could not choose a service for this edit, so no picture was sent** | The text adviser failed. Check its key, or untick it. Roodini’s built-in rules need no adviser. |

---

# Help

<a id="help-trouble"></a>

## If something goes wrong

| What you see | What to do |
| --- | --- |
| No toolbar over PhotoCraft | PhotoCraft was opened from its own icon, or by double-clicking a photo. Save, close it and open **PhotoCraft with Roodini**. On Linux, open PhotoCraft from the app menu instead. On a Mac you may have quit Roodini, for example with **Cmd+Q** after a click on its toolbar: then leave PhotoCraft open, and open **PhotoCraft with Roodini** again. |
| Only the small kangaroo | The toolbar is hidden, or the window is very small. Click Joey, press **Ctrl+Alt+O** or enlarge the window. |
| **A selection has no dotted line** | It is switched off. Click **Show it** in Roodini’s message about it, or tick **View › Show › Selection Edges** in PhotoCraft’s menu. Roodini hides the line while results wait; if PhotoCraft was closed meanwhile, Roodini shows it again the next time you open a picture. |
| The installation stops | Do what the window says, or look under [If something is in the way](https://github.com/Omegadarling/Roodini/blob/main/docs/install.md#if-something-is-in-the-way). On Linux, see [step 1 there](https://github.com/Omegadarling/Roodini/blob/main/docs/install.md#linux); on a Mac, [step 2 there](https://github.com/Omegadarling/Roodini/blob/main/docs/install.md#photocraft-on-macos). |
| Roodini opens as a page in your browser | The Python it uses has no Tk, which draws the toolbar. The Python of the portable ComfyUI is one of those. On Windows, open the [download](#help-install) again: it brings the right one. On Linux, install [Tk](https://github.com/Omegadarling/Roodini/blob/main/docs/install.md#linux). |
| The green button is grey | Rest the pointer on it. Often nothing is selected: **Make a selection** opens Select. Or results are waiting for **Keep** or **Discard**. Or PhotoCraft’s Quick Mask is on: press **Q** in PhotoCraft, or click **Leave Quick Mask**. |
| A click selects nothing in Roodini’s Select | **Pick** must be lit: press it, then click. It goes out when you press **Esc** or choose one of PhotoCraft’s tools. After one of its menus or panels it can pause: click the picture once or twice, and it goes on. On macOS and Linux, press the arrow on the Select card first. See [Select](#help-select). |
| PhotoCraft’s own tool does nothing on the picture | **Pick** is lit in Roodini’s Select. Press **Esc**, or choose any tool in PhotoCraft. |
| *Nothing found there* or *No object found* | Drag a box around the object, or describe it and press **Enter**. |
| PhotoCraft’s Object Selection finds nothing, or marks half the photo | The chosen layer is one of Roodini’s results, for example because you just opened the file. Click your photo’s layer, or tick **Sample All Layers** in PhotoCraft’s options bar. |
| New text is cut off, or a repaired place does not change with a Curves layer | The new layer lies under a kept result. Drag it to the top of the Layers panel. |
| The shadow stayed | Draw around it too and run Remove again. See [Shadows](#help-remove-shadows). |
| A removed place looks smeared | You may have only LaMa, the part for small things. Get **Remove people and large things** in **Settings › Set up Roodini**. |
| An edit ignores your words | Small models do that on flat areas. Describe what should *be there*, or use RealVisXL 5. |
| *No shadow was looked for: this computer cannot run Select.* | Get WeVisOne-VL in **Settings › Manage models**. |
| This computer **needs you** | Click the words. A card says what is in the way, such as a graphics driver that is too old, and has a button for it. |
| A tool worked before and does not any more | **Settings › Set up Roodini › Check everything** reads every file and tries each tool. If that does not help, **Repair or remove** there gets the AI engine once more; your models stay. |
| This computer is **not running** | Open **Settings › Computer › AI engine settings**, tick **Start the AI engine with PhotoCraft** and click **Save settings**. |
| *The AI engine did not start, so your picture was not changed.* | The **Set up Roodini** card opens, says what is in the way and has a button that helps. |
| This computer is **not answering** | Its AI engine did not start. Click **Check** in **Settings › Computer**. When the engine starts, the light turns green again; otherwise the card shows the reason. |
| Another computer is **not answering** | Is it on, with ComfyUI running? Was ComfyUI [started with `--listen`](#help-computers)? A VPN can block the way. Then click **Check** in **Settings › Computer**. |
| *The graphics card … ran out of memory* | Select a smaller area, or ask for fewer results. Close other programs that use the card. |
| *Your result is ready. Close the dialog to add it.* | A PhotoCraft dialog is open. Close it. |
| *PhotoCraft is open, but it does not answer Roodini.* | PhotoCraft is busy, or a question of its own waits for you. Answer that, then click **OK**. If PhotoCraft does not react to a click either, give it a few more minutes: the computer may be very busy. If it still does nothing, end it, then open Roodini again. What you have not saved is lost then. |
| *The update to … did not work* | You still have the version you had, and it works as before. The card says why. Try again later, or [install the new version by hand](#help-install). |
| *The new version of Roodini does not start on this computer…* | Open Roodini once more: it tries again to bring back the version you had. If that does not help, [install Roodini again](#help-install). Your settings, computers and models stay. |
| Roodini refuses an Indexed, Bitmap or Multichannel picture | Change the mode under **Image › Mode**, as the message says. |

**The log.** **Settings › Computer › View logs** opens the folder. What an update did is in `update.log`, one folder further up. Before you send a log to anyone, check it for file names and your own words. Never send `config.json` or `keys.json`.

Still stuck? [Open an issue](https://github.com/Omegadarling/Roodini/issues).

<a id="help-shortcuts"></a><a id="help-shortcuts-and-versions"></a>

## Shortcuts

| Keys | What they do |
| --- | --- |
| **Ctrl+Alt+O** (**Control+Option+O** on a Mac) | Hide Roodini or show it again. Use the left Alt key. On Linux, click Roodini first. |
| **Enter** / **Shift+Enter** | Run / start a new line |
| **Up**, **Down** in a prompt | Bring back earlier prompts |
| **Esc** | Stop the job you have just started, close a card, or switch **Pick** off. Later a job stops with **Cancel** on its card. |
| **F1** | Open this guide at the right place, while a hint shows. On macOS and Linux, click Roodini first. |
| **Shift** or **Alt** with a click in Select | On Windows: add it, or take it away. Both together keep the overlap. |
| **Ctrl+Z** in PhotoCraft (**Cmd+Z** on a Mac) | Take back the last step, also one of Roodini’s |
| **Cmd+Q** on a Mac, after a click on Roodini | Close Roodini, and stop a job that runs. PhotoCraft stays open, and results you have not kept stay in the picture as layers. |

In PhotoCraft 0.24, **Filter › Plug-ins › Roodini** also brings the toolbar back. PhotoCraft 0.25 lets no add-on put an entry there.

<a id="help-words"></a>

## Words used here

| Word | Meaning |
| --- | --- |
| **Selection** | The area inside PhotoCraft’s moving dotted line |
| **Mask** | The same area, kept as a black and white picture |
| **AI engine** | ComfyUI, the program that runs the models |
| **Model** | A file that has learned one kind of work. Small ones are fast, large ones more exact. |
| **Part** | What **Set up Roodini** calls the AI engine and each model it gets |
| **Automatic** | Roodini picks the models that did best in tests and lets you compare |
| **Prompt** | The words you give a tool |
| **Reference** | A picture the model should follow |
| **MP** | Megapixels: 2000 × 2000 pixels are 4 MP |
| **Seed** | The number a model starts from. The same seed with the same words and settings gives the same picture again. |
| **INT8, BF16** | Two sizes of the same model. INT8 is the smaller one, for cards with less memory. |

<a id="help-limits"></a><a id="known-limits"></a><a id="good-to-know"></a>

## What Roodini cannot do

- **Know what was hidden.** It invents a background that fits. Hidden lettering, faces and exact shapes need a reference or your own hand.
- **Paint large areas at full sharpness.** See [Why a result looks soft](#help-soft).
- **Keep 16 bits in a result.** Result layers are 8-bit. Your own layers stay as they are.
- **Always find a shadow.** It can also take something else for one, such as a metal rail under a glass table.
- **Work with PhotoCraft hidden on Linux with Wayland.** Bring the window back to the front to receive a result.

<a id="help-updates"></a><a id="after-updating-photocraft"></a>

## Update, go back, uninstall

- **Update:** once a day Roodini asks GitHub which version is the newest, and sends nothing else. When there is a newer one, a card opens once and says what is new in it. After that you find it in **Settings › Updates**, where **Look for a new version** asks right away. **Update now** installs it, but not while a job runs or results wait for you, or while the ComfyUI that Roodini has started works on something else. Roodini closes for a few seconds and comes back in the same PhotoCraft, where your pictures have stayed open. Your settings, keys, computers and models stay, and so do the words in the prompt boxes. **Bring back**, **Recent** and your reference pictures start empty. If the new version does not work on your computer, you keep the one you have, and Roodini says why.
- **Without being asked:** tick **Install them when I close PhotoCraft, without asking**. Roodini then downloads a new version while you work and installs it after you have closed PhotoCraft. If a model is still downloading at that moment, the update waits until you close PhotoCraft the next time. If a new version has not come in that way for a week, the card opens once after all. To hear nothing of new versions, untick **Look for new versions once a day**.
- **Update** from 0.54 or older: these cannot update themselves yet. Close PhotoCraft, then download and open the new version, as under [Set it up](#help-install). It asks once. On Linux and macOS, unzip the new download and run `sh install.sh` in it again.
- **Go back:** **Settings › Help and shortcuts › Go back to the previous version** brings back the one you had before the last update. The newer one is then no longer offered or installed by itself, but **Update now** still gets it. After you installed a version by hand there is none to go back to. Then install the earlier [release](https://github.com/Omegadarling/Roodini/releases) again. Those before 0.54.0 need a Python 3.10 or newer with Pillow on your computer.
- **Uninstall:** open **Uninstall Roodini for PhotoCraft** from the Start menu or your applications. PhotoCraft, your settings and your keys stay. On Windows it asks whether to delete the AI engine and its parts too, and says how much room that makes. Say no if you also use Roodini in GIMP.
- **Only the AI:** **Settings › Set up Roodini › Repair or remove › Take the AI off** makes the same room and keeps Roodini. You can set it up again at any time.

After an update of PhotoCraft there is nothing to do. This guide was checked with PhotoCraft 0.24.6 and 0.25.0.

<a id="how-it-works"></a><a id="existing-server-models"></a><a id="flux-3-image-klein"></a><a id="qwen-image-21"></a><a id="fibo-20"></a><a id="minimax-h3-image"></a><a id="ideogram-46-dev"></a><a id="moss-anypaint"></a><a id="moss-image"></a><a id="sdxl"></a>

## Read more

- [Installing: Linux, macOS, AMD cards, ComfyUI’s Python](https://github.com/Omegadarling/Roodini/blob/main/docs/install.md)
- [Model files for your own ComfyUI](https://github.com/Omegadarling/Roodini/blob/main/docs/photocraft-models.md)
- [How Roodini talks to PhotoCraft, and what it stores where](https://github.com/Omegadarling/Roodini/blob/main/docs/photocraft-design.md)
- [What changed in each version](CHANGELOG.md)

<a id="credits-and-license"></a>

## Credits and license

Roodini, formerly OpenFill’s Baby, builds on [Beckett Harriman’s OpenFill](https://github.com/beckettharriman/openfill) and is licensed under Apache 2.0 (see `LICENSE`). It runs on [ComfyUI](https://github.com/comfyanonymous/ComfyUI), with [comfyui-inpaint-nodes](https://github.com/Acly/comfyui-inpaint-nodes) by Acly and [ComfyUI-GGUF](https://github.com/city96/ComfyUI-GGUF) by city96. The models belong to their authors, under their own licenses. PhotoCraft is by its own authors, and Roodini is not affiliated with it. The photos in this guide were made and edited with AI models.
