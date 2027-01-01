<a id="help-top"></a>

# Roodini for PhotoCraft

Roodini adds five AI tools to the [PhotoCraft](https://github.com/storytold/photocraft) image editor: **Select**, **Remove**, **Edit**, **Expand** and **Generate**. The AI runs on your own computer, or on another one of yours. Your pictures go to a company only if you turn on [Cloud services](#help-cloud).

[How it works](#help-how) · [Set it up](#help-install) · [First removal](#help-first-removal) · [First edit](#help-first-edit) · [First picture](#help-first-picture) · [Every tool](#help-toolbar) · [Old photos](#help-old-photos) · [Privacy](#help-privacy) · [Something went wrong](#help-trouble) · [Shortcuts](#help-shortcuts)

<a id="help-how"></a>

## How Roodini works

![Four steps. 1, you show where, with a selection. 2, you pick a tool. 3, an AI model paints. 4, you get new layers and your photo stays as it was.](roodini_photocraft/help/how-it-works.jpg)

PhotoCraft stays your editor. Roodini runs beside it and puts a small toolbar beside or over your picture.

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

<!-- find: download, install, installer, set up, get, requirements, graphics card, GPU, how large, gigabytes -->

## Set it up

These steps are for 64-bit Windows 10 and 11. On [Linux](https://github.com/Omegadarling/Roodini/blob/main/docs/install.md#linux) or a [Mac with Apple silicon](https://github.com/Omegadarling/Roodini/blob/main/docs/install.md#photocraft-on-macos), follow that page instead.

1. [Download Roodini for Windows](https://github.com/Omegadarling/Roodini/releases/latest/download/Roodini-for-PhotoCraft-Windows.zip), 40 MB.
2. Open the downloaded file, then the folder in it, and double-click **Install Roodini for PhotoCraft**. If Windows asks whether to run it, click **Run**. If it blocks the file instead, [do this](https://github.com/Omegadarling/Roodini/blob/main/docs/install.md#windows).

![Left, the window Set up Roodini with one question and the green button Set it up. Right, a card in PhotoCraft that says: paint over the balloon.](roodini_photocraft/help/set-up.jpg)

That is all. A window says what your computer can do and how much there is to download, and asks one question. After **Set it up**, Roodini gets everything else: PhotoCraft, the AI engine and its models. PhotoCraft opens by itself after a few minutes, with a sample picture for your first removal, while the rest is still loading. If you [have ComfyUI already](https://github.com/Omegadarling/Roodini/blob/main/docs/install.md#use-a-comfyui-you-already-have), or want the AI to run on another computer, choose **Other ways** in that window.

From then on, open **PhotoCraft with Roodini** from the Start menu or the desktop. PhotoCraft’s own icon opens it *without* Roodini, and so does double-clicking a photo.

Roodini starts and stops the AI engine for you; this guide calls it *Roodini’s own engine*. More models are in **Settings › Manage models › Available**. Settings is the sliders button beside Roodini’s **×**.

A graphics card with 8 GB of memory is a good start; **Task Manager › Performance › GPU** shows yours. 4 GB is enough for edits and for removing small things; people come out less clean.

You need not wait. Small things in plain places, such as a sky, can be removed without the AI. The line below **This computer** says how far it is: click it for more. When it says **ready**, everything works.

<a id="help-first-removal"></a>

<!-- find: lesson, tutorial, start, begin, beginner, how to, erase, delete, take out, get rid of -->

## Your first removal

![1, a person and their shadow, painted over in pink. 2, the green button Remove it. 3, the beach without the person.](roodini_photocraft/help/first-removal.jpg)

Roodini shows you this once on a picture of its own: a card says each step, a ring marks the button, and **Show me** does it for you. **Skip** ends it. To see it again, open **Settings › Set up Roodini** and click **Show me a removal**.

1. Click **Remove** in Roodini’s toolbar: you have the brush. Paint over the whole thing: hair, feet, bag **and shadow**. Go a little over the edge, but **keep off what should stay**. PhotoCraft’s Lasso works too.
2. Click the green **Remove it** on the bar below.
3. The result appears in your photo. Click the small pictures to compare, and hold **Hold for original** to see the photo as it was.
4. The green button, **Keep only 1** or **Keep result**, keeps the one you see. **Discard** takes them all out.
5. To save or send it, click [**Save a picture…**](#help-save) beside the bar.

Is something left over? Discard, paint over it with the brush on the Remove bar and run again; your selection is still there. If the place looks smeared, get **Remove people and large things** in **Settings › Set up Roodini**.

<a id="help-first-edit"></a>

## Your first edit

1. Select what should change, and nothing else. For a coat, click **Select**, type *the coat* and press **Enter**.
2. Click **Edit**, describe what should be there, such as *a blue wool coat*, and press **Enter**.
3. Keep the result you like, and [save it](#help-save).

That is the form for DreamShaper, the small starter model, and for RealVisXL. Qwen and most larger models take an instruction: *make the coat blue*. [More about words](#help-edit-words)

<a id="help-first-picture"></a>

## Your first picture

1. Click **Generate** and describe the picture: *a lighthouse at dusk*. No photo needs to be open.
2. With a photo open, **New image** makes a picture of its own, and **New layer** lays it over your photo. To add something *to* the photo, use Edit instead.
3. Click **Generate**.

---

<a id="help-toolbar"></a><a id="technical-details"></a><a id="using-it"></a>

# Every tool

## The toolbar

![The toolbar with numbers: 1 the Roodini name, 2 the five tools, 3 the computer, 4 Save a picture, 5 Settings, 6 the cross, 7 the bar of the tool you picked.](roodini_photocraft/help/toolbar.jpg)

1. **Roodini**: click the name to hide everything, pull it to move the toolbar. When it is hidden a small kangaroo, Joey, stays; click it to bring the toolbar back. **Ctrl+Alt+O** does both. Hide the toolbar whenever you want to judge a result. The cards of a running job and of its results have Joey too, for the same.
2. **The five tools.** Picking one opens its bar or card. **Remove** also gives you the brush, and **Select** switches **Pick** on. Your photo does not change.
3. **The computer** that does the AI work, with a light and a word. Click it to choose another.
4. **[Save a picture…](#help-save)**, at any time. It makes a new file; your photo’s own file stays as it is.
5. **Settings.** Help and shortcuts are in there too, and a **?** that opens this guide.
6. **×** hides the toolbar like number 1. Running jobs go on. A photo that had made room for the toolbar gets its size back, after a running job as soon as that is done.
7. **The bar or card** of the tool you picked. The green button starts the work.

| The word beside the light | What it means |
| --- | --- |
| **ready** | You can start. |
| **connecting…**, **AI is starting** | Wait a moment. The first start takes about a minute. |
| **getting ready…** | Select loads its AI. The first time takes one to two minutes, after that it takes seconds. After another job it may have to be loaded again. |
| **slow now…** | What Select looks for takes much longer than the last time. After a minute or more Roodini asks once more by itself, if that computer has nothing else to do. |
| **busy…** | Select waits, because other work on that computer comes first. Yours begins by itself. It can also say how much there is, such as *2 jobs ahead*. |
| **AI is resting** | The AI engine stopped because nothing was to do. It starts by itself when you use a tool, which takes about half a minute. |
| **not installed**, **no model yet** | Click it to get what is missing. Select has [its own model](#help-select), so it can say this while the other tools are ready. |
| **setting up**, **testing**, **waiting**, **paused** | Roodini is getting its AI. Click the words to see how far it is. You can work meanwhile. |
| **needs you** | Something is in the way that only you can end. Click it: a card says what, and has a button for it. |
| **AI is off** | Click it and choose **Start the AI engine**. It then runs for now. To have it start by itself every time, tick **Start the AI engine with PhotoCraft** in **Settings › Computer › AI engine settings**. |
| **not running** | Your own ComfyUI on this computer is not running. Start it, or tick **Start the AI engine with PhotoCraft** in the same place. |
| **not answering** | See [If something goes wrong](#help-trouble). |

- **Move it:** drag the toolbar by its name, by the dots at a left end or by any empty spot. All of it comes along and stays where you put it, for every tool. While a job runs and while its results wait, their card stands alone in that place. Right-click for **Reset position**, or use **Settings › Toolbar placement**.
- **Your photo makes room:** on Windows, when you open a photo or choose **View › Fit on Screen**, Roodini shows it smaller and higher up, so that the toolbar lies beside it. A view you choose yourself stays as it is. When you zoom in with the keys or the **View** menu, what you have selected comes to the middle, else the middle of the photo. It also moves when **Select** asks about a place that you cannot see, because it lies under the toolbar or outside the window. If you have zoomed in, the photo keeps its size, and once you have answered you are back where you were. In **Settings › Toolbar placement** you can switch this off.
- **Hints:** rest the pointer on a control, and a small card says what it does, often with a picture. **F1** then opens this guide at the right place. A hint gives way as soon as something new shows in your photo. In **Settings › Hints** you can have words only, or none.
- **Letters too small?** In **Settings › Interface size** you make all of Roodini larger, at once. Where the names of the tools have no room beside their icons then, they stand under them. PhotoCraft’s own letters are made larger in PhotoCraft: **Edit › Preferences**, the page **Interface**, and there further down **UI Font Size**. Then press **OK**.
- **Icons without words:** PhotoCraft’s window is very small, or **Compact toolbar** is on. Then only the tool in use has its name. Rest the pointer on an icon to read the others.
- **The gray strip on your photo is PhotoCraft’s**, with **Remove background** or **Deselect** on it. When it lies on what you want to see, pull it away by the dots at its left end, or click **•••** on it and then **Hide bar**. **Window › Contextual Task Bar** brings it back.
- **It disappears for a moment:** a PhotoCraft dialog is open, or on Windows one of its menus. Close it and the toolbar returns. It also goes and comes with PhotoCraft’s panels when you press **Tab**.
- **PhotoCraft’s shortcuts** go on working after a click on Roodini, also while one of its cards is open. Only a text box keeps the keys for itself while the cursor is in it, and even then **Ctrl+S** saves your picture. **Esc** takes the cursor out. On macOS and Linux the keyboard stays with Roodini after every click on it: click the picture’s tab in PhotoCraft.

<a id="help-keyboard"></a>

### Without a mouse

Press **Ctrl+Alt+K** (the left Alt key). A white frame now shows which button has the keyboard, and a hint says what that button is for. **F1** opens this guide at the right place for it. On Linux, click Roodini first. A Mac does not have this yet.

| Keys | What they do |
| --- | --- |
| **Left**, **Right** or **Tab** | The next button. After the last one comes the card of the tool. In a card the arrow keys go where they point. In a text box **Left** and **Right** move the cursor: there press **Tab**. In **Select** the first **Tab** after your words leads to what was just offered, such as **Add it**, or to **What now?**. |
| **Home** / **End** | The first / the last button of the row or the card |
| **Down** / **Up** | From the tools to the bar or card below them / from its top row back up |
| **Enter** or the space bar | Press the button. After **Select** or **Edit** the cursor is in the text box at once. On **Hold for original** hold the key down. |
| **Esc** | Give the keyboard back to PhotoCraft |

So a calendar goes from the wall without a mouse: **Ctrl+Alt+K**, **Left** until the frame is on **Select**, **Enter**, type *the calendar on the wall*, **Enter**. Then **Ctrl+Alt+K** again, **Right** until it is on **Remove**, **Enter**, and **Enter** again on **Remove it**. When the results are there, **Enter** keeps the one you see. Then the frame is on **Save a picture…**: **Enter** opens the card, with the cursor in the name, and **Enter** saves.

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
| Everything but one thing | Roodini’s **[Select](#help-select)**: type *the background*, or pick the thing and choose **What now? › Select everything else instead** |
| An exact edge, from a rough outline | Lasso it, then click **[Make exact](#help-select-exact)** in Roodini’s Select |
| A little more or less | The brush and the eraser on the [Remove bar](#help-remove), or **Grow** |
| Hair, fur and other soft edges | Select it first, then click **[Edges…](#help-select-edges)** in Roodini’s Select, or choose **Select › Select and Mask** in PhotoCraft’s menu. It is the same. |
| The whole picture | **The whole photo** in [Edit](#help-edit), or **Select › All** in PhotoCraft’s menu |

**Grow** is a button on the Remove bar. Each click makes the selection larger all round, by the pixels shown beside it. Click the number to change it, up to 500. It needs no AI.

**After you keep a result,** the layer you worked on is chosen again, so PhotoCraft’s Object Selection, Quick Selection and Magic Wand work on your photo. They see it as it was before the change. To select on what you see now, tick **Sample All Layers** in the options bar; each tool has its own tick. **Select › Subject** has none, so use Object Selection instead. Roodini’s Select always sees everything.

<a id="help-select"></a><a id="select-an-object"></a>

<!-- find: cut out, cutout, outline, mask, object, person, background, wand, lasso -->

## Select

![A toaster lights up under the pointer. One click selects it.](roodini_photocraft/howto/select.jpg)

Click **Select** in Roodini’s toolbar. **Pick** is lit now, and your picture answers:

- **Click it.** What the pointer rests on lights up. If nothing lights up, click all the same: Roodini then looks more closely at that place, and what it finds lights up from then on.
- **Drag a box** or draw a loop around something small, a part of something, or something that stands close to others. Of a hose or a sleeve that runs through the box you get the piece in it.
- **Type it** and press **Enter**. [What you can type](#help-select-words)

![A box dragged around a bowl of lemons, close to its edges.](roodini_photocraft/howto/select-box.jpg)

A click takes the whole thing. For an arm, a wheel or an eye, [move the slider](#help-select-part).

What you have picked is tinted pink, like the paint in Remove; what a click would take has a green edge. The line below says how much is selected. If a pick went wrong, **Undo** takes it back. You can go on clicking while Roodini works: up to three picks wait their turn. After a start the first pick can take a minute or two, because the model has to be loaded. Your click is kept, and the line counts the time. **Cancel** beside it stops it. If the line says that it takes longer than usual, press **Paint** and paint over the thing yourself. After an edit or a removal the model may have to be loaded again; that is quicker.

Then press **What now?**: [remove it, change it or cut it out](#help-select-next).

While **Pick** is lit, PhotoCraft’s own tool rests: its options bar says that the tool has no options, and the button with the three dots is lit. Shortcuts, menus, the wheel and the Space bar work as always, and the right button opens the menu of your own tool. A tablet pen should pick too, with its side button as the right button; that was not tried with a real pen yet. Press **Esc** or **Pick** and your tool is back. Or choose any tool in PhotoCraft: it works at once, and Pick goes off. After you open PhotoCraft, Pick is off until you press it.

Sometimes the line says that the object has more attached to it, such as a leash, a kite’s string or a bin’s wheels. Mostly the line names it, and it is lit in green in the picture: look before you press **Add it**, for it can be the shoe of somebody who stands on the garden hose.

To light things up, Roodini reads the picture as soon as the pointer rests on it. If the picture has several layers, PhotoCraft shows a copy of it in front for a moment.

Select needs its own model, WeVisOne-VL. The setup gets it with the others; until then the card says when it is there, and **Get it first** has it downloaded next. What you asked for meanwhile, such as words to find, **Point at it** or **Put it on white** in Edit, waits for it and then goes on by itself. If you have never used the setup, Select offers the model with its size. **Settings › Manage models** has it too.

<a id="help-select-next"></a>

### What now? Remove it, change it, cut it out

As soon as something is selected, **What now?** lists what you can do with it:

| Choose | What happens |
| --- | --- |
| **Remove it** | Remove opens and starts. With a paid method it only opens, so that you see first who is paid. |
| **Change it…** | [Edit](#help-edit) opens. Write what should be there. |
| **Cut it out, with no background** | The thing alone is on a new layer, just as you saw it, with exactly the edge of the selection. The small gray squares are see-through. To keep them so, save a PNG: a JPG makes them white. |
| **Cut it out, on a white background** | The same, with a white layer under it: a picture for a shop. |
| **Select everything else instead** | Now the picture around it is selected, for a new background with Edit. |

While the background is selected, because you typed *the background* or turned the selection around, the menu offers **Change the background…**, **Take the background away** and **Make the background white** instead. After a selection made with PhotoCraft’s own tools Roodini cannot always tell which of the two it is. The menu then says **Keep only what is selected** and **Take what is selected away**: look at the dashed line. With the whole photo selected there is only **Change the whole photo…**.

In a very large picture a cut-out takes a few seconds. **Cancel** or **Esc** stops it, and the picture is as it was.

You can also write it: *plain white background*, *put the mug on black*, *no background* or *cut out the dog* in [Edit](#help-edit-plain) does the same, also with nothing selected.

A cut-out loses nothing. Your other layers are only switched off: click the empty square beside one of them in the Layers panel and it shows again. One **Undo** takes all of it back, with the selection.

<a id="help-select-part"></a>

### Take a part, not the whole thing

![One place on a toy robot, with the slider at three places. First the whole robot lights up, then its face, then one eye.](roodini_photocraft/howto/select-part.jpg)

**A click takes** is a slider. At the left, a click takes the whole thing, such as a person or a robot. Each step to the right takes a smaller part: the head, then the face, then an eye. The smallest part is always one piece. Where Roodini cannot tell its edge, it looks closer at that place for a few seconds. What lights up under the pointer is what the click will select.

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

Clicked one thing after the other, and now only the last one is selected? Press **Both** beside the line: the one before comes back with it.

For something new, such as a dragon in an empty sky, drag a box there. While Roodini still looks for a thing in it, and when it has found none, there is the button **Take the whole box**: it selects the box as you drew it, without the AI. Then describe the new thing in Edit, or press Remove. If you come from Edit with **Point at it** and have written something like *Add a plant*, the box is taken as you drew it at once. Or press **Paint** and paint the place. Leave room for the shadow: what reaches past the edge of the box is cut off there.

<a id="help-select-words"></a>

### Say what to select

![Someone typed the lemons, and the lemons in the bowl are selected.](roodini_photocraft/howto/select-words.jpg)

Type it and press **Enter** or **Find**: *the red cup*, *all chairs*, *the second window from the left*, *the person on the right with the backpack*. Roodini looks for it in the whole picture.

For everything around something, type *everything except the dog*, or only *the background*: Roodini then looks what stands in front, and says what it took. What carries it stays as well, such as the skateboard under a cat or the plate under the food. If more should stay, hold **Alt** and click it, while **Pick** is lit.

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
- For something new in an empty place, mark it with PhotoCraft’s own marquee or with **Brush on the picture**. **Take the whole box** is there on Windows only.
- After *the background*, look at the dashed line to see what was left out. For more, choose **Subtract** and pick it.
- **Overlay** shows the selection in color, in the small preview. **Refine mask** lets you paint there; click **Apply mask** when you are done.

**The words in the text box are for Enter and the green Select only.** A click, a box and **Select what is inside my selection** do not use them.

<a id="help-remove"></a><a id="remove-an-object"></a>

<!-- find: erase, eraser, delete, take out, get rid of, clean up, unwanted, object, thing, person, people, wires, power lines, date, text, watermark, sticker, leash -->

## Remove

![The Remove bar, numbered: 1 the method, 2 the brush, 3 the eraser, 4 the wand, 5 Grow, 6 Remove it.](roodini_photocraft/help/remove-bar.jpg)

Remove also repaints a narrow border around what you marked, so that no outline stays. In a photo 1500 pixels wide that is about 5 pixels around a thin line and around an exact outline, and up to 25 around something large that you painted over. In a larger photo it is more. 

If your paint missed some of the thing itself, such as a hand or a corner, Roodini takes that along, and what a painted person holds too. It needs Select’s model for that, so while Roodini is still being set up, paint over all of it yourself. With **Include shadows and reflections** ticked, the soft shade it stands on goes as well. If a small bit stays in the air, paint over it and run again.

**A cable on a wall, a wire before the sky, a scratch:** paint along it, and the brush may be much wider than the line. Roodini takes out only the line, and what lies beside it stays. [More about this](#help-old-photos)

Is there something beside it that should stay, such as a face, a car or a table leg? Paint only up to it, or press the wand (4), which turns the paint into the exact outline.

1. **The method.** Leave it on **Automatic**.
2. **The brush** adds to the selection. It is PhotoCraft’s own Selection Brush, and it works with nothing selected yet: paint over the thing you want gone. It is in your hand as soon as you click **Remove** in the toolbar, unless you hold one of PhotoCraft’s own selection tools. (On macOS and Linux take it with this button if you used Roodini before 0.57.) Its size suits the photo in front, until you choose a size of your own. The button is lit meanwhile. Click it again to put the brush down; then it stays down until you take it yourself.
3. **The eraser** takes away from the *selection*. It does not erase the picture. What you take out with it, or with the minus in Select, stays in your photo exactly as it is (after the brush on Windows only, after a click everywhere).
4. **The wand** [makes a rough selection exact](#help-select-exact).
5. **Grow** makes the selection larger. The number beside it only sets by how much.
6. **Remove it** starts.

With nothing marked yet, the line below says what to do: *Paint over what should go*, and beside it the button **or click on it**. Press that and click the thing, drag a box around it or type what it is. Then it is marked, and **Click one more** marks the next thing in the same way. While Roodini is still being set up, **or click on it** comes as soon as Select works. With **Shift** held you can click several, one after the other. **Paint instead** gives you the brush again. If you have clicked what went last, you can click at once in the next photo too (Windows).

- Only a dot is marked, because you clicked with the brush? **Take the whole thing** finds what is under the dot and marks all of it.
- You painted a ring, and its inside is marked too? PhotoCraft’s brush fills every ring. **Only the ring** takes the inside out again. (Windows)
- PhotoCraft’s own gray strip, with *Deselect* on it, lies on your photo? Roodini offers once to hide it, after a stroke or beside the results (Windows). To bring it back, open PhotoCraft’s **Window** menu and choose **Contextual Task Bar**.

After that the line says *Selected*, a moment later also how much of the picture that is, and how many results to expect. Click *Selected* to correct the edge in a small preview. After the Magic Wand or **Color Range**, and while PhotoCraft records an Action, it says *Selected* alone. The small **×** after it takes the selection away. The Edit card has both as well.

**Automatic** tries the methods that did best for a selection of that size, and you keep the best result. How many you get depends on the models you have:

| You have | You get |
| --- | --- |
| LaMa only | One result. It is good for things up to about 1% of the picture, a tenth of its width and height. Larger places can look smeared. |
| RORem as well | Two results. With DreamShaper there too, the second is made in another way, or by LaMa for a thin line |
| FLUX 3 or Ideogram on [your own ComfyUI](#help-computers) | For larger things, FLUX 3 makes one of the two and Ideogram adds a third |

While the part for people and large things is still on its way, the line under **Remove it** says *Comes out better in* and when. Where edges and different colors meet what you marked, such as a cable in front of a table and a wall, it says *Rough now, good in* and when. With **Automatic**, **Remove it** then asks. With **Wait, then remove it** it goes on by itself as soon as the part has come, also when you do something else in the photo meanwhile. **Do it now, roughly** does not wait. Small things, and a plain sky or wall, are done at once: they come out well without it.

**Something new stands there.** DreamShaper likes to put something back: another cup in a row of cups, a car where a container stood. Roodini looks for that with Select’s model and does not show such a result. If more cars stand behind the container, every result can have one. Then a line says *Something new stands there*. Press **Mark them** under it: the results go, and what stands behind is marked as well. Look at the outline before you go on: everything in it goes. **Click one more** adds one more thing. Then press **Remove it**: they all go together. Where Roodini is not sure, the line begins with *If something new stands there*.

On a plain wall, backdrop or clear sky, Automatic can add a **Patch without AI**. **+ More** on the results card tries one more method. Once you have kept a removal, the next one in the same photo begins with the method that made it.

<a id="help-remove-shadows"></a>

### Shadows and reflections

**Include shadows and reflections** looks for the object’s own shadow and reflection and takes them along. It uses Select’s model, so get that first.

It works best on an exact selection, such as Roodini’s Select makes. After a loose lasso or brush it finds most shadows too, and takes 2 to 4 seconds longer. If one stays, **draw around the shadow yourself**. It usually misses a shadow that does not touch the object, and a reflection in a mirror beside it. With a cloud model you picked it does not look at all.

After the run a line says what was found. Mostly *No shadow was found* means that there is none. A wide soft shadow on a table can still be there. If you see one, keep the result first, then paint over the shadow and press **Remove it**.

When it says *Its shadow was removed too* and you wanted the shadow to stay, press **Keep its shadow** beside it. That adds one more result. After **Automatic** it is under **+ More** too.

While Roodini is still being set up, the part that finds shadows may not be there yet. The bar then says **For now, paint shadows yourself**. Rest the mouse on it to read when the part comes, or what the setup waits for.

<a id="help-remove-methods"></a>

### Choose a method yourself

Click **Automatic** to see the methods your computer has.

| In the list | Good for |
| --- | --- |
| **LaMa** | Thin and small things: a wire, a speck, a bird. Fast. Larger places come out foggy. |
| **RORem** | People and objects of every size, and shiny things. |
| **FLUX 3** | Medium and large objects |
| **Ideogram 4.6** | Railings, grass and lines |
| **Qwen Lightning** | Shapes hidden behind the object, such as a wheel |
| **FIBO Dev** | Water and bubbles. Slow. |
| **Patch without AI** | Plain backgrounds. Fast, and it needs no engine. |

No method can bring back lettering that was hidden behind the object.

<a id="help-old-photos"></a>

<!-- find: restore, restoration, repair, damaged, scan, scanned, old photo, old picture, crease, fold, tear, rip, dust, speck, specks, spots, stain, faded, yellowed, black and white, colorize, colourise, family photo, face -->

## Old photos: scratches, specks, torn corners

Roodini has no button that restores a photo by itself. It mends some kinds of damage very well, and others not at all. Your scan stays as it is: every repair is a layer above it.

| The damage | What helps |
| --- | --- |
| A torn or missing corner, a stain, a hole in a wall, boards, grass or clothes | **[Remove](#help-remove).** Paint over the place and press **Remove it**. This works very well. |
| A scratch or a fold through such places | The same. The brush may be much wider than the scratch: Roodini looks for the thin line under your paint and takes out only that. Take one line at a time, so that you can judge each. |
| A scratch through a face | The same. What lies beside the line stays as it is. No model knows the person, though: what the scratch itself hides is made up. On a cheek you will not see it. Where it runs through an **eye** or the corner of a mouth, look closely: the eye can come out blurred, or with another look. Try the other results first, then PhotoCraft’s **Clone Stamp**, which copies skin from beside it. |
| Specks and dust all over | A filter of PhotoCraft, [in five steps](#help-dust) |
| A speck on a face | **[Remove](#help-remove)** with a small brush, hardly larger than the speck: **[** makes it smaller. One dab, one speck at a time, then look closely at the face. A speck that nobody sees is best left alone. |
| Faded, yellowed or too dark | **Image › Auto Color** or **Image › Adjustments** in PhotoCraft’s menu. [More of these](#help-photocraft) |
| Black and white, and you want color | The models Roodini downloads would mostly paint a new picture. |

**When Roodini has found a line,** the results card says *Only the thin line under your brush was taken out*. A thing that you painted over in the same go, such as the mast the wires hang on, goes along whole. If you wanted more to go, choose **+ More › All I painted over**. When it is not sure what you meant, it shows both, and the card says which result is which. **+ More** then has both ways, also **Only the thin line**, and the methods below them go on with the way you took last. Whoever wants a whole thing gone paints over all of it, back and forth: Roodini then looks for no line. It does not see a line that is hardly lighter or darker than what lies beside it, or one that is lost among others like it, as on bark. Then everything you painted is painted anew, faces too: press **Discard** and take a brush hardly wider than the scratch.

**Look at every face before you keep a result,** also at one you did not touch. Hold down **Hold for original** to compare. When a face has changed, press **Discard**.

<a id="help-dust"></a>

### Specks and dust: PhotoCraft’s filter

1. In the **Layers** panel click the photo itself, mostly called **Background**, and choose **Layer › Duplicate Layer**, then **OK**. The filter changes the layer it works on, so let it work on the copy. If you do not like it, delete the copy.
2. Open Roodini’s **Select**, type *faces* and press **Find**. Then choose **Select › Inverse** in PhotoCraft’s menu. Now everything but the faces is selected, and they stay as they are.
3. Choose **Filter › Noise › Dust & Scratches**. Begin with **Radius** 4 and **Threshold** 60.
4. Specks are left: take a larger **Radius** for large ones, and a lower **Threshold** for faint ones. Fine patterns go with the specks. On one scan the checks of a coat and the dots of a tie were gone with a threshold of 25, and there again with 60. So look at the clothes before you press **OK**.
5. **Select › Deselect**, and look at the whole photo.

<a id="help-edit"></a><a id="automatic-edit"></a>

<!-- find: change, replace, add, put, insert, colour, color, recolour, recolor, background, sky, clothes, white background, plain background, transparent, product photo, shop, passport, isolate -->

## Edit

![The Edit card over a photo of a sofa. The sofa is selected and the text says make the sofa dark green velvet.](roodini_photocraft/help/edit-card.jpg)

![Before, a gray sofa. After, the same sofa in dark green velvet, with its cushions unchanged.](roodini_photocraft/help/edit-result.jpg)

1. Select what should change, and nothing else. The cushions stayed as they were because they were not selected. With nothing selected the card has three buttons. Press **Point at it** and click the thing in the picture (on macOS and Linux Select opens, and you click in its small preview). After a moment the card is there again with your words. If they name the thing (*make the red leather jacket green*), a click on it takes just that, and not the person who wears it; a line says what was taken, with **The whole person** or **All of it** beside it where you meant more, and **Something else** to click again. **The background** selects everything around the main thing, for another place behind it, and then offers **Plain white**. Where it is not clear what stands in front, click the thing and choose **What now?**. **The whole photo** selects all of it. While something is selected **Point at it** stands beside *Selected*: what you click takes its place. What you wrote in Generate is here too, and the other way round, until you keep a result.
2. Click **Edit** and write what you want. The words in the picture suit a larger model. For DreamShaper, write *a dark green velvet sofa*.
3. Press **Enter** or click **Run edit**. **Shift+Enter** starts a new line. If you write of the cat while the skateboard is still selected from before, the card asks which of them you mean.

While it runs you can write your next change on its card. Results that come meanwhile wait until you stop typing, or press **Show them**.

- **The model.** On Roodini’s own engine the button shows the model it will use. The ones that only remove, LaMa and RORem, are in Remove. With a [ComfyUI of your own](#help-computers) that has at least two of Qwen Image 2.1, FIBO and MiniMax H3, there is also **Automatic**: it tries more than one and lets you compare.
- **Results 1–5** is how many you get. With Automatic the number that suits your words is lit, until you press another one. The model that suits best comes first, and one of them can be called **Color without AI** or **Lettering without AI**.
- **The edge.** What you leave out stays as it is. A new table, wall or sky goes right up to what stands before it, and shows between the teeth of a fork and through hair, so there a large model draws the very edge of the thing anew. A larger piece on the other side of something, such as the floor inside a coil of cable, stays as it is: add it with **Shift** and a click in Select. Where your line runs across the picture, such as a box over the sky, the new part fades out toward it.
- **Reference** attaches [pictures to follow](#help-references).
- **History** brings back earlier prompts. So do the **Up** and **Down** keys.
- **The sliders button** on this card opens **Advanced settings**: a fixed [seed](#help-words), things to avoid, and how strong the change is.
- **An amber line** such as *This area will be drawn at 50%* means the result will be [blurrier than your photo](#help-soft). Roodini’s own engine does not warn you: look for *blurry* on the finished result.

<a id="help-edit-words"></a>

### Say it the right way

| Your model | Write | For example |
| --- | --- | --- |
| Qwen, FIBO, FLUX 3, MiniMax H3 and most cloud models | What should **change** | *make the coat blue* |
| DreamShaper, Realistic Vision, RealVisXL, other Stable Diffusion models and FLUX.1 Fill | What should **be there** | *a blue wool coat with a hood* |

- The gray example in the empty box shows the form that suits the model you chose.
- For something new, such as a cat, select the space it needs, with its shadow. [How to select an empty place](#help-select-more)
- What you do not want: *a green meadow without a fence*, *instead of the gravel*, *no people*. A model from the second row paints every word it reads, so Roodini takes such words out and tells the model separately what must not be there. A note under the results says so: *Not wanted: fence*. FLUX.1 Fill has no place for that: it just does not get the words. Put a comma behind what you do not want: *no makeup, long hair*. A sentence that can be read in two ways goes to the model as you wrote it.
- What is to stay as it is needs no words: it lies outside your selection.
- For lettering, use a model from the first row and quote both texts: *replace the text “Day One” with “Day Two”*.
- For two colors, name each color and its place: *make the jacket navy and the buttons gold*.

- When you keep a result, the box is empty again for your next wish. The **Up** key brings the words back.

<a id="help-edit-plain"></a>

### A plain white background, or none

For a product in a shop you do not need a model that paints. Write *plain white background* into **Edit**, or black, light gray, blue or another plain color, or *no background*. The card then says that Roodini can cut the thing out exactly, and has a button for it, such as *Put it on white* or *Cut it out*.

- The thing itself stays as it is, to the last pixel. Its edge is that of the selection.
- What you picked in Select is what is cut out. With nothing selected, or a patch you drew by hand, Roodini first finds the thing that your words name, or what stands in front.
- If it finds the wrong thing, press **Undo** beside the line on the card. The **Up** key brings your words back. Then press **Point at it**, click the right thing, and press the button again.
- The shadow goes with the background. **Soft shadow**, on the line that comes after *Put it on white*, draws a new one where the thing stands, on a layer of its own. **Undo** beside it takes it away. The same button comes when you write *a soft shadow under the mug*. What hangs, or is cut off at the lower edge of the photo, gets none.
- A wall, a table or a room behind the thing is a picture, not a plain color: *a white brick wall behind her* goes to the model as always.

<a id="help-edit-whole"></a><a id="edit-the-whole-picture"></a>

### Change the whole picture

To turn a sunny afternoon into night, the model must see the whole scene.

- **On your computer:** press **The whole photo** on the Edit card. Use **Automatic** or Qwen. MiniMax H3 does it too, where its [license](#help-models) allows that. FIBO does this badly. The other models Roodini downloads paint a new picture instead, in which people and places are others. The card says so and waits: press **Point at it** to change one thing only, or **Run it all the same**.
- **One thing in it:** when you add something, take something away or give one thing another color, Roodini shows only the place that has changed, and the rest is your own photo. Thin things, such as wires, are an exception. After any other wish the line under the results says *The whole photo was painted anew. Look at faces and small things*, or in which of the results. **Point at it** beside it lets the results go and asks you to click what should change; **Bring back** brings them back.
- **With a cloud model:** clear the selection and pick a model such as **Runware · FLUX 3.1**. The card then says **Edit whole picture**. With a selection, **Whole picture** and **Only the selection** switch between the two. **Some models have no such switch and always change the whole picture**, such as Nano Banana 3 on OpenRouter. Read the title of the card before you run.

<a id="help-expand"></a><a id="outpaint-a-grown-canvas"></a>

<!-- find: larger, bigger, wider, extend, enlarge, uncrop, shape, format, ratio, aspect ratio, 16:9, 4:3, 3:2, 1:1, square, banner, portrait, landscape, border, canvas, room -->

## Expand

![The Expand card. The Right field says 400, and the small picture shows the new strip on the right.](roodini_photocraft/help/expand-card.jpg)

![The same room, now 400 pixels wider on the right. A dashed line marks the old edge.](roodini_photocraft/help/expand-result.jpg)

1. Click **Expand**. No selection is needed.
2. Press **Shape** and choose one: 16:9, 3:2, 4:3, 1:1, 4:5 or 9:16. Or drag an edge or a corner of the small picture outward, or type the pixels for **Left**, **Top**, **Right** and **Bottom**.
3. If you like, say what the new area should show.
4. Click **Expand**.

- **On Roodini’s own engine** the new part of a large photo comes out blurry, however narrow it is. Leave the picture alone while it runs. **Cancel** brings the old canvas back. If you changed the picture meanwhile, Roodini leaves it as it is and tells you: press **Ctrl+Z** until the old canvas is back.
- **On a ComfyUI of your own**, Expand needs FIBO or FLUX 3. With FIBO you usually get two results: for **Wide** the model saw more of the picture, for **Close** only the edge beside the new part. If you add a lot at once it comes out blurrier; add it in two steps.
- **Discard** after Expand brings the old canvas back. **Bring back** returns the Expand, until you run a tool again.

With FIBO or FLUX 3 you can also enlarge the canvas in PhotoCraft, select the empty strip and use **Edit**. Write what it should show, or just *outpaint*.

<a id="help-expand-shape"></a>

### A ready-made shape: 16:9, square, tall

**Shape** fills in the four numbers for you. It only ever adds and never cuts anything off. The line at the top says what comes out: *1536 × 1024 → 1821 × 1024 px · 16:9*.

In the same menu you choose where the new room goes: on both sides, or only on the left, on the right, at the top or at the bottom. Roodini remembers it. If the photo has the shape already, nothing is added; **As it is, a quarter larger** gives it more room all round. A wide shape from a tall photo adds a great deal, and the more you add, the more the AI has to invent.

<a id="help-generate"></a><a id="generate-a-picture"></a>

<!-- find: new picture, create, make, draw, invent, illustration, logo, text to image -->

## Generate

![The Generate card with a prompt about a red vintage bicycle.](roodini_photocraft/help/generate-card.jpg)

![Left, a generated red bicycle against a blue wall. Right, the same picture after asking for flowers in its basket.](roodini_photocraft/help/generate-result.jpg)

1. Click **Generate** and describe the picture: what it shows, where, and in what light.
2. Choose where it goes:
   - **New image** is a picture of its own. Pick a shape, such as *Upright 2:3, a postcard* or *Wide 16:9, a screen*, and a size in megapixels (MP): printed, 1 MP is enough for a postcard, 2 MP for half a page and 4 MP for a full page. **Other shapes** has the rest. Roodini begins with this one, and with a new layer where something is selected; what you choose yourself stays chosen. The button **Edit** beside the line on the card takes your words along to [Edit](#help-edit).
   - **New layer** lies over the open picture. If something is selected, it fills only that; **Whole picture** switches to the full canvas. It never looks at the photo below it. To add something that fits into the scene, use Edit.
3. Click **Generate**. If your words ask for a change of the photo that is open, the card asks first: **Change my photo** goes to Edit, **Make a new picture** goes on.

The line under the text shows the size in pixels. In a new layer, *drawn at 31%* means that the model paints it smaller and Roodini enlarges it. Each model has its own size: DreamShaper and other Stable Diffusion models draw small pictures, FLUX 3 and MiniMax H3 up to about 4 MP.

**Change this one** on the results card keeps the picture and opens Edit with all of it selected. **Bring back the others** returns the rest until you run again. With a small model, first select only the part to change.

**Recent** shows the last five pictures since you opened PhotoCraft. Click one to see it: Roodini opens it again if it is no longer there. After **Keep all**, a click switches between those of the last run. **Shift-click** one to use its words, its shape and its references again.

<a id="help-results"></a><a id="where-results-go"></a>

<!-- find: keep, discard, undo, back, compare, original, before, after, save, export, print, send, email, share, more, better -->

## Choose a result

![The results card, numbered 1 to 7.](roodini_photocraft/help/results.jpg)

1. **The small pictures.** Click one to put that result into your photo. On Windows the **Left** and **Right** keys do the same while the pointer is on your picture. After a click on PhotoCraft’s panels or menus they are PhotoCraft’s own again: click the card first. On macOS and Linux, always click it first.
2. **Hold for original** shows the photo as it was before all of Roodini’s changes, at the same place and size, for as long as you hold it down. After Expand it opens a small picture of it.
3. **Compare** shows the original and the result side by side. With several results, click a number above the pictures to put another result at the left. When Roodini has changed this photo before, **Original** is all of it as it was in the beginning, and **Before this step** shows the place that has just changed as it was a moment ago. Turn the mouse wheel over a picture to come closer: both show the same place. Hold the mouse button down to pull them along, and double-click to see all of it again. **Show what changed** draws a thin line around what the result paints over. When other layers lie above the one you work on, it shows the picture without them, and says so.
4. **Discard** takes all the results out.
5. **+ More** makes more with the same settings and the same selection, also when you have selected something else since. The first new one is shown by itself, unless you have your pointer on the card already. After **Automatic** in Remove it opens a list. **Another try** makes the result you see once more, a little different, or takes the next method that suits where this one would only repeat itself. **Another way, not tried yet** is there when Roodini knows one that suits. Below them you can choose the method yourself. With a cloud model you pay again.
6. **Keep all** keeps every result as a layer. Only the one you chose is visible.
7. **Keep only 1** keeps the one you see and removes the others. With a single result it says **Keep result**, **Keep edit** or **Keep**. On Windows **Enter** does the same.

After Generate the card has **Change this one** instead of 2 and 3.

**More like this one** makes relatives of the result you see: the same character, style and colors, seen in another way. After Generate it is under **+ More**, after an edit of the whole photo it is the button **More like 2** (2 is the number of the result you see). FLUX 3 is best at it. With DreamShaper they stay closer to the first one, and a face can change. It is only there when a computer you use has a model that can do it.

When you add something, such as a plant, a result in which it is missing or mostly cut off comes last, and a line under the small pictures says so. Where it says “perhaps”, look for yourself. Nothing is thrown away. Moods, fog, light, patterns and words cannot be checked this way. What else stands in the marked area may have changed too: look at that before you keep a result.

When you ask for something to be cut out, and now and then for another wish, the AI only cuts something out and changes nothing else. Such a result looks like your photo. It comes last, and the line says so. For a cut-out, use [What now?](#help-select-next) in Select.

You can work on while a run goes on, also in another picture. Results that come meanwhile wait until you are back in theirs, or until your hand rests. The card says so, and **Add results** brings them in at once. When a helper tab shows for a moment, Roodini reads your picture or puts something into it. You can click another tab even then: that photo is not touched, and it is in front again when Roodini is done.

**A bit blurry** or **blurry** on a small picture says how sharp the new part looks beside the rest of your photo, not how good it is otherwise. Rest the pointer on the picture to see at what size it was drawn. Without the word it looks about as sharp as what lies around it. New pictures from Generate never have the word. [Why a result looks blurry](#help-soft)

**While results wait, PhotoCraft’s dotted outline is hidden,** so that you can see the edge. On Windows, press **Ctrl+1** to look closely: the place that has changed comes beside the card.

**After Keep the selection is gone,** so that the next thing you ask for does not go into the old place. For one more change in the same place, click **Select › Reselect** in PhotoCraft’s menu. After Discard your selection is still there.

**To look back after Keep,** hold down **Hold for original** in the line that says *Kept* or *Saved*: your photo is seen as it was before all of Roodini’s changes, until you let go. Without a mouse, hold down the space bar or **Enter** on it. To see it without one of them, click the eye beside that layer in PhotoCraft’s Layers panel, and click again to show it.

**Did you throw away too much?** **Bring back** is in the line under the tool. On macOS and Linux, click the picture’s tab in PhotoCraft before you undo there.

| You pressed | To get it back |
| --- | --- |
| **Discard** | **Bring back**, until you run a tool again. Selecting and **Grow** do not end it. After an Expand it enlarges the canvas again; after a **New image** from Generate it opens the picture again. |
| **Keep only** | **Bring back**, just as long. **Ctrl+Z** would take out the kept one instead. |

While a job runs you can go on working. **Cancel** stops it and changes nothing. Only while [Expand](#help-expand) runs on Roodini’s own engine, leave the picture alone. With **Automatic**, **Stop and use this one** keeps what is finished. If your picture changed in the meantime, Roodini asks before it adds an edit or a removal.

<a id="help-soft"></a>

### Why a result looks blurry

Every model paints at its own size, often about one megapixel. A larger area is painted small and enlarged to fit. The hint on a small picture says by how much: *drawn at 58% of the picture’s resolution*. Where that will be less than 70% on [your own ComfyUI](#help-computers), an amber line says so before you start: *about 3 results, drawn at 41%*.

You need not see it. Many large photos are not that sharp themselves, and a background that is out of focus never is. So the card compares the new part with what lies around it, and says **a bit blurry** or **blurry** only where it shows. LaMa draws at full size and can leave a smear all the same: that is called **blurry** too.

For a sharper edit, select a smaller area, or change one thing after the other. For a sharper removal, paint no more around the thing than you have to. Never take one thing out in pieces: the AI sees the ends of the branch that you left, and paints the rest of it back.

When a spot is soft after a large removal, keep the result. Then paint over that one spot and take it out again with **Ideogram 4.6**, if you have it: under **+ More**, or on the bar in place of **Automatic**. It draws a small place at full size. In our test that gave finer feathers where a branch had been. FLUX 3, RORem and LaMa made the same spots softer. Then do the next spot. If a result says **blurry**, look at the others before you keep it, or press **+ More**.

<a id="help-layers"></a>

## Layers

![PhotoCraft’s Layers panel while results wait: a folder with two results above the photo’s own layer.](roodini_photocraft/help/layers.jpg)

Results arrive as new layers with a mask, directly above the layer you had chosen and the results you kept there. Text and logos above them stay on top. A layer’s name says how it was made: *Object Removal · RORem*.

When a picture has several layers, a button on the bar or card says which ones Roodini looks at:

- *Your layer’s name* **and below** (the default) uses the chosen layer, the results you kept on it, and everything under it.
- **Whole picture** uses everything you see and puts the result on top. It does not change your selection.

After a Keep or a Discard, the layer you worked on is chosen again. A result that covers the whole picture stays chosen, because nothing shows of the layer under it, and so does a new layer from Generate.

Roodini’s results directly above your layer count as part of it, so the next job sees them. Roodini knows them by their names: a layer you rename counts as your own. To go on from one result without those above it, click it in the Layers panel.

PhotoCraft puts a new layer directly above the chosen one, so under the results you kept. Before you add text or a color layer such as Curves, click the topmost layer in the Layers panel. If you forgot, drag the new layer up: **Edit** and **Remove** say so while it is chosen. To paint or heal on a repaired place, click the layer of that result first: what you paint on your photo lies under it and does not show.

<a id="help-save"></a>

<!-- find: phone, mobile, WhatsApp, send, share, email, export, JPG, JPEG, PNG, file -->

## Save a picture

Roodini does not change your photo’s own file, unless you give a new picture that very name and press **Replace it**. To make a new file, click the disk at the right end of the toolbar. It is always there: save as often as you like, another version or one before you go on. After **Keep** and after a cut-out a line beside the bar has the button **Save a picture…** as well (it is there again after **Cancel**), and so has a right-click anywhere on the toolbar. The card is always about the picture in front.

1. **The picture**, or **Before and after**: one picture with your photo as it was at the left and the new version at the right, to show somebody what has changed. *Before* and *After* stand small in a corner of each half; a tick leaves them out. For that Roodini needs your photo’s own file as it was.
2. **Name.** Roodini proposes your photo’s name with *edited* behind it. For the next version of the same photo a 2 stands behind it. A name that is taken is never used without asking you.
3. **JPG or PNG.** JPG is small and opens everywhere. Roodini saves it in very high quality, 95 of 100. PNG loses nothing and keeps see-through parts. Some programs show those black, also in a folder’s small pictures: the file is fine all the same. Roodini remembers which one you took.
4. **Folder.** The new file goes beside your photo. **Another folder…** changes that.
5. **Say in the file that AI was used** adds a note that picture programs and some web sites show: *Edited with AI: Roodini (RORem) painted over parts of this photo*. The line under the tick is what the file will say. What you typed for an edit is not in it. After **Flatten Image** Roodini no longer knows what it did, and the note is only *Edited with AI: Roodini*. A patch without AI is not mentioned. What your photo’s own file says about AI already goes into the new one as well, also without the tick.
6. **Save** writes the picture as you see it, in full size, with your photo’s colors and its camera data such as the date and the place. **Show in folder** then takes you to it, and **Next photo…** opens another one from the folder of this one.

**To get the picture onto your phone,** send the JPG to yourself, by email or in a chat, or put it into the online folder that your phone shows too, such as OneDrive, Google Drive or iCloud.

**When you close the picture, PhotoCraft still asks whether to save.** You can press **Don’t Save**: you have your new file, and only the way back to single steps is lost. On Windows a small card below that question says so, as long as the new file shows the picture as it is now. After **Before and after** alone the new version itself is not saved yet: click **Save a picture…** once more and take **The picture**. **Save** makes a PSD of a JPG that has layers, a file of PhotoCraft’s own to go on another day, and leaves the JPG as it is; **File › Save As** does the same at any time. After **Layer › Flatten Image** there are no layers any more: then **Save** writes into your photo itself, so press **Don’t Save**.

Pictures with CMYK or Lab colors or with 16 or 32 bits per color would lose something this way. The card says so. Use **File › Save a Copy** in PhotoCraft for them. PhotoCraft then mentions *warnings*, for example about compression in a JPG. That is normal, and your picture is fine.

<a id="help-photocraft"></a>

<!-- find: brighter, brighten, darker, lighter, brightness, exposure, contrast, light, colours, colors, colourful, colorful, saturation, vivid, warmer, cooler, black and white, grayscale, straighten, rotate, turn, horizon, crooked, crop, cut, resize, smaller, file size, megabytes, sharpen, sharper, blurry, noise, grain, filter, slider -->

## Brighter, straighter, smaller: PhotoCraft does it

For these you need no AI. PhotoCraft has a slider or a tool for each, and changes nothing else in your photo. If you write such a wish into **Edit**, Roodini says where it is, and **Open it** takes you there. Except for Qwen Image Edit, the models Roodini downloads do not see what is there now and would paint something new, so Edit then runs only when you click **Run it all the same**.

| You want it | In PhotoCraft’s menu |
| --- | --- |
| Brighter, darker, with more contrast | **Image › Adjustments › Brightness/Contrast** |
| More or less colorful | **Image › Adjustments › Vibrance**. It cannot color a black and white photo. |
| Warmer or cooler | **Image › Adjustments › Photo Filter** |
| Black and white | **Image › Adjustments › Black & White** |
| Straight | **Image › Image Rotation › Arbitrary** |
| Cropped | The **Crop Tool**, among the tools at the left |
| Smaller, for the web or an email | **Image › Image Size** |
| Sharper | **Filter › Sharpen › Smart Sharpen** |
| Without grain | **Filter › Noise › Reduce Noise** |

They change what is selected, or the whole layer if nothing is. After a removal the photo has several layers: choose **Layer › Flatten Image** first, or only one of them changes. After that do not use PhotoCraft’s own **Save**, which would write over your photo: [**Save a picture…**](#help-save) makes a new file.

<a id="help-references"></a><a id="reference-images-and-panel-layout"></a>

## Reference pictures

A reference shows the model something words can’t: a fabric, a face, a style.

1. In Edit or Generate, pick a model from the table below: one on your own ComfyUI, or a cloud model. The models Roodini downloads do not take references.
2. Click **Reference › + Add image**. PNG, JPEG and WebP files work, up to 16 MB each. The list shows each picture with its number.
3. Call them by that number: *the cat from image 1 in front of the castle from image 2*. The gray example in the empty box shows how your model wants it.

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

Click the sliders button beside Roodini’s **×**.

| Entry | What it is for |
| --- | --- |
| **Settings › Interface size** | Larger or smaller letters, toolbars and cards, at once. **Automatic** follows your screen. The first lesson and **Help and shortcuts** ask *Letters too small?*, with the button **Larger**, and then name the keys for working [without a mouse](#help-keyboard). |
| **Settings › Save a picture…** | [A new file](#help-save) with the picture as you see it, like the disk on the toolbar |
| **Settings › Set up Roodini** | Every part of the AI on this computer: get one, take one off, **Check everything**, repair the AI engine, or take the AI off. **Show me a removal** is there too. Not in the list if all your tools work on another computer. |
| **Settings › Computer** | [Which computer does the AI work](#help-computers), and Roodini’s own AI engine |
| **Settings › Cloud services** | [Paid services](#help-cloud). Off until you turn them on. |
| **Settings › Manage models** | [Get models](#help-models) or uninstall them, and choose which ones each tool lists |
| **Settings › Generation** | On Roodini’s own engine: how long a model works on a picture (**Steps**), how closely it follows your words, and how the edges blend in (**Repaint margin** and **Edge softness**; while they are 15 and 6, Roodini goes by the shape of what you marked). On [a ComfyUI of your own](#help-computers): the edge of an edit and options for FIBO, only for an Edit with a model you picked yourself. |
| **Settings › Toolbar placement** | Nine places for the toolbar, on Windows whether your photo makes room for it, the compact toolbar, where only the tool in use has its name, and the way back to the default |
| **Settings › Updates** | [A newer Roodini](#help-updates), and whether Roodini looks for one by itself. When there is one, this entry says **Update to** and its number. |
| **Settings › Help and shortcuts** | What each tool does, the shortcuts, this guide, the version and the way back to the one before |
| **Settings › Privacy and uninstalling** | [What leaves this computer, what is kept where](#help-privacy) and how to get rid of it, in this guide |
| **Settings › Rate results** | Stars and notes for your own records. They stay on this computer. After a few ratings, Roodini shows the methods you like first. |
| **Settings › Hints** | The small cards that say what a control does: with pictures, words only, or off |

<a id="help-models"></a><a id="managed-engine-models"></a>

<!-- find: download, better, best, quality, memory, license, size -->

## Models

A model is a file that has learned one kind of work. **Settings › Manage models** lists them with their size: yours under **Installed**, the rest under **Available**. **Download** gets a model with everything it needs. The list does not say what fits your graphics card, so compare the last column with your card’s memory.

| Model | Good for | Download | Graphics memory |
| --- | --- | --- | --- |
| **LaMa** | Removing wires and small things | 0.2 GB | 2 GB |
| **RORem** | Removing people and larger things | 6.5 GB | 8 GB |
| **WeVisOne-VL**, smaller | Select, shadows | 2.7 GB | 4 GB |
| **WeVisOne-VL**, more exact | Select, shadows | 4.6 GB | 8 GB |
| **DreamShaper 8** | Edits, Expand and new pictures, fast. Also a second way to remove large things | 2 GB | 4 GB |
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

<!-- find: another computer, network, server, stronger, ComfyUI, address, port, SSH, start, stop, engine -->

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

<!-- find: privacy, private, data, safe, secure, internet, online, offline, upload, send, metadata, telemetry, tracking, stored, storage, folder, files, disk, space, gigabytes, GB, log, history, prompts, account, company, boss, delete -->

## Privacy: what leaves this computer, and what is kept where

**Your pictures stay on this computer** as long as [Cloud services](#help-cloud) are off, which they are until you turn them on, and as long as you have not chosen another computer. Roodini needs no account and counts nothing about you.

| What goes out | When | How to stop it |
| --- | --- | --- |
| Downloads of the AI engine and the models, from GitHub, Hugging Face and pypi.org, and from Microsoft for one file that Windows may lack. If a download does not get through, a question to Microsoft whether the network wants a sign-in | When you press **Set it up** or **Download** | |
| With the small download only: Python and Pillow for Roodini, on Windows from python.org and pypi.org, on Linux and macOS from GitHub and pypi.org (which hands out its files from files.pythonhosted.org) | When you agree to it during the installation | |
| The question which Roodini is the newest, to GitHub. Nothing else goes with it. | Once a day | Untick **Look for new versions once a day** in **Settings › Updates** |
| Your picture and your words, to another computer of yours | Only if you [choose one](#help-computers) | Choose **This computer** |
| Your words, and your picture if you allow it, to a company | Only if you turn on [Cloud services](#help-cloud) | **Settings › Cloud services › Your computers only**, then **Save settings** |

### Where your pictures go

Roodini sends the AI engine the part of the picture it works on, or all of it for a large area, the selection, your words and any references. Select sends the whole picture, made smaller. On Windows it does so as soon as the pointer rests on the picture while **Pick** is lit, so that things can light up.

- **On this computer** the engine, a free program called ComfyUI, runs beside PhotoCraft, so nothing leaves it. Roodini deletes those copies when the job is done. Only masks that Select made stay, with the words you typed for it, until the AI engine starts again.
- **On another computer of yours** they stay in ComfyUI’s temporary folder until ComfyUI restarts there. The result files there also contain your words.
- **Between PhotoCraft and Roodini** pictures pass through Roodini’s own folder `exchange`. PhotoCraft names it in its status bar, such as *Saved … \exchange\Roodini preview*. Each file there is deleted again as soon as it has been read.

**Settings › Computer** says whether copies for the AI engine are still there. **Delete them** removes those on this computer. Your own photos are never among them, and Select’s masks are not counted.

### What is kept where

On Windows, in your own user folder. Type a path into the address line of a folder window to open it.

| Folder | What is in it | How much |
| --- | --- | --- |
| `%LOCALAPPDATA%\Roodini` | The AI engine and its models, unless you chose another drive | 16 to 18 GB with all parts |
| `%LOCALAPPDATA%\Roodini for PhotoCraft` | Roodini itself, and the version before the last update | About 60 MB, and 10 MB more after an update |
| `%APPDATA%\Roodini for PhotoCraft` | Your settings, your last 30 prompts, the keys for paid services (encrypted), the logs, and the folder `exchange` | A few MB |

On a Mac the last two are in `~/Library/Application Support/Roodini for PhotoCraft`, on Linux in `~/.local/share/roodini-photocraft` and `~/.config/roodini-photocraft`. [Every file, and what it holds](https://github.com/Omegadarling/Roodini/blob/main/docs/photocraft-design.md#what-it-keeps-on-this-computer)

Uninstalling Roodini leaves the last folder, with your settings and keys. To get rid of everything, delete it afterwards. [How to uninstall](#help-updates)

<a id="help-cloud"></a><a id="choose-a-cloud-model"></a>

<!-- find: price, prices, cost, costs, free, pay, buy, money, subscription, company, API key, OpenAI, Runware, online -->

## Cloud services

Paid services can do the AI work instead of a computer of yours. They are **off** until you turn them on, and you decide separately whether your pictures may be sent.

1. Choose a company from the [list below](#cloud-providers-and-models), make an account on its website and create an *API key* there, a kind of password.
2. Open **Settings › Cloud services**, paste the key into **Paste key** and click **Save**.
3. Tick the provider and **Use cloud services**.
4. Tick **Allow sending the image and mask** for Edit, Remove, Expand and reference pictures. Generate from words works without it.
5. Click **Save settings**. Closing the card without it loses the ticks. The key is saved already.
6. Pick a model marked **(cloud)** in a tool’s list. Is there none? Open **Settings › Manage models**, choose your **Provider**, open **Catalog** and click **Add**.

Before a paid run the card says who gets it and what is sent, in amber. A request can cost money even if you cancel it. **Only the company itself names the price.** Where a list in Roodini shows one, it may have changed since: the company’s website has the one that counts. Roodini itself is free.

**What is sent.** Generate sends your words and any references. Edit, Remove and Expand can send the **whole picture**, also outside the selection.

**How sharp it is.** Most services work at about 1.5 megapixels for the whole picture. A small area of a large photo can come back blurry.

**Where keys are kept.** On Windows in your [settings folder](#help-privacy), encrypted for your account alone; else in the macOS Keychain or the Linux Secret Service. **Forget** deletes a key.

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

<!-- find: error, problem, crash, broken, stuck, slow, nothing happens, does not work, support, bug -->

## If something goes wrong

| What you see | What to do |
| --- | --- |
| No toolbar over PhotoCraft | PhotoCraft was opened from its own icon, or by double-clicking a photo. Save, close it and open **PhotoCraft with Roodini**. On Linux, open PhotoCraft from the app menu instead. On a Mac you may have quit Roodini, for example with **Cmd+Q** after a click on its toolbar: then leave PhotoCraft open, and open **PhotoCraft with Roodini** again. |
| Only the small kangaroo | The toolbar is hidden, or the window is very small. Click Joey, press **Ctrl+Alt+O** or enlarge the window. |
| **A selection has no dotted line** | It is switched off. Click **Show it** in Roodini’s message about it, or tick **View › Show › Selection Edges** in PhotoCraft’s menu. Roodini hides the line while results wait; if PhotoCraft was closed meanwhile, Roodini shows it again the next time you open a picture. |
| The installation stops | Do what the window says, or look under [If something is in the way](https://github.com/Omegadarling/Roodini/blob/main/docs/install.md#if-something-is-in-the-way). On Linux, see [step 1 there](https://github.com/Omegadarling/Roodini/blob/main/docs/install.md#linux); on a Mac, [step 2 there](https://github.com/Omegadarling/Roodini/blob/main/docs/install.md#photocraft-on-macos). |
| Roodini opens as a page in your browser | The Python it uses has no Tk, which draws the toolbar. The Python of the portable ComfyUI is one of those. On Windows, open the [download](#help-install) again: it brings the right one. On Linux, install [Tk](https://github.com/Omegadarling/Roodini/blob/main/docs/install.md#linux). |
| The green button is gray | Rest the pointer on it. Often nothing is selected: **or click on it** or **Point at it** opens Select. Or results are waiting for **Keep** or **Discard**. Or PhotoCraft’s Quick Mask is on: press **Q** in PhotoCraft, or click **Leave Quick Mask**. |
| A click selects nothing in Roodini’s Select | **Pick** must be lit: press it, then click. It goes out when you press **Esc** or choose one of PhotoCraft’s tools. After one of its menus or panels it can pause: click the picture once or twice, and it goes on. On macOS and Linux, press the arrow on the Select card first. See [Select](#help-select). |
| PhotoCraft’s own tool does nothing on the picture | **Pick** is lit in Roodini’s Select. Press **Esc**, or choose any tool in PhotoCraft. |
| *Nothing found there*, *Not found* or *No object found* | Drag a box around the object, or describe it and press **Enter**. Or draw roughly around it with PhotoCraft’s Lasso and press **Make exact**. |
| PhotoCraft’s Object Selection finds nothing, or marks half the photo | The chosen layer is one of Roodini’s results, for example because you just opened the file. Click your photo’s layer, or tick **Sample All Layers** in PhotoCraft’s options bar. |
| New text is cut off, or a repaired place does not change with a Curves layer | The new layer lies under a kept result. Drag it to the top of the Layers panel. |
| The shadow stayed | Draw around it too and run Remove again. See [Shadows](#help-remove-shadows). |
| A removed place looks smeared | You may have only LaMa, the part for small things. Get **Remove people and large things** in **Settings › Set up Roodini**. |
| An edit ignores your words | Small models do that on flat areas. Describe what should *be there*, or use RealVisXL 5. |
| *No shadow was looked for: the part that finds shadows is not on this computer.* | Get WeVisOne-VL in **Settings › Manage models**. |
| This computer **needs you** | Click the words. A card says what is in the way, such as a graphics driver that is too old, and has a button for it. |
| A tool worked before and does not any more | **Settings › Set up Roodini › Check everything** reads every file and tries each tool. If that does not help, **Repair or remove** there gets the AI engine once more; your models stay. |
| **AI is off** below *This computer*, or *The AI engine on this computer is off* | Click **Start it** in the message, or **Start the AI engine** in the list that opens when you click the computer. To have it start by itself every time, tick **Start the AI engine with PhotoCraft** in **Settings › Computer › AI engine settings**. |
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

<!-- find: keyboard, keys, hotkey, key -->

## Shortcuts

| Keys | What they do |
| --- | --- |
| **Ctrl+Alt+O** (**Control+Option+O** on a Mac) | Hide Roodini or show it again. Use the left Alt key. On Linux, click Roodini first. |
| **Ctrl+Alt+K** | Use Roodini [without a mouse](#help-keyboard). While results wait it goes to **Keep**, while a job runs or **Select** looks for something to **Cancel**. Not on a Mac. |
| **Enter** after painting | On Windows: the same as the green **Remove it**, as long as the brush from Roodini’s bar is in your hand. After a tablet pen the key can be PhotoCraft’s: press the button then. |
| **Left**, **Right** while results wait | Show the result before, or the next one. On Windows, with the pointer on the picture or on Roodini. On macOS and Linux, click the results first. |
| **Enter** while results wait | On Windows: keep the one you see, as the green button does, wherever **Left** and **Right** work. Not in the first second after they have come. After a tablet pen press the button. |
| **Enter** / **Shift+Enter** in a text box | Start / a new line |
| **Up**, **Down** in a text box | Bring back what you wrote before |
| **Esc** | Close the card that is open, one with each press. It also stops the job you have just started and switches **Pick** off. Later a job stops with **Cancel** on its card. An open menu, a transform or a lasso of PhotoCraft’s ends first. After a tablet pen Esc can be PhotoCraft’s: press the × then. On macOS and Linux, click Roodini first. |
| **L** in PhotoCraft | Your Lasso, also when **Remove** has just given you the brush. On macOS and Linux press **Shift+L** then. |
| **Page Up**, **Page Down**, the wheel | Move a long card while the pointer is on it |
| **F1** | Open this guide at the right place, while a hint shows or for the button with the white frame. On macOS and Linux, click Roodini first. |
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

<!-- find: faces, face, people, hands, text, letters, quality -->

## What Roodini cannot do

- **Know what was hidden.** It invents a background that fits. Hidden lettering, faces and exact shapes need a reference or your own hand.
- **Paint large areas at full sharpness.** See [Why a result looks blurry](#help-soft).
- **Keep 16 bits in a result.** Result layers are 8-bit. Your own layers stay as they are.
- **Always find a shadow.** It can also take something else for one, such as a metal rail under a glass table.
- **Work with PhotoCraft hidden on Linux with Wayland.** Bring the window back to the front to receive a result.

<a id="help-updates"></a><a id="after-updating-photocraft"></a>

<!-- find: uninstall, remove roodini, delete roodini, deinstall, newer, version, upgrade, old version -->

## Update, go back, uninstall

- **Update:** once a day Roodini asks GitHub which version is the newest, and sends nothing else. When there is a newer one, a card opens once and says what is new in it. After that you find it in **Settings › Updates**, where **Look for a new version** asks right away. **Update now** installs it, but not while a job runs or results wait for you, while a picture is being saved, or while the ComfyUI that Roodini has started works on something else. Roodini closes for a few seconds and comes back in the same PhotoCraft, where your pictures have stayed open. Your settings, keys, computers and models stay, and so do the words in the prompt boxes. **Bring back**, **Recent** and your reference pictures start empty. If the new version does not work on your computer, you keep the one you have, and Roodini says why.
- **Without being asked:** tick **Install them when I close PhotoCraft, without asking**. Roodini then downloads a new version while you work and installs it after you have closed PhotoCraft. If a model is still downloading at that moment, the update waits until you close PhotoCraft the next time. If a new version has not come in that way for a week, the card opens once after all. To hear nothing of new versions, untick **Look for new versions once a day**.
- **Update** from 0.54 or older: these cannot update themselves yet. Close PhotoCraft, then download and open the new version, as under [Set it up](#help-install). It asks once. On Linux and macOS, unzip the new download and run `sh install.sh` in it again.
- **Go back:** **Settings › Help and shortcuts › Go back to the previous version** brings back the one you had before the last update. The newer one is then no longer offered or installed by itself, but **Update now** still gets it. Version 0.56.1 and older do not know where you have put the toolbar: it is in its usual place then, and you can pull it back. After you installed a version by hand there is none to go back to. Then install the earlier [release](https://github.com/Omegadarling/Roodini/releases) again. Those before 0.54.0 need a Python 3.10 or newer with Pillow on your computer.
- **Uninstall** (also described in **Settings › Help and shortcuts**): open **Uninstall Roodini for PhotoCraft** from the Start menu or your applications. PhotoCraft, your settings and your keys stay; [their folder](#help-privacy) can go too if you want nothing left. On Windows it asks whether to delete the AI engine and its parts too, and says how much room that makes. Say no if you also use Roodini in GIMP.
- **Only the AI:** **Settings › Set up Roodini › Repair or remove › Take the AI off** makes the same room and keeps Roodini. You can set it up again at any time.

After an update of PhotoCraft there is nothing to do. This guide was checked with PhotoCraft 0.24.6 and 0.25.0. An older one than 0.24 has no Selection Brush and cannot put a plain color behind a thing: update it, or mark with its lasso.

<a id="help-companies"></a>

<!-- find: administrator, admin, IT, business, office, organization, employees, staff, many computers, deploy, rollout, lock, block, policy, firewall, GDPR, license, licenses, commercial -->

## For companies

- **Installing.** Each person installs Roodini for themselves, [without an administrator](https://github.com/Omegadarling/Roodini/blob/main/docs/install.md#windows). There is no package for many computers yet.
- **Room.** 16 to 18 GB in each person’s user folder, or in a folder they choose. Or one strong computer with ComfyUI does the AI work for all: choose **Other ways › Another computer of mine** in the setup. Roodini itself then takes about 60 MB, and the pictures go [to that computer](#help-computers).
- **What goes out.** No picture, as long as nobody turns on [Cloud services](#help-cloud) or chooses another computer. [Everything else that goes out](#help-privacy) is in one table. To stop the daily question for a newer version on every computer, set the environment variable `ROODINI_NO_UPDATES` to `1`.
- **Cloud services** are off until somebody turns them on and pastes a key. There is no lock for that yet. To be sure, block these addresses in your network: `api.openai.com`, `api.runware.ai`, `fal.run`, `api.magnific.com`, `api.bananaapi.io`, `openrouter.ai` and `api.anthropic.com`.
- **Licenses.** Roodini and the parts that the setup gets are free at work too. Some of the [other models](#help-models) are not.
- **Uninstalling.** Each person opens **Uninstall Roodini for PhotoCraft** in the Start menu. It asks whether the AI should go too. The settings, with any keys, stay in `%APPDATA%\Roodini for PhotoCraft`: delete that folder as well.

<a id="how-it-works"></a><a id="existing-server-models"></a><a id="flux-3-image-klein"></a><a id="qwen-image-21"></a><a id="fibo-20"></a><a id="minimax-h3-image"></a><a id="ideogram-46-dev"></a><a id="moss-anypaint"></a><a id="moss-image"></a><a id="sdxl"></a>

## Read more

- [Installing: Linux, macOS, AMD cards, ComfyUI’s Python](https://github.com/Omegadarling/Roodini/blob/main/docs/install.md)
- [Model files for your own ComfyUI](https://github.com/Omegadarling/Roodini/blob/main/docs/photocraft-models.md)
- [What leaves this computer, and what is kept where](#help-privacy)
- [How Roodini talks to PhotoCraft](https://github.com/Omegadarling/Roodini/blob/main/docs/photocraft-design.md), for those who build such things
- [What changed in each version](CHANGELOG.md)

<a id="credits-and-license"></a>

## Credits and license

Roodini, formerly OpenFill’s Baby, builds on [Beckett Harriman’s OpenFill](https://github.com/beckettharriman/openfill) and is licensed under Apache 2.0 (see `LICENSE`). It runs on [ComfyUI](https://github.com/comfyanonymous/ComfyUI), with [comfyui-inpaint-nodes](https://github.com/Acly/comfyui-inpaint-nodes) by Acly and [ComfyUI-GGUF](https://github.com/city96/ComfyUI-GGUF) by city96. The models belong to their authors, under their own licenses. PhotoCraft is by its own authors, and Roodini is not affiliated with it. The photos in this guide were made and edited with AI models.
