# Changelog

All notable changes to Roodini for PhotoCraft (called OpenFill for PhotoCraft up to 0.48.0) are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.57.0] - 2027-01-01

Easier for people who use it for the first time.

### 0.57.0

- The toolbar stays where you put it, on Windows your photo makes room for it, and its button **Save a picture…** writes a new file beside your photo.
- **Remove** says what comes next, and only the thing you marked changes. The face or the door handle beside it stays as it is.
- With nothing selected, **Generate** now makes a new picture, until you choose **New layer** once.

Twenty simulated beginners had tried 0.56.1 with a mouse, a photo and a wish each, and many of them, with a few new ones, tried unfinished versions of 0.57.0 in three more rounds. These are the repairs of what stopped or misled them:

**The toolbar and your photo**

- The toolbar has one place. It stays where you put it, for every tool, while a job runs and when the results are there. Pull it by any part of it, also by its name.
- On Windows your photo makes room: it is shown a little smaller and higher, so that the toolbar lies beside it. When you hide Roodini, the photo gets its size back. A view that you have chosen yourself is never touched. **Settings › Toolbar placement** switches this off.
- On Windows the toolbar goes out of sight while a menu of PhotoCraft is open. **Tab** hides it together with PhotoCraft's panels.
- "Selected: 4.6% of the picture" is measured now. It could say "up to 63%" for a few thin lines. The small cross beside it takes the selection away.
- When PhotoCraft's own gray strip lies on your photo after a stroke or while results wait, a line offers once to hide it, and says how it comes back (Windows).
- What the line beside the bar says of one photo is not shown over another one. It is there again after **Cancel** and **Grow**.
- Results at 100%: the place that has changed comes beside their card, not under it (Windows).

**Larger letters**

- **Letters too small?** stands on the first cards and in **Help and shortcuts**, with a button **Larger** beside it. One press takes the next size at once, and the same card stays open. It then names the keys for working without a mouse, and the place where PhotoCraft's own letters are made larger. In **Settings**, **Interface size** is the first entry.
- The tools keep their names. Where there is no room for them beside the icons, they stand under them.
- On a 4K screen at 200% there are sizes up to 300%.
- The guide opens in the same larger letters.
- On a Mac the letters grow too. Up to 0.56.1 only the bars and cards around them did.

**Remove**

- With nothing marked the bar says **Paint over what should go**, with a button **or click on it**. After a click there, **Click one more** marks the next thing. **Remove** stays lit meanwhile, with **Remove it** in its place, and **Point at it** stays in **Edit** in the same way. If you clicked what went last, you can click at once in the next photo too (Windows). The brush is in your hand as soon as you press **Remove** in the toolbar, in a size that suits the photo. One of PhotoCraft's own selection tools stays in your hand, and **L** still gives you your lasso (on macOS and Linux **Shift+L**). Whoever has used Roodini before on macOS or Linux takes the brush with its button, as always.
- The button that does it is called **Remove it**. Two buttons of one name made people press the wrong one.
- After a single dot the bar offers **Take the whole thing**. After a ring it says that the inside is marked too, and offers **Only the ring**: PhotoCraft's brush fills a ring (Windows).
- Only the thing you marked changes, with what it holds and a narrow border. The border was up to 48 pixels wide and took the face under a scratch, the handle of the car in front or the leg of the table along.
- Paint over a scratch, a cable or another thin line with any brush: only the line goes, and the face it runs across stays. Where Roodini is not sure, it shows both: the line alone, and all you painted over. **+ More** has **All I painted over** and **Only the thin line** too.
- With the models that Roodini downloads, Automatic makes its two results in two different ways. They were nearly the same.
- Automatic no longer puts a new car where the old one stood: Roodini looks for that and leaves such a result out. When every result has something new in it, because more of the same stands behind, a line says so, and **Mark them** marks what stands behind as well.
- A result that is much blurrier than another one no longer comes first. Messages about results that you cannot see are gone.
- "Its shadow was removed too" has a button **Keep its shadow**: one more result that leaves it in.
- On Windows the arrow keys no longer push the marked piece of the photo by a pixel while a removal runs or its results wait.
- While a better part of the AI is still on its way, a line beside **Remove it** says *Rough now, good in about 4 minutes*, but only where that matters. **Remove it** then asks: **Wait, then remove it** goes on by itself when that part is here, and **Do it now, roughly** does not wait. The tick for shadows says when they can be found.
- On your own ComfyUI a removal in a large photo comes out sharper: the method is shown no more around the thing than it needs. Where a place is too large for that, the bar says so before you start: *about 3 results, drawn at 41%*.
- **+ More** begins with two plain lines: **Another try**, and **Another way, not tried yet**. The methods with their names stand below, under **Or choose the way yourself**.
- Once you have kept a removal, the next one in the same photo begins with the method that made it.
- The car, the person or the cup right beside what you marked keeps its edge, such as the red of a tail light, and what you took out of the marking with the minus or the eraser stays as it is.
- The dark shade under a thing that lies on a table goes along, also where leaves make it green. A green stump stayed beside the vase.
- A branch as thick as an arm is no thin line any more: no result takes out only the light along it.

**Keep and save**

- **Save a picture…** writes a new file beside your photo, such as *Lake edited.jpg*, in full size, with the date and place of the photo, also of a TIFF. Hidden layers and old small pictures in the photo's file do not go along. It never replaces a file without asking. It has a button of its own on the toolbar, and stands in **Settings** and in the line that comes after **Keep**. That line also says that your photo's own file is as it was. After results you discard it still knows that your picture is saved.
- **Before and after** saves both versions side by side in one picture, with these two words on them if you like.
- **Say in the file that AI was used** adds a note for people and programs, such as *Edited with AI: Roodini (LaMa) painted over parts of this photo*. It is off at first.
- **Save a picture…** remembers whether you took JPG or PNG. After saving, the line names the button to press when PhotoCraft asks once more: **Don't Save**. It does so only while the new file shows all of the picture, and not after **Before and after** alone. **Next photo…** beside it opens another one from the same folder. On Windows a small card stands below that question as well, and names the file your picture is in.
- After a click on **Save a picture…** in the line under the bar the cursor is in the name, and **Enter** saves.
- A tall picture that is shown whole stays in the middle when its results come. It jumped into a corner.
- The new file stands first on PhotoCraft's start page, and Roodini's own helper pictures no longer stand there.
- Two photos with the same name are no longer mixed up, and after PhotoCraft's own **Save As** the line, **Before and after** and the date of the photo stay with the picture.
- While a result is kept, the photo no longer shows its old state for a moment, and after an Expand the view stays where you put it.
- The selection is gone after **Keep**, so the next edit does not land in the old place.
- New layers say how they were made, such as *Object Removal · RORem*.

**Results**

- **Hold for original** shows your photo as it was before all of Roodini's changes, in the photo itself, for as long as you hold the button. It is there after **Keep** too.
- **Compare** shows the original and the result side by side, the whole photo when Roodini has changed it before. **Before this step** shows the place that has just changed, and a number shows another result. Turn the mouse wheel to come closer. **Show what changed** draws a thin line around it.
- **Left** and **Right** show the result before or the next one.
- A small picture says **blurry** or **a bit blurry** where the new part looks softer than what lies around it, whatever made it. It said "40%", also on results that looked sharp, and nothing on a smear.
- With Ideogram 4.6 on your own ComfyUI, the hint before a large removal and the line after it say what helps against soft spots: take out a small one once more.
- **Try again** under the results tries at once. After an Automatic removal **+ More** begins with **Another try**. The first new result is shown at once, and the notes under the results speak of all of them.
- When you add something to the whole photo, take something away or give one thing another color, only the place that has changed is shown. The rest is your own photo. After any other edit of the whole photo a line says so: look at faces and small things.
- If you add something and it is missing in one of the results, that one comes last. A result that comes out as another picture is made once more. If that is another picture too, it comes last, and a line says so.
- When you change the table under a plate or the wall behind somebody, no dark ring of the old one lies around them any more (larger models).
- An edit with Qwen Image 2.1 no longer comes out speckled in magenta.

**Select, Edit and Expand**

- **What now?** in Select says what you can do with a selected thing: remove it, change it, cut it out with no background or on white, or select everything else.
- On Windows what you have picked is tinted pink. When a click has taken the place of an earlier pick, **Both** brings that one back beside it.
- Type *the background*, and everything around the main thing is selected. What carries that thing stays too: the skateboard under the cat, the plate under the salmon, the umbrella in the hand.
- A box finds small parts too: the vent of a mask, a buckle, or a piece of a hose as far as the box goes. If nothing in the whole photo fits it, Roodini looks into the box itself.
- **The smallest part** is one piece now, not both hoses of a mask and its straps with them. Where the AI cannot tell the edge of a part, Roodini looks closer at that place. A click on a part leaves out crumbs that lie far from it.
- After a click only the selection shows, until the mouse moves on to something else (Windows).
- A flower that is selected by its head offers its stem and leaves.
- When finding takes much longer than the last time, a line says so and what you can do instead of waiting, and Roodini asks once more by itself if that computer has nothing else to do.
- On Windows a box where nothing was found can be used itself, for something new in an empty sky: **Take the whole box**.
- **Edit** without a selection has three buttons: **Point at it**, **The background** and **The whole photo**. The models that only remove are no longer offered there. **Point at it** knows the thing that your words name: with *make the red jacket green* a click on the sleeve takes the jacket, not the woman. With *make the windows blue* a click on one takes all of them.
- With the models that Roodini downloads, an edit of **The whole photo** paints another picture. The card now asks first: **Point at it**, or **Run it all the same**.
- What you wrote goes along from **Generate** to **Edit** and back until you keep a result. The box on the card of a running job is empty, for what comes next; the words that run come back when it was cancelled or you discard the results. Results wait until you have written there, or press **Show them**, and no letter goes to PhotoCraft when a box goes away.
- When your words name another thing than the one that is still selected from before, **Edit** asks before it runs: *You wrote the cat, but something else is selected*. While something is selected, **Point at it** stands beside it.
- The number of results that is lit is the number you get. With Automatic it is the one that suits your words until you press another: **1** gives one result.
- After **The background** there is a button **Plain white**. On macOS and Linux, Select's card says meanwhile that it looks, with **Cancel**, and where it is not clear what stands in front it opens the small preview for your click.
- For the models that paint what they read, Roodini takes what you do not want out of your words. It reads lists (*remove the car, bin and sign*), what shall come instead, and *remove the red eyes* more carefully.
- Write *plain white background*, *put the mug on black* or *cut out the dog* into Edit, and a bright button does exactly that. Your thing stays as it is.
- **Soft shadow** then puts one under it, without AI. It is drawn from the outline, on a layer of its own. Write *a soft shadow under the mug* for the same button.
- *No*, *without* and *instead of* work: what you do not want is no longer painted.
- Write *make the photo brighter*, and Edit says where PhotoCraft does that, with a button that opens it. Most of the models that Roodini downloads would paint another picture.
- After **Keep** the box for your words is empty for the next wish. The up arrow brings the words back.
- **Expand** has a list of shapes: 16:9, 3:2, 4:3, 1:1, 4:5 and 9:16. With several parts it says how long the rest takes. The line with the sizes is no longer cut off.

**Generate**

- With a photo open, Generate begins with **New image**. A line has the way to **Edit** for whoever wants to change that photo, and words such as *put sunglasses on the cat* are asked about: **Change my photo** or **Make a new picture**. What you choose yourself, **New image** or **New layer**, stays chosen.
- The shapes have words, such as *Upright 2:3, a postcard*.
- All results of a run are seen at once, up to five. **Change this one** offers **Bring back the others**.
- **+ More** is there after Generate too: as many again from the same words, or more like the one you see, with the same character, style and colors. After an edit of the whole photo **More like 2** does that.
- The list of **Reference** pictures shows them small, with their numbers, and the gray example says how to name them: *the cat from image 1 in front of the castle from image 2*.
- The hint of the size says what it is good for in print.
- **Bring back** after a discarded new picture is offered with another photo open too.
- A click on a picture under **Recent** opens it, also when it was closed or taken out. **Shift-click** brings back its shape and its references with the words.

**Keys**

- On Windows **Enter** starts Remove after painting and keeps the result you see, **Esc** closes the card that is open, and PhotoCraft's shortcuts go on working after a click on Roodini.
- **Ctrl+Alt+K** leads to the toolbar for people who work without a mouse (not on a Mac). There is always one white frame, and the arrows go where they point. **F1** opens the guide for the button that has it. After **Keep** the frame is on **Save a picture…**. While **Select** looks for something it leads to **Cancel**.
- After a search in **Select** the words are marked and the cursor stays with them while the pointer is on Roodini, so the next words replace them. They went to PhotoCraft as shortcuts.
- A key that is held down a moment too long counts once: one press of **Esc** closes one card, and never the job behind it.
- A press that comes while Roodini looks at the picture waits for that and is then carried out. Before, you read *Try again in a moment*.
- A hint gives way when something new shows in your photo.
- After a click on a tab or a panel of PhotoCraft the first click on the picture in **Select** picks again. It only woke **Pick** up.

**The start and the AI engine**

- The setup window comes up in front of the folder it was opened from, and stays there until you have pressed something. A small window, *One moment…*, comes at once.
- **Put it on white**, **The background**, **Point at it** and words to find no longer send you to **Manage models** while the setup is at work. They say when their part is here, wait for it and then go on by themselves.
- When you double-click a photo on PhotoCraft's start page, the second click no longer leaves a dot on it.
- **Skip** and the cross end the lessons. Whoever has kept a result in a photo of their own gets no second lesson. **What's new** comes by itself only to people who have used Roodini before.
- When the AI engine is off, the message has a button **Start it**.
- The setup says which part is ready and when the next one comes. Its percentage moves while the engine is unpacked, and does not run ahead after a restart.
- The first find says at once that it takes one to two minutes, and why. On a computer that others use too, the toolbar says when their jobs come first.
- Lists say what a method is good for first, then its name: *People and things (RORem)*. **+ More** says for which one your marking is too large, or the place not plain enough.
- The guide has new chapters on old photos and dust, on saving, on privacy, for companies, and on what PhotoCraft does itself. Its search finds words from their beginning. **Settings › Privacy and uninstalling** leads there.
- **What gets installed** begins with plain sentences. **Take the AI off** says how much room that makes, and that Roodini asks once more.

**Repaired**

- Another photo is never touched. When you clicked another tab while Roodini read a picture, it could close that other photo, with work that was not saved. Now Roodini closes only the helper tabs it has opened itself, every step goes into the photo it is meant for, and the tab you clicked is in front afterwards.
- On a Mac an update could stop with "The new version does not start on this computer", because macOS had ended the short trial of it. It is tried again now.
- A picture you save is finished when you close PhotoCraft at once, or press **Update now**.
- In photos of 12 megapixels or more the small picture of a result could say *Preview unavailable*, and **Compare** that there is no copy of the original, although there was one.
- A finished result was lost when the connection to another computer broke while it was fetched. Roodini asks for it again.
- On a Mac, Roodini notices a PhotoCraft that is open without it, as it does on Windows and Linux. It opened a second one.
- With a PhotoCraft older than 0.24, which has no Selection Brush, **Remove** says *Circle it with the lasso*. What needs a newer one says so in one plain sentence.
- A method that you had chosen in Edit could change by itself when a busy computer did not answer in time. A model could go from the list and come back.
- **Stop and use this one**, or a computer that stopped answering, could take a finished result along.

## [0.56.1] - 2026-12-30

An update comes back in the PhotoCraft you have open.

### 0.56.1

- **After an update** Roodini comes back in the PhotoCraft that is open, with your pictures. On a busy computer it did not see that one and opened a second, empty one beside it.
- If a new version closes twice by itself after **Update now**, you get back the version you had, without a click, and Roodini tells you.
- New since 0.55.1: a slider in **Select**, "**A click takes**", selects a part of a thing, such as a face or an arm.
- If PhotoCraft is open without Roodini, on Windows or Linux, Roodini asks you to close it and press **OK**. After that the toolbars did not come. Now they do.
- When PhotoCraft is open and does not answer, Roodini waits for it, and after a minute it says so. It no longer opens another one.
- On a Mac, quitting Roodini (**Cmd+Q**, or **Quit** at **PhotoCraft with Roodini** in the Dock) did nothing. Now it closes Roodini, and PhotoCraft stays open. Open **PhotoCraft with Roodini** again to have the toolbar back.
- On a busy computer Roodini no longer thinks that the AI engine is switched off while it runs.
- On Windows, in **Select**, things light up again after you have gone to another picture and straight back. Sometimes nothing did.

## [0.56.0] - 2026-12-29

Select can take a part of a thing, not only the whole thing.

### 0.56.0

- **A click takes** is a new slider in **Select**. At the left, a click takes the whole thing, as before. Each step to the right takes a smaller part: of a person the head, then the face, then an eye. What lights up under the pointer is what the click selects. No new model is needed.
- A box around a part, such as an arm or a wheel, now selects that part. It mostly said "Nothing found in that box".
- **Make exact** finds a part too when you have drawn roughly around one.
- After a click on something large, the line below says how to pick a part of it.
- Roodini works with PhotoCraft 0.25. That version lets no add-on put an entry into **Filter › Plug-ins**; **Ctrl+Alt+O** and Joey bring the toolbar back as before.

## [0.55.1] - 2026-12-27

Roodini updates itself from its own window. This release also brings the changes of 0.54.3 and 0.55.0, which were not published on their own.

### 0.55.1

- **Settings › Updates** shows whether there is a newer Roodini and what is new in it. **Update now** installs it in a few seconds, while PhotoCraft and your pictures stay open.
- Once a day Roodini looks for a new version and tells you once, unless you turn that off in **Settings › Updates**. If you tick **Install them when I close PhotoCraft, without asking**, it needs no click at all.
- Before anything is replaced, the new version is checked and tried on your computer. If it does not work there, or closes with an error at its first start, you have the version you had, and Roodini says why.
- From the next update on, **Settings › Help and shortcuts › Go back to the previous version** works on every computer: it brings back the version you had before. What stood in the toolbars' prompt boxes is there again after both.
- The browser page has the buttons and choices for this too, below its settings.
- Opening Roodini twice in a row no longer gives two of them on the same PhotoCraft.
- On a newly installed Windows, a download could wait without end for a certificate that Windows had not fetched yet. Roodini now asks Windows for the right one.

## [0.54.3] - 2026-12-26

Small repairs, most of them in Manage models and in the setup.

### 0.54.3

- **Download** in Manage models now also gets the add-on that a model needs in ComfyUI, for example the one for FLUX.1 Fill. The toolbars' list wanted **Install** first and **Download** after that.
- **Refresh** in Manage models finds model files that you have put into ComfyUI's folders yourself. Until now only the next start did. After **I already have ComfyUI**, your own models are in the lists at once.
- A model file of your own is shown with its own name. "my dog (1) [v2]" became "my dog []". Two files with the same name in different folders are both in the lists.
- On Windows you can use a model file of your own that lies in a subfolder, such as `checkpoints/older`. ComfyUI refused it. On Linux and macOS its name may have a backslash.
- When **Take it off** cannot delete a part because another program is using its file, the setup says so and keeps the part in its list. It used to say "not installed", although the part was still there.
- **Take it off** and **Take the AI off** never delete a model of your own that has the name and size of one of Roodini's parts. Files that a Roodini before 0.54.2 has downloaded are compared with the original first, which can take a few minutes.
- When the drive with your models is not connected, an uninstall deletes nothing and says so. It could end as if all had gone well, or leave a large helper file behind.
- The question before an uninstall counts models that are still waiting for their download. It could say that no other model needs a helper file, although one was on its way.
- If your ComfyUI also finds models in other folders (`extra_model_paths.yaml`), helper files such as clip_l stay when you uninstall a model, because a model in one of those folders may need them.
- The uninstaller also removes a Roodini whose files are damaged, for example after a power cut. With some of them it stopped and said "Could not remove Roodini". If the uninstaller itself is damaged, it says what to do.

## [0.54.2] - 2026-12-25

Uninstalling a model no longer takes files of yours along.

### 0.54.2

- Uninstalling a model leaves helper files alone that were in your ComfyUI before, such as clip_l, t5xxl or ae. They used to go with it, although other programs may need them.
- Before Manage models deletes a model, it names the files that go and those that stay, and says how large they are. The trash can is there for a half-finished download too.
- New since 0.51.2: with **Select** on Windows, what the pointer rests on lights up, and one click selects it. **Settings > Set up Roodini…** shows every part of the AI, and hints show with a picture what a control does.
- What Roodini has downloaded itself goes with its model, unless another model here may need it. Helper files that an older Roodini downloaded can stay, because Roodini cannot tell them from yours.
- **Take the AI off** and **Check everything** leave files of yours alone too, in the AI engine that Roodini has put on your computer. A clip_l of your own in there was deleted. Now it goes to the folder `kept` beside the engine, or gets the ending `.damaged`.
- The setup no longer offers to take off a model that was in your ComfyUI before Roodini. After a second try-out it did, and one click deleted the model without a question. If **Take it off** is missing at a part that an older version has downloaded, uninstall it in **Manage models**.
- An uninstall deletes the whole model or nothing. If another program uses one of the files, the list says which. Before, half of a model could stay behind, and nothing showed it.
- A model file that two linked folders lead to stands in the list once. It stood there twice, and whoever deleted one of the two deleted the only file.
- If you delete a model's large file yourself, a trash can stays under **Available** for the helper files that Roodini has downloaded with it since 0.54.2, up to 9 GB.
- You can uninstall a model that the AI engine has just used. Roodini stops the engine first, but never while it works. An uninstall that still waits can be stopped.
- You can delete a model file of your own whatever its name is. A space or a bracket in it used to stop that.
- Manage models says why a download cannot begin, for example when the drive is too full. Before, it only said that it could not update the model.
- If a file of your own has the name of a model's helper file, such as ae.safetensors, but is another one, the download says so at once. Before, the model never counted as installed, and nobody said why.
- When a helper file could not be downloaded, such as the one for RealVisXL, the model that needs it says why.
- An add-on that could not be installed completely no longer counts as installed. The list says why, and **Install** tries again, now on the browser page too.
- Where a folder inside ComfyUI's `models` folder is a link to another place, downloads go there too, and the free space is measured there. Roodini deletes there only what it has downloaded itself.
- A link of yours to a model file on a drive that is not connected stays. A download used to put its own file in its place. The list names the link, also when a whole folder leads to such a drive.
- After you choose another ComfyUI folder, the list no longer shows what went wrong in the old one.
- On the browser page a long folder name no longer runs out of its box.

## [0.54.1] - 2026-12-24

Two repairs of 0.54.0 worked in GIMP only. Now they work in PhotoCraft too.

### 0.54.1

- Manage models says under a model's name why its download stopped, for example because a file of your own has the same name. 0.54.0 left your file alone, but said nothing.
- Before Manage models deletes a model file of your own, it says that Roodini cannot get it back. 0.54.0 said that you could download it again.

## [0.54.0] - 2026-12-24

This release also brings the changes of 0.51.3, 0.52.0, 0.52.1 and 0.53.0, which were not published on their own.

### 0.54.0

- **Settings > Set up Roodini…** shows every part of the AI: get one, take one off, **Check everything**, repair the AI engine, or take the AI off this computer.
- Select is new since 0.51.2. On Windows what the pointer rests on lights up in the picture, and one click selects it.
- **Show me a removal**, on the same card, opens a sample picture and leads you through a removal, step by step.
- **Remove** is ready about half a second after you have selected something. It took about three.
- Removing a person near the edge of a picture, or in a large photo, no longer fails when Roodini's own engine makes two results.
- Closing PhotoCraft and opening Roodini again at once no longer opens PhotoCraft without Roodini.
- Roodini's bars can no longer stand still for good, and PhotoCraft with them once it was minimized or closed. That was rare, but only the Task Manager helped.
- Results that are finished while you draw, or work in another picture, wait. They used to pull you out of it, and a stroke or lasso under way was lost. The card says that they wait, and **Add results** brings them in at once.
- A picture you work in stays in front when you press **Keep** on the card of another one.
- A pick no longer takes the place of something you have selected yourself in the meantime, and it waits for a lasso you are drawing.
- Select finds people: a click on somebody in a crowd selects the person, not the backpack. A click on a wall or the ground no longer selects a square of it.
- What a click has found lights up from then on. Where nothing lights up, the line under **Pick** says that a click looks closer.
- A loop drawn round something counts as a box round it.
- After one of PhotoCraft's menus, one click on the picture brings **Pick** back.
- Looking through the results no longer uses up PhotoCraft's Undo steps.
- **Change this one** selects only what you have generated, no longer the whole photo.
- FIBO, picked by hand, puts something new in place when you ask for another object. An edit that changed nothing says so.
- With an edit model you pick yourself, no thin line of the old color or shape stays around the object. Where the selection follows an object, the edit now reaches past it by about 2% of its width on each side, as with Automatic. A box you drew stays exact.
- **+ More** with LaMa gives another picture, no longer the same one again.
- A wide Expand no longer has a line across a plain wall, and after **Keep** one clean layer is left of it.
- A changed word gets the room it needs, also when you do not write "the word".
- When the connection to another computer breaks, Roodini opens it again by itself. Results that were finished are kept, and **Try again** asks it at once.
- A computer that is off no longer holds up the others.
- A computer you added can be taken off the list again. A mistyped address is refused.
- If the settings file is ever damaged, Roodini uses the settings of your last start and says so.
- One download for Windows, two steps: open it, then the folder in it, and double-click **Install Roodini for PhotoCraft**. A window says what your computer can do and how much there is to load, and asks one question. After **Set it up** Roodini gets everything: PhotoCraft if it is missing or too old, the AI engine and the models that suit your computer. It brings its own Python.
- You can begin while it still loads. PhotoCraft opens after a few minutes with a sample picture, and a small card leads you through your first removal, which needs no AI. Later the card shows you how to take a person with a shadow out of the picture, and then asks for a photo of yours. **Show me** does a step for you, **Skip** leaves it out.
- The setup goes on by itself, at the same place, after a lost connection or a network that wants you to sign in. After a restart or a power cut it goes on as soon as you open **PhotoCraft with Roodini**. **Pause** stops it. If you close PhotoCraft too early, a small window goes on with the rest.
- The AI engine has to prove itself before the large models are loaded. When something is in the way, the card says what it is and has one button for it, such as a graphics driver that is too old. Until then small things are removed without the graphics card.
- Radeon and Arc cards get ComfyUI's own builds for them. Roodini is new there: it tries yours early and tells you if it does not work.
- A tool whose model is still on its way says how large it is and when it will be here. **Get it first** changes the order.
- As soon as its model is here, each tool is tried once on a small test picture, while you do nothing in PhotoCraft. "Ready" is said only for what has worked.
- With a ComfyUI of your own, another computer or a paid service, choose **Other ways** in the setup. Nothing that Roodini finds is used without asking you.
- The uninstaller asks once whether the AI engine and its models should go too.
- On Linux and macOS nothing that lies in the folder of a picture can run when you open the picture with Roodini. With KDE or Xfce, a Python file with a certain name could.
- Manage models no longer replaces a file of your own that has the name of a model it downloads: it says so and leaves the file alone. Before it deletes a model file of your own, it says that it cannot get it back.
- On Debian 12 the installer can unpack PhotoCraft.
- On macOS and Linux `install.sh` brings its own Python after a question when the system's lacks a part Roodini needs, or has a Pillow that is too old for Remove, as on Ubuntu 24.04. The setup's card is there too, for a ComfyUI you install yourself.
- On macOS and Linux the setup asks the disk your ComfyUI is on how much room there is, also when that is not the one with your own folder. It no longer offers a place for the AI engine that is made for Windows.
- `install.sh` installs the version it belongs to, whatever folder you start it in.
- On a Mac, two fingers on a trackpad scroll every card, the list of models and the setup.
- On Linux without the Noto Sans font, the toolbar no longer cuts off "This computer" and how far the setup is.
- The cards behind **Settings** have the new hints too: what each control does, why it is switched off, and **F1** for the guide.
- The guide has new pictures, and the setup takes two steps in it.

## [0.53.0] - 2026-12-23

### 0.53.0

- Select is new on Windows. What the pointer rests on lights up, and one click selects it. Drag a box around small things, or type what to select. Up to three picks wait while Roodini looks for one. While **Pick** is lit, PhotoCraft's own tool rests; Esc, **Pick** or any tool in PhotoCraft gives the picture back.
- Shift adds, Alt takes away and both together keep the overlap, as in PhotoCraft's own tools.
- "Make exact" turns a rough lasso or box into the exact object in it, also several at once. The wand on the Remove bar does the same.
- "Paint" switches on PhotoCraft's Selection Brush, also with nothing selected yet, and "Edges…" opens its Select and Mask. Your own tool comes back afterwards.
- A pick no longer waits for attached parts such as a leash. Roodini looks for them afterwards and offers "Add it".
- Remove, Edit, Expand and Generate can be pressed while Roodini still looks for an object. The run starts by itself once it is selected.
- After Keep and Discard the layer you worked on is chosen again, so PhotoCraft's Object Selection, Quick Selection and Magic Wand work on your photo. The results you kept on it count as part of it for the next job.
- Roodini says when new text or a colour layer lies under a kept result, where it does not show, and what to do.
- A hint is a small card now, often with a picture that shows how. F1 opens the guide at the right place. **Settings > Hints** has them with words only, or switches them off.
- The guide opens from this computer, also without internet: from F1, from the "?" in Settings and from Help and shortcuts.
- After a click on Roodini the keyboard goes back to PhotoCraft, so its shortcuts work at once (Windows).
- Esc stops a job right after you have started it. As soon as the pointer is on the picture again, the keyboard is PhotoCraft's (Windows).
- While PhotoCraft's Quick Mask is on, Roodini says so and offers "Leave Quick Mask".
- "Bring back" stays when you select something or press Grow. Only the next run ends it.
- On macOS and Linux Select keeps its card with the preview. "Select what is inside my selection" is more exact there, too.

## [0.52.1] - 2026-12-23

### 0.52.1

- Roodini finds PhotoCraft where its installer puts it for one person ("Only for me", its own suggestion) and in a folder of your choice. Before, whoever accepted the suggestion was told that PhotoCraft was missing.
- A model that needs a Hugging Face login downloads again after an update from a version that kept the key in the settings file. The download stopped with an error.

## [0.52.0] - 2026-12-23

### 0.52.0

- Words and clicks no longer mix in Select. The words in the box are for Enter and the green Select; a click, a box and "Select what is inside my selection" do not use them. After a click that found nothing you can type what to select and press Enter; before, the failed click was sent again.
- Subtract takes the whole object away. It left a faint rim, which a removal or an edit then worked on.
- Select says when the AI engine or its own model is missing, and offers the download with its size. Before, the light said "ready" and a click failed.
- "Make a selection" on the Remove bar opens Select, and Edit has the same button.
- With more than one picture open, Select's arrow and the toolbars use the picture in front.
- After a brush or a loose lasso, Remove finds the object's shadow and reflection much more often. This takes 2 to 4 seconds longer.
- The Selection Brush, Select Inverse, Quick Mask and other steps that only change the selection no longer count as a change of the picture while a job runs.
- The outline around selections comes back when PhotoCraft was closed while results were waiting. It stayed switched off for good. Where it is off for that or another reason, Roodini says so and offers "Show it".
- A hint goes away when you click, stays away until the pointer has left, and no longer covers the bar or card it is about. A control that is switched off says what it is for and why it is off.
- Discard after Expand can be undone: "Bring back" enlarges the canvas again and returns the results. It also opens a new picture from Generate again.
- Discard after Expand brings the old canvas back also when you clicked a layer or selected something in between. Before, the larger, empty canvas stayed.
- "+ More" keeps working after you have selected something else, and uses the first selection.
- "Compare" and "Hold for original" work when other layers lie above the one you edit. They show the picture without those layers and say so.
- Cancel during a large Expand on Roodini's own engine takes the canvas back to its old size.
- The Remove bar says how many results will come.
- The installers find every Python from 3.10 on, also 3.14 and later, one installed for all users and one from Python's install manager, and add Pillow by themselves. No more Command Prompt.
- "How to install" on the setup card opens Roodini's own guide instead of the one of the older OpenFill.
- "Check" in Settings > Computer turns the light green again when the engine answers.
- RORem is listed as "people and objects", which it removes best.
- The guide is new. It starts with how Roodini works, in four pictures, then setup, a first removal, a first edit and a first picture, and explains every tool with numbered screenshots. The model files for a ComfyUI of your own and the inner workings have pages of their own.

## [0.51.3] - 2026-12-22

### 0.51.3

- Magnific's Nano Banana 3, Seedream 5.5 and Mystic 2.5 can deliver their pictures. Magnific keeps them at an address Roodini did not allow, so a run was paid for and ended with no picture.
- Seedream 5.5 on Magnific squeezes a picture into a set shape when it changes the whole picture. Roodini stretches the result back, so it lines up with your picture. Before, it cut off the edges.
- GPT Image is asked for an opaque result when it changes the whole picture, and in every edit on fal.ai. It could leave parts transparent, so the old picture showed through.
- OpenRouter: FLUX 3.1 can edit inside a selection. Nano Banana 3 and FLUX 3 Klein are now switched on for Generate and Edit, unless you already chose your own list.
- The newest models on fal.ai, Runware, OpenAI, OpenRouter and Magnific were checked with real requests. Most no longer say "Not checked live yet", and several prices are more exact.

## [0.51.2] - 2026-12-21

### 0.51.2

- When a paid whole-picture edit by Automatic fails, Roodini says what the service answered. Before, it said Automatic would run on your computer, and then that no paid service changes the whole picture.

## [0.51.1] - 2026-12-21

### 0.51.1

- Automatic changes the whole picture when a text adviser (Anthropic or OpenRouter) is switched on. In 0.51.0 the adviser refused such edits, so Automatic stopped with "Automatic has no paid service that changes the whole picture" even with working keys.

## [0.51.0] - 2026-12-21

This release collects the following changes since 0.43.1.

### 0.51.0

- The newest image models on Runware, Banana API, fal.ai, OpenRouter and Magnific, such as FLUX 3.1, FLUX 3 Klein, Nano Banana 3, GPT Image 2.6, Seedream 5.5 and Magnific One. Each is offered for the tools it can do: Generate, Edit, Remove and Expand.
- Each service has a short list of its best models switched on in the menus: the best one and, where it costs much less, a fast one. The others are in Settings > Cloud services, in the service's list of models, switched off until you turn them on. Models you chose or took out before stay as you left them.
- Cloud models can use reference pictures in Generate and Edit, up to the number each model takes. They are sent only when you allow sending the image and mask.
- Edit with nothing selected changes the whole picture by your instruction with a cloud model that can, and Automatic sends such edits only to those models.
- Banana API works now. In 0.50.0 every request failed, because its front end refused Roodini's connection and the finished picture came from a host Roodini did not allow.
- Runware edits draw properly inside the selection: they now redraw it fully instead of leaving the old picture showing through.
- Magnific's finished pictures are fetched again: Magnific now keeps them at a new address, which Roodini did not allow, so a run could end with no picture.

### 0.50.0

- Two more cloud services in Settings > Cloud services: Runware and Banana API. Add a key to use them; both are paid services, and Roodini says what each run cost.
- Runware makes new pictures, edits inside your selection, removes objects with FLUX Erase and expands the picture. It gets your picture and selection only when you allow sending them.
- Banana API makes new pictures from your words with Nano Banana 3. It is used for Generate only and never gets your picture.
- Each service's problems are said in their own words: a wrong key, no credit, a refused prompt or picture, or a busy service.

### 0.49.0

- OpenFill's Baby (OpenFill for PhotoCraft) is now called Roodini for PhotoCraft, and your settings, cloud keys, saved computers, models, prompt history and ratings carry over. The first start copies them from the old folders and leaves those as they were, so 0.48.0 still finds them.
- Roodini's toolbars, cards, Help and messages say Roodini, and the shortcut is now PhotoCraft with Roodini. Joey and Ctrl+Alt+O stay as they were.
- PhotoCraft's Filter > Plug-ins entry is now called Roodini, and the layers OpenFill added to your pictures stay as they were.
- Install Roodini for PhotoCraft.cmd and sh install.sh install into Roodini's own folder and replace the shortcuts, menu entries and commands OpenFill made; OpenFill's copy stays where it was. A ComfyUI that OpenFill downloaded keeps working where it is.
- Roodini builds on OpenFill by Beckett Harriman, as before.

### 0.48.0

- Expand has its own button on the toolbar, right after Edit. The Edit card still links to it.
- Settings > Help and shortcuts lists what each tool does, the shortcuts and where results go, with the version and Go back to the previous version. After an update, a short card says what is new.
- The same thing has one name everywhere: computer, model, result. Model lists say what each model is good for, such as FLUX 3 · medium and large objects, and the codes and the computer's name moved into the details. The computer menu groups computers under This computer and In your network.
- On a computer without an AI engine, the Set up OpenFill card opens by itself. It explains that the engine is free and runs on this computer, and offers it with one button. Once the engine is there, it suggests two free models that suit the computer, with one button for both. A small window says OpenFill is starting as soon as you open it.
- OpenFill's own AI engine is now ComfyUI 0.45, which can run Select. Select's model is in Manage models and on the setup card, in a smaller size for cards under 8 GB and a more exact one for 8 GB or more. An older ComfyUI says how to update it.
- Settings that a job does not use are greyed out with one line that says why, such as Automatic uses its own settings. A fixed seed, Avoid text or Change amount shows on the card as Set for every run, with Reset.
- The Computer bar says no model yet or not running instead of ready when nothing can run, with what to do. Expand says when no model is installed.
- Results made without AI are called Patch without AI and Colour without AI.
- The README starts with a page for newcomers: your first removal, your first edit and your first picture.

### 0.47.0

- OpenFill is one bar. The five tools sit on top, the chosen tool's work sits below them, and the computer is on the right. The bar stays inside the picture area that PhotoCraft reports. It steps aside while a PhotoCraft dialog is open and moves to the other side when results need the room. The file-name bar and the Undo bar are gone, because PhotoCraft has both. Show or hide the selection outline from the toolbar's right-click menu.
- On a screen scaled to 125% or 150%, OpenFill's letters are as sharp as PhotoCraft's. Settings > Interface size makes the toolbars, cards and text larger or smaller. A new size is used the next time OpenFill starts.
- While Select's arrow is on, click or drag a box on the picture itself, at your zoom. A miss says where the click landed and keeps the picker open. Select what is inside my selection turns a rough marquee or lasso into the exact object. Brush on the picture refines the selection with PhotoCraft's Selection Brush.
- Generate's results use the same results card as Edit and Remove. Change this one keeps a picture and opens Edit with the whole picture selected. When something is selected, the Generate card says This fills only the selection and offers Whole picture.
- The prompt box shows three lines and grows to eight. Enter runs and Shift+Enter starts a new line. It has Undo and a right-click menu with Cut, Copy and Paste. While a job runs, you can write the next prompt.
- Results you used to keep are shown first, with a line that says why. Expand makes one Wide and one Close result where the computer offers both, and + More works there too.
- Discarded results can be brought back until you run again. While Automatic is still working, Stop and use this one keeps the results it has finished. Discard moved to the left, away from + More.
- The size label on the picture is gone. The Remove, Edit and Expand bars say Selected: 4.6% of the picture instead. Pin this card moved to the right-click menu, and stars and notes on results appear only with Settings > Rate results.
- A large edit no longer keeps its pictures in memory afterwards. Undo and Redo of + More bring back the right results, and old notices go away when they no longer apply.

### 0.46.1

- OpenFill says what happened in plain words and leaves it there. Each tool's card has a line for its last run: what was done, what was not, and why. A failed removal says so in a panel above the Remove bar, which stays usable, and the message comes back when you return to the tool until you close it or run again.
- With "Include shadows and reflections" ticked on a computer that cannot run Select, the card says no shadow was looked for.
- While results wait, the results card moves off the changed spot, also when you pinned it there, and the selection outline is hidden so you see the change uncovered. Your pin stays saved, and a card you drag stays where you drop it.
- Compare and the highlighted thumbnail follow the result you can see. Generate's Recent row shows the pictures you just made in their own shape.

### 0.46.0

- In a picture with several layers, Edit, Remove, Expand and Generate work on the layer you chose and the layers under it, and put the result directly above it. Text, logos and other layers above stay on top and uncovered. Choose Whole picture to work as before. A clipped layer's result is clipped too.
- Discard is one step in PhotoCraft's History, so Ctrl+Z brings the results back. Undo after results arrive closes the card, and Redo brings it back. OpenFill no longer mixes up two open pictures with the same name.
- Finished results are never thrown away without your word. Cancel and Esc keep them, OpenFill waits while a PhotoCraft dialog is open, asks before adding results to a picture that changed, and offers Open as new picture when the picture was closed or resized.
- The engine strip says whether each computer is connecting, ready or not answering. A computer that stops answering during a job opens a card that says so and connects again by itself; Stop waiting ends the wait. Cancel stops only your own job on a shared computer.
- Edit, Expand and Generate say before a run when the result will come out soft, and soft results show their figure, such as Qwen · 58%. Deep Expands are drawn in more parts, so they stay sharp.
- OpenFill cleans up after itself. What it sends goes to ComfyUI's temporary folder, and results you discard are deleted from a ComfyUI on this computer. The Computer card shows what earlier versions left behind on this computer and can delete it. Clear history forgets saved prompts, with Undo.
- When the model cannot use your references, Run reads Run without references, and Enter does not run without them. + More after an Automatic removal lets you pick the method for one more repair.
- A failed Select pick stays on the Refine card, Expand follows the Edit computer, and OpenFill's PhotoCraft menu appears even after PhotoCraft's first-start dialog.

### 0.45.0

- Keep keeps the result you can see, including one you showed with PhotoCraft's eye icon. With more than one result showing, Keep deletes nothing and asks you to hide the others. The button names the result, such as Keep only 2.
- New results go above an open folder at the top of the Layers panel instead of inside it.
- Automatic stays on your computers unless you tick Let Automatic use paid services under Cloud services. Before a run, Generate, Edit, Expand and Remove say which paid service may be used and what it receives. Result titles and notices name the paid service, and Cancel says when a request had already gone out.
- Clicking a layer, a tool or a Recent picture keeps your work. Typed Expand margins, Refine mask strokes and unsent prompts stay, separately for each open file. A click on a Recent picture only shows it; Shift-click reuses its prompt.
- A click that slips a few pixels still presses the button, a double-click no longer cancels a run, and Esc in a text box no longer hides OpenFill. Right-click a toolbar or card to reset its position. Greyed buttons still drag their toolbar.
- Text boxes show grey examples that fit the card. Opening a tool puts the cursor at the end of its prompt, and a greyed button says why it is off.
- Very wide or tall selections get a picture cropped to fit instead of squashed, so round things stay round, at no more than about twice the pixels. The Generate card says so beforehand.
- OpenFill attaches to PhotoCraft's main window even when PhotoCraft first shows a small one.
- Number fields such as Custom Grow and the Expand margins select their value on a click, so typing or pasting replaces it.
- 16-bit pictures keep soft selection edges, and 16-bit grey references stay grey. Indexed, Bitmap and Multichannel pictures are refused at once with the menu command that converts them. CMYK and Lab pictures get a notice that the result is made in RGB.
- OpenFill's helper pictures reuse a few fixed names, so they no longer fill PhotoCraft's Recent Files. Clicking your own picture while OpenFill opens a helper no longer lets the helper's work land on it, and a lost connection no longer copies results in twice.

### 0.44.3

- Choose a model, removal method, Grow amount, view action or computer directly from a native dropdown. Esc and outside clicks dismiss the menu. The current choice is marked.
- Changing models in Advanced or References keeps the inspector and its draft fields open. Model details, exact pixel entry and computer configuration remain available as explicit menu items.

### 0.44.2

- Use **Per mode for all** in Manage models to switch the installed models on the current engine in one click. Search and tool filters do not limit the switch.
- Switching the list back to Global remembers each model’s tool choices. Individual changes take precedence. Cloud models keep their separate controls.

### 0.44.1

- Drag either bottom corner of Manage models. The panel remembers its size with the other layout preferences.
- Scroll local and cloud lists while the filters stay in place. Wide windows show more columns and keep the current model in view.
- Reuse unchanged rows during search and selection. In the browser, drag the bottom edge of the cloud list to change its height.

### 0.44.0

- Browse cloud models by provider in Manage models. Search the catalog, add models for specific tools and change them in the Added view. The cloud list starts empty.
- Pick a specific provider and model for Generate, Edit, Remove or Expand. OpenFill checks permissions and stops if that model cannot run.
- Refresh OpenRouter’s public image catalog without a key. Keep the saved list available offline and flag models that have left the catalog.

## [0.43.1] - 2026-12-16

This release collects the following changes since 0.29.0.

### 0.43.1

- Switch variations faster by checking each layer change in the same PhotoCraft frame where possible. Retry a stale inspection without repeating the layer command.
- In Automatic Remove, compare brightness and local contrast across a broad repair and its edges. Favor a better match on washed-out surfaces and recover missing contrast after very large removals.
- Reduce double feathering at the outside of large Automatic replacements while keeping the same mask footprint before feathering.
- Show a neutral indicator for Select with a hint for checking the connection. Opening Select alone no longer displays a warning color.

### 0.43.0

- Switch generated pictures and Edit or Remove variations with fewer trips to PhotoCraft. Check the visible layers before hiding the previous result and protect undo when the document changes.
- Compare independent Automatic repairs for signs of a new object. Skip a suspect extra when two choices remain, or show it last when needed for the requested count.

### 0.42.9

- Keep the Recent buttons in place during a layer switch. A second click no longer recalls the previous prompt while PhotoCraft reports the new active layer.

### 0.42.8 (test build)

- Switch between pictures in a new Generate document by clicking its Recent thumbnails. Shift-click to recall the prompt. The shortcuts fall back to prompt recall when the document changes.
- Show progress as each picture moves into PhotoCraft and explain how many candidates Automatic Edit compares.
- Give long method names and History entries more room, and keep all five thumbnails accessible on smaller panels.
- Hover over a clipped prompt to read it in full. Compare shows the original as soon as it is ready and labels each side while it loads.

### 0.42.7

- Keep the Generate and Edit panels in place when the pointer moves over a variation number.
- Show one result for LaMa and MAT edits. Remember the previous count for other methods and clarify how Automatic compares results.
- Continue fixed seeds when adding more edits. A fresh run still starts from the seed in Advanced.

### 0.42.6

- Clean up narrow gaps between overlapping straps in Automatic Select while preserving contrasting details.
- Reconstruct straight diagonal joints and pinstripes in Automatic Remove when the surroundings match the pattern exactly.
- Place Remove and its selection label closer to the footer by default. Keep manually pinned positions.
- Keep the Windows controls and Ctrl+Alt+O available while PhotoCraft initializes its menu. Retry sooner after the previous app releases the shortcut.

### 0.42.5

- Measure selection coverage from mask opacity, including feathered edges. A selection with only bounding dimensions shows Measure until its mask is read.
- Catch brief Ctrl+Alt+O presses on Windows while the editor or companion is active. Leave AltGr text layouts and conflicting shortcuts alone.
- Route Control+Option+O through the macOS event dispatcher, retry temporary registration failures and verify the editor on attachment.
- Keep hidden variation counts out of Expand and Remove. Preserve numeric cursors, selection queries and pending selection previews on resize.

### 0.42.4

- Choose one to five variations directly in Generate and Edit. The current count stays highlighted.
- Keep prompt focus, cursor and selection through compact layout changes. Keep unfinished Expand margins on the correct sides.
- Follow the PhotoCraft window OpenFill launched on Windows when multiple editors are open.
- Keep the Joey icon accessible by keyboard on macOS when the toolbar is hidden.
- Accept Control + Option + O on macOS from the floating panel when the native shortcut misses it. Suppress duplicate toggles.

### 0.42.3

- Protect unfinished mask strokes, grow and feather adjustments when switching tools or opening a panel. Escape undoes the last stroke. Apply or reset the mask to continue.
- Keep a mask open while it is being applied. A failed apply leaves your edits available for another attempt.
- Explain when a running operation or pending results prevent opening a panel. Keep Compare visible until the review is complete.

### 0.42.2

- Bring the floating toolbar forward, switch tools, open settings or add a server from the Mac OpenFill menu. Choosing Remove keeps the final action under your control.
- Improve contrast on Mac buttons. In Computer, Return opens Add server and Escape cancels the form even when focus has moved to another control.

### 0.42.1

- Save a named server in Computer settings without changing the active assignment. Open those settings directly from connection recovery. With per-tool assignments, Check identifies its target.
- Fit Expand, Select, Refine and references into smaller workspaces on macOS. Results keeps a stable width when paging through five choices.
- Control+Option+O can toggle the Mac controls while the PhotoCraft instance started by OpenFill has focus. The shortcut is released when you switch away from both apps.

### 0.42.0

- Automatic checks for halos on plain surfaces and lost texture in removals. It also checks the edge of replacements and guards against color shifts when recovering detail. These checks reuse the existing candidates.
- Two-color edits can cover more of the image when the two regions are distinct.
- Canvas keeps advanced settings when you switch tools or start a job. An invalid seed stays visible for correction. In Refine, Escape backs out of changes one step at a time. Only cards that support pinning show a pin.

### 0.41.0

- Canvas is the only desktop view. Joey, the OpenFill name, Ctrl+Alt+O and the computer toolbar close button hide the controls. Restore them with Joey or the shortcut. A finished job no longer opens the previous interface.
- Added movable settings cards for generation and local engine setup. A small editor now shows Joey and restores Canvas when room returns.

### 0.40.0

- Choose from 21 aspect ratios and enter a decimal megapixel target for a new image. Generate previews the supported pixel dimensions. Automatic checks the final local model, including when references change the choice.
- Fixed the Windows dropdown that could lose the variation count. Generate now reports the returned picture count and where to find the extra layers.

### 0.39.1

- Click Joey or press Ctrl+Alt+O to hide or restore OpenFill. Canvas retains open cards and draft text while hidden. The classic panel remains available through Settings or the OpenFill name.

### 0.39.0

- Generate uses ordered reference images on supported ComfyUI models. The list stays separate from Edit. Automatic checks the model’s capacity before choosing it.
- Manage models now offers global and per-mode visibility. Generate, Edit and Remove use the same saved choices across Canvas, the classic panel, the browser and Automatic.

### 0.38.0

- Automatic Remove checks for a color shift in the repaired surface and its inner edge. It looks for agreement from two other repairs and requires comparable texture before switching. A thin subject can retain its original shape classification even when the shadow makes the repair area larger.
- Automatic Edit can promote a better match for a tight replacement or a material change. It checks color coverage and edge movement on eligible local edits and uses the original brightness of the target color as a guide for swaps.
- These comparisons use results already generated for this request. Manual model choices stay available.

### 0.37.0 trial

- Work from movable Canvas bars for Generate, Select, Edit, Expand and Remove. Click Joey for the classic panel.
- Refine masks and preview exact expansion margins in image coordinates. Choose a new image or a new layer for Generate.
- Review variations, compare to the original and save local ratings and notes. Open settings for computers, cloud opt-in, models and toolbar placement.

### 0.36.0 trial

- The Windows Canvas bar floats over PhotoCraft. Each of the six groups can be dragged and remembers its position. Right-click a group to reset it or Shift + right-click to reset all six.
- Use the selection brush to add or subtract, click Grow to apply the chosen amount, and use the mint Remove button to run. The top controls open the full panel. Right-click Joey there to change layouts.

### 0.35.1 trial

- The panel, dialogs, browser tab and dedicated OpenFill launchers use the mint Joey icon. The standalone PhotoCraft shortcut keeps its existing icon.

### 0.35.0 trial

- Engine now includes an optional Cloud services switch and separate image-upload permission. Both start off. Automatic can use configured fal.ai, OpenRouter, OpenAI, Anthropic and Magnific accounts for eligible jobs.
- Masked results use the existing PhotoCraft document checks. Manual models and Select stay on the configured engines. Keys can come from environment variables or user-protected storage on Windows.

### 0.34.0 trial

- Automatic Edit can recolor a selected black object or swap two colors in one instruction. It can preview the local result while the other models run. For two colors it checks whether the rendered result put each color in the right place.
- When shadow and reflection removal is enabled, Automatic can follow a confirmed shadow onto an adjacent surface and take a small bright reflection beneath a glossy object.
- On broad removals, Automatic can prefer a repair that preserves a distinct wall and floor boundary when two others have lost it.
- Manual choices and the installed application are unchanged.

### 0.33.0 trial

- Automatic Generate favours the lettering model for a mixed-case accented name on a jar or bottle and recognises requests such as “vertical gold type”. Grouped signs and screen lettering keep their previous treatment.
- In Automatic Edit, a handful of partially transparent pixels in an otherwise opaque photo no longer veto a clear comparison of changes outside the selection. Actual transparency and custom model choices keep the earlier behavior.
- Group selection can clear a false patch of background inside a handle when the surrounding object forms a clear opening.
- With shadow and reflection detection on, Automatic Remove can follow a faint bright reflection when two masks agree beneath the same subject. The smaller margin helps retain shoreline detail.
- Automatic Remove checks the exposed image for repeated patterns to extend across large objects. The local preview can arrive while other methods finish. The optional shadow check can follow a fading contact shadow and now screens the extra area for nearby edges.

### 0.32.0 trial

- Automatic Remove can reconstruct a large object’s background from clear rows and columns. It checks the prediction against the visible image at two scales. A close match puts Local first and supplies an early preview while the model alternatives finish.
- With shadow and reflection enabled, Automatic can extend the repair under an object if both sides show the same surface and the dark area touches the object. A separate object across a gap stays outside this check. Soft selections around sparse structures and small repairs with dark marks have separate ranking checks.
- Select understands inclusive ranges, endpoints and immediate neighbours in groups. Automatic Edit gives more weight to a detailed first replacement when size alone would favour another model. Automatic Generate distinguishes short labels on objects from arranged titles and grouped lettering.
- Manual model choices, the panel and the icon are unchanged.

### 0.31.0 trial

- Use the contents of quoted lettering, layout instructions and photo context to choose a generator. Keep explicit requests for named models intact.
- Select by rank or exclusion, and reuse the same set of objects for follow-up requests. Fall back to the literal wording for ambiguous arrangements.
- Compare small previews of replacement edits for damage outside the subject or excess detail. Keep all the rendered alternatives.
- Consider Ideogram for smaller objects on moderately textured surfaces. Check for a faint outline on a smooth backdrop when the other two repairs agree closely.

### Automatic choices and speed

- Add an opt-in Automatic generator for engines offering both plain Ideogram and another general model. Prefer Klein for one short quoted phrase, Ideogram for longer copy and layouts. Keep manual model choices and Magic Prompt explicit.
- Honour late cancellation before opening a newly generated document. Release completed image buffers when their results are no longer needed. A retained layer keeps its own document address for later callbacks.
- Reuse matching selections and answer simple positional requests, including small counted groups. Protect a named garment or literal inscription from extra attached objects.
- Distinguish appearance changes from replacements and additions. Give single-line text replacements room between the selected letters. Offer a local colour or block-letter alternative for suitable edits.
- Rank accepted repairs using mask shape and nearby texture. Drop a leftover grey guide even when it also fails the object-removal check.
- When the first repair looks markedly different from two others that agree, show the better-supported alternative first. Keep every accepted option. Reuse the small images from the existing removal checks.
- For tiny selections, try LaMa beside RORem when both are available. Keep a second RORem seed in reserve. Explicit requests for more variations keep the original allocation.
- Group compatible edit passes and reuse identical inputs within a job. Show an early completed candidate in the existing preview. Clear it on cancellation or failure and release abandoned pixel buffers.
- Record optional time to first candidate, time to all candidates, and the position of a kept variation in the local choice logs. No prompt text or image data is added to these records.

Ideogram 4.6 Dev joins Generate and Remove, Generate gets a server of its own under Multi-engine, and an edit of empty canvas beside the picture is now an outpaint. The ratings named here come from independent AI raters who saw the results shuffled together without knowing which method made which.

### Generate

- **Ideogram 4.6 Dev is a model choice in Generate**, for lettering, logos, posters and layouts. In tests it printed the requested words in 14 of 14 pictures and kept closest to the hex colours a description named. Each of its two versions is listed by itself where the server has its file: **INT8** (9.6 GB, for cards from 24 GB) and **BF16** (full precision, 18.6 GB, for cards with 48 GB or more). They draw the same picture; BF16 has slightly cleaner fine detail and, depending on the card, takes the same time or about twice as long. Each is listed again as **Magic prompt** where the server has that LoRA: the description is first rewritten into the long caption the model was trained on, which gives fuller layouts, takes 15 s or more longer and adds things that were not asked for. It draws at 1 to 4 megapixels in 12 steps and takes no negative prompt. A server needs ComfyUI 0.48.0 or newer to be offered it. Its licence allows commercial use only under US$1M annual revenue. The README lists its files.
- **Generate has its own server under Multi-engine.** The Engine section's Multi-engine choices now start with Generate, beside Select, Edit and Remove, in the OpenFill panel and the browser view. Generate lists the models of the server chosen for it and runs there. Assignments saved before this keep Generate on Edit's server until you change it; Create, in Edit, still follows Edit.

### Remove

- **Ideogram 4.6 Dev is a removal method, and Automatic shows its repair as a third from 1% of the picture.** On a server that has it, Automatic tries it after the first method rated for the selection's size and shows its repair beside the usual two (FLUX 3, Ideogram, RORem on a server with all three). Under 1% nothing changes. It was tested on 129 removals and rated by a blind panel of AI raters: with FLUX 3's and RORem's repairs it gave a good one on 15 of 27 pictures kept back for the test, against 8 for those two alone. It is added rather than put in another method's place. It is also in Remove's **Method** list; the Magic prompt entries stay in Generate.
- **A repair that kept the selection's grey is dropped.** The model is shown the selection as flat grey and asked for the background; on 4 of the 129 test removals it left the grey in the picture, which the check for an object left in place does not see. Automatic now finds such a repair (15% or more of the selection still flat mid grey, where the surroundings are not that grey themselves), does not show it, says "Ideogram left the selection grey" and goes on to the next method. The check found those four and none of the other 125.
- The removal runs at up to 4 megapixels in 12 steps, and Automatic uses the smaller INT8 model where a server has both: full precision made the same pictures in one and a half times the time or more. A server is offered the method only where its ComfyUI has the nodes the removal graph uses.
- On a server that has Ideogram and none of the rated methods for the selection's size, Automatic's usual stand-in (MiniMax H3 Image, or the method the surroundings suggest) makes the repair and Ideogram's is shown beside it; one that kept the grey is dropped and the other stays.
- The advice under **Kind of removal** says from which size Ideogram's repair is added.

### Edit

- **An edit of empty canvas is an outpaint.** Grow the canvas (Crop or Canvas Size), select the new empty area along a side and run Edit: the picture is carried on into it. Before, this ran as any other edit: Automatic showed its three edits, two of which (Qwen, FIBO Preserve) returned the band as empty as it was, and the third was drawn at about half the picture's resolution, because a thin band's crop was most of the canvas, with a pale line along the old edge.
- **As many results as Variations says, at the picture's own resolution.** FIBO Edit draws them (FLUX 3 Klein on a server without FIBO). Each band is painted with the picture beside it at 0.9 of the picture's resolution or better, measured by the size the model really draws at, and a long band in parts that each carry on from the one before. A band deeper than about 1400 px is painted in one piece below that, and the panel says at what share. The new area reaches a little into the picture and fades in there, and its tone is matched across the old edge. Bands on several sides are painted one after another, corners last; a canvas grown with a Background layer and one grown without both work.
- **FIBO's results alternate between a wide and a close view of the picture**, and each label starts with its view ("Wide · FIBO Turbo", "Close · FIBO Turbo"); two variations give one of each. With more of the picture in view the new area keeps its style and layout better, but the model then works below the picture's resolution, so a wide result is drawn as a draft and redrawn part by part at full resolution; it may show something from the picture a second time. A close result sees only what is beside the band. A draft that left the band empty is dropped for a close result. On a picture of about a megapixel both views are the same crop, so each result is drawn once and no view is named.
- Words that say what the new area shows are passed on and steer it; words that only ask for the outpaint add nothing, and the panel then says that describing the area steers it. Any other model, a removal, an edit with reference images and a selection that is not empty canvas run as before.
- An area counts as empty canvas by what its pixels show: one flat colour, or nothing, along at least half of a side and out to the canvas's edge. A picture's own perfectly flat margin is treated the same. A corner is painted with the side beside it, and the panel says when a selected corner was left.
- In a trial on eleven pictures, compared by eye and not rated, the wide view was the better on three (an abstract illustration, a forest lake, a church front), the close view on two (a comic and a render, where the wide view repeated a speech bubble and a cup), and six came out alike.

## [0.29.0] - 2026-12-09

This release adds Generate, a mode that makes a picture from a description alone, and stops PhotoCraft's save notices from appearing while you work on layers with Select open.

### Generate

- **Generate makes a picture from a description alone.** It is a new mode at the left of the mode row, before Select, and it takes nothing from the document. With an image open, the picture becomes a new layer the size of the canvas. With a selection, it is made for the selection and the selection becomes the layer's mask, soft edges included. With no image open, it becomes a new image of the size you pick (Square, Landscape or Portrait). A layer goes in as one step, so one Undo takes it back. Several variations all go in as layers with the first one showing; there is no picker as in Edit. A layer moved, a selection drawn or another change to the document while the picture is being made stops the result.
- **Generate uses the models Edit already has**, asked without a picture. On an existing ComfyUI server these are FLUX 3 Klein, Qwen Image 2.1 (full and Lightning), MiniMax H3 Image and FIBO 2.0 (Dev and Edit Turbo), plus MOSS Image (SFT where the server has it), which is new and only generates. Each follows its published text-to-image workflow. A build that registers verified SDXL checkpoints for a server offers the 4-channel ones too; the public registry starts empty. On the managed engine it lists the installed SD 1.5 and SDXL models that Create uses. Generate runs on the server chosen for Edit, starts on FLUX 3 Klein where the server has it, and remembers the model you pick, apart from Edit's.
- **A server's model draws at the size it was made for**, in the layer's proportions: about 1 megapixel for FIBO and MOSS Image, 1 to 1.8 for Qwen, 1 to 4 for FLUX 3, and always about 4 for H3. A layer of such a size is drawn as it is; any other is fitted to the layer afterwards, so a very large canvas gets a softer picture. On the managed engine a model draws at the sizes Create uses. In Generate a model's tooltip says what it does from a description, not how it edits.
- On a test server with a 32 GB graphics card, one 1024 px picture took 5 to 9 seconds with FIBO Edit Turbo, 6 with Qwen Lightning, 8 with FLUX 3, 13 with FIBO Dev, 17 with Qwen, 21 with H3 (at 2048 px) and 24 with MOSS Image, each as the first picture with that model in a session; the first use after the server starts takes longer. Two variations for a 4000 x 3000 canvas took 11 to 39 seconds.

### The panel

- **The square beside the document's name is gone.** It looked like a checkbox. The line shows an icon only with a note (a warning, an error, a tick).
- **Deleting or moving layers with Select open no longer brings up PhotoCraft's "Saved ... with 1 warning" notices.** Select's preview saved the document as a flat picture after every change, and PhotoCraft posts that notice when it flattens layers. The preview of a layered document is now read through a merged copy, which posts nothing, and only while you are at the OpenFill panel (the pointer over it, or typing in it) or after a click on **Show selection overlay**. Until then the last preview stays, and for a document not shown yet a line asks you to move the pointer there. More results after an Edit reads the canvas the same quiet way, and clicking another layer no longer reads the canvas at all. On Linux in a Wayland session the pointer cannot be followed once it leaves the panel, so there the preview is read while the panel has the keyboard, and the line asks for a click in the panel instead.
- **The copy is checked to be the right document's.** PhotoCraft copies whichever document is in front, and the copy is in front for a moment while it is read, which is why nothing is read while you work in PhotoCraft. The copy is checked by its size, and by some of its pixels when another open document has the same size. If you click another document's tab while the preview is read, the copy is closed, no picture is kept and you stay on that tab. A click in the instant before the copy is made is put back on the document in two cases: onto a document of the same size, and onto one of several documents that share another size. Two documents of one size that look the same at every checked point (two nearly empty canvases, two versions of one picture) cannot be told apart. With several documents of one size open, the preview takes about a fifth of a second longer, up to half a second for a plain picture.

## [0.28.0] - 2026-12-03

This release makes Qwen's removals work far more often and protects an edit from a document that changed while it ran. The star ratings come from independent AI raters, who saw the results shuffled together without knowing which method made which, two raters per result and a third where they differed by two stars or more; they are not ratings by users. A new set of 24 scenes that nothing was tuned on was made for before-and-after checks.

### Remove

- **Qwen removes the object far more often.** Qwen gets the picture and a guide. The guide tinted the object red, and Qwen often left it in place. It now shows the object's place filled from its surroundings, with a red outline just outside the selection, and the red never reaches the result. On the 33 removals of the new scenes, Qwen left the object in place on 8 instead of 22; a faint ghost can remain. On 48 earlier test removals, the new guide was better on 17 and worse on 1 (2.8 stars against 2.0); of the 30 Qwen had failed, 8 results are now good (none before), and good results stayed as good. Qwen is Automatic Remove's third method and can be picked under **Method**.
- **Automatic Remove works on engines with only some of the rated methods.** With FLUX 3 and Qwen, say, a selection of 1% or more gets FLUX 3 and Qwen and a smaller one Qwen's one repair, plus Local's on plain surroundings; the advice under **Kind of removal** says what each size gets. Where no rated method is installed and shown for the selection's size, the older advice's method runs (H3 if the engine shows it), with a notice. Engines with every method are unchanged.

### Edit and the document

- **A first Edit is stopped when its document changes while it generates**, as removals and added results already were: a layer moved, a selection drawn, an Undo followed by another step, or another document brought to the front stops the result before it goes in. Automatic jobs check between their steps, so steps after a change no longer run for nothing, and a Cancel pressed while a finished job checks its document is honoured. Text to Image into a layer is checked too; Expand still is not (it changes its own canvas round by round).
- **Picking Filter > Plug-ins > OpenFill to bring the panel forward is not a change.** The step the entry leaves is taken out again, which moved the document's revision; a job, Keep, Discard and More now allow for that, also after a tab before the document is closed. Before, such a pick dropped a removal's result, and a pick before Keep or More made OpenFill treat the document as changed. On a document at PhotoCraft's limit of history states, the oldest state the pick drops is no longer taken for a change.

### Measured

- On the 58 removals and edits of the new scenes, every Automatic result is the same as 0.27.0's, pixel for pixel.
- Tried and not built: moving an edit back where the model shifted it (better on 4 of 31 shifted results, worse on 1), FLUX 3's edge-colour fix on RORem (worse on 4 of 36), asking the selection model whether a removed object is gone (catches 2 of 10 leftovers, flags 3 of 80 good repairs), asking it again on full-resolution tiles for thin things (worse overall), and a FLUX 3 pass over RORem's repair against its blur (blurrier).

## [0.27.0] - 2026-11-26

This release adds Automatic Edit, removes an object's shadow and reflection with it, and brings an object's attached parts into a selection. Where it says so, the star ratings come from independent AI raters: they saw the results of 0.27.0 and of an earlier build shuffled together without knowing which was which, two raters per result and a third where they differed by two stars or more, after seeing hand ratings of other results for the same pictures to learn the scale. The other figures are hand ratings or by-eye judgments from before-and-after sheets, as noted.

### Edit

- **Edit has an Automatic choice.** With **Automatic** in the Model menu, Edit makes two edits with the two models that rated best together for that kind of edit and names the model under each thumbnail; keep the better one. Qwen goes first for a new colour, material, pattern or lettering, and FIBO Turbo for a new or different object. An edit of the whole picture uses Qwen and H3, never FIBO. On 24 hand-rated edits, the best single model gave a good result (4 or 5 stars) on 11; the two edits Automatic shows gave one on 17. Automatic is offered where the engine has two of Qwen, FIBO and H3, and it is the choice until you pick a model. Reference images still need a model picked by hand.
- **FIBO runs in the mode that suits the edit, and in the other mode as a third result.** Preserve keeps the selected thing's shape and gives it a new look; Replace draws a different object, or one added in an empty box. Until now FIBO ran in whatever mode was saved, which was wrong for about half of all edits. AI-rated: Preserve 3.9 stars against 3.0 for Replace on 12 new looks, and Replace 4.0 against 3.0 on 9 different or added objects.
- **Something added "here" in a box you drew gets two FIBO Replace edits and Qwen told where the box is.** Qwen cannot see the box, so "here" told it nothing and it redrew the spot empty; it is now told "in the middle of the picture" on a crop with little around the box. AI-rated on 11 such adds: a good result on all 11, and two good ones on 8 (1 before). Lettering, an add onto a subject ("on his head") and a look over an area keep the plan they had.
- **Automatic gives the edit room.** A tight object selection is grown so that Auto-feather's soft band lies outside the object instead of leaving its rim with the old look, and a different object (a scooter for a bicycle) gets the hull of the old one's outline, a little enlarged. By eye, 7 of 8 test edits that had failed for lack of room came out clearly better and 1 the same.
- AI-rated on 21 edits of a selection: the best of Automatic's results is good on 19, against 13 for the first version of Automatic Edit (mean 4.4 stars against 3.7; 8 better, 13 the same, none worse).

### Remove

- **Remove takes the object's shadow and reflection with it.** With **With its shadow and reflection** ticked (it is by default), OpenFill asks the selection model for the selected object's own shadow and its reflection, checks each find against the picture and removes them with the object. The panel says when it took one along; untick the box to remove only what you selected. On 101 test selections it took something along on 35, rightly on 34, and missed one that was there on 9 (a shadow that does not touch the object, or a reflection in a mirror beside it). By eye, the better repair was good on 3 of those 35 without the shadow and on 29 with it. The step adds 2 to 12 seconds.
- **Remove takes the object's own edge and contact shadow just outside the selection.** A selection often stops a few pixels inside the object's outline, and every method then left that fringe as a dark line (a thermostat's shaded crescent, a duck's feet on the floor). It is added only on plain surroundings, never more than 40% of the selection, and not on a graded studio backdrop.
- **Shadows of look-alikes stay with their own objects.** Among similar objects (glasses, bottles), only the shadow nearest the selected one is taken.
- **Automatic Remove adds Local's repair on plain surroundings** (a studio backdrop, a wall, a clear sky) as a third choice, because the other methods tend to leave a ghost or a blob there.
- **Every Automatic job runs with the settings its results were rated with**, whatever is saved in the panel (Auto-feather, FIBO's boundary match and context, and the seam and grain corrections for removals). Nothing it chooses is saved.
- The shadow look-up starts the engine when the removal needs it anyway, and never for the look-up alone. When the engine is off or busy, the removal goes ahead and the panel says the shadow was not looked for. A refused connection is reported as an engine that is not running, and a remote engine gets a few seconds and a second try before it is called not running.
- AI-rated on the test removals this release changes (32 of 108): the better repair is good on 21 instead of 15 (10 better, 20 the same, 2 worse: a sign whose ghost every method paints back, and a sticker on a dome).
- Keep and Discard after an Automatic removal also note whether a shadow or reflection was taken along (`removal-choices.jsonl`; no pixels).

### Select

- **Select brings the object's attached parts.** With **With its attached parts** ticked (it is by default), a selection also takes what is attached to the object or held by it, and a string, rope, cable or leash is asked for by name. Of nine test objects whose selection had left a part out (a bin's wheel, a skier's skis and poles, an umbrella in a hand, a kite's string), eight now come back whole; the painted rigging of a watercolour sailboat still does not. Untick the box to pick one part on its own. A looser answer that is only the object again, also at the picture's edge, is not taken for a part.
- **A click that finds no object looks closer**, at two close-ups around the click and then by asking the model what is at that point. The selection model's matte is cleaned of faint haze and unsure holes, and a click a pixel off a thin object still picks it. On 77 test clicks, 73 now select the object (51 in 0.24.3).

### Engine and panels

- **The engine's picture loader recovers by itself.** ComfyUI 0.46 can run out of address space after a few hundred different pictures in one session, and every new picture then failed until the server was restarted. OpenFill now clears the server's picture cache (models stay loaded) and repeats the job once.
- The native panel shows a job's notices, and both panels share the Remove and Select options.
- Known limits: a metal rail under a glass table can be taken as an object's reflection; FLUX 3 and RORem can paint a removed object's outline back on a plain backdrop; a small patch of an object's own shadow can come along as an attached part (2 of 77 test objects).

## [0.24.3] - 2026-11-25

- **Automatic Remove shows FLUX 3's repair first from 1% of the picture up**, now also on selections over 5%, with RORem beside it. With the edge correction, FLUX 3 rated 3.9 stars on the 46 rated pictures of that size, against 3.2 for RORem, and seam and colour complaints fell from 21 to 4. Replayed on all 54 rated pictures, the better of Automatic's two repairs rated 4.2 stars, and three pictures in four got a 4 or 5. Under 1% both repairs are still RORem variations.
- The tooltips for Automatic, FLUX 3, RORem and Qwen quote these ratings.

## [0.24.2] - 2026-11-25

- **FLUX 3 removals on patterned surfaces keep their colour.** On a strong pattern such as red and white gingham, the thin bands just outside and just inside the selection hold different parts of the pattern, so the edge correction added in 0.24.1 could read the pattern as a colour difference and tint a fill that already matched (white checks turned mint). Edge stretches whose colours vary too much to measure are now left out, so patterned edges are not corrected. Smooth walls, skies, vignettes and illustrations are corrected as before.

## [0.24.1] - 2026-11-24

- **FLUX 3 removals no longer leave a lighter patch.** The model could fill the selection a few levels lighter or warmer than the surface around it, which showed as a faint rectangle on flat walls and illustrations. After a FLUX 3 removal, OpenFill compares the original just outside the selection with the fill just inside it and evens out the difference. Only a smooth colour offset is applied, so the generated detail is unchanged.

## [0.24.0] - 2026-11-24

- Edit and Remove can use **FLUX 3 Image Klein** (NVFP4, 16 steps) on a ComfyUI server that has its model files in a `FLUX-3-Image-Klein` folder. The selection is greyed in the picture the model sees. It edits one picture at a time, without reference attachments. Its FLUX Kommunity License limits commercial output to companies under US$5M annual revenue.
- In Remove, FLUX 3 fills the selection while the original surroundings stay fixed, so the repair matches them instead of leaving a lighter or darker outline. Rated on 54 pictures it scored 3.4 stars, level with RORem and best on selections covering 1 to 5% of the picture; it takes about 28 s.
- **Automatic Remove pairs RORem with FLUX 3** once a selection covers 1% of the picture: from 1 to 5% FLUX 3's repair is shown first with RORem beside it, and over 5% RORem's is shown first with FLUX 3 beside it. Under 1% both repairs are still RORem variations. Replayed on the rated pictures, the better of the two rated 4.1 stars instead of 3.9. On a server without FLUX 3, Automatic shows two RORem variations from 1 to 5% and RORem with Qwen over 5%.

## [0.23.0] - 2026-11-23

- **Tooltips on every control.** Rest the pointer on a button, menu, slider or field in the panel or the browser view to see what it does.
- **Pros and cons for every model and removal method.** The Model and Method menus show, for each entry and for the current choice, what it is, what it is good at and where it falls short. Removal methods quote how they rated (1 to 5 stars) and roughly how long they take; a model that can also remove says how it rated for removal. Kind of removal entries say which method they pick. The same tips are on each row of Manage Models.

## [0.22.0] - 2026-11-23

- **Automatic Remove makes two repairs and labels them.** On a server that offers RORem, LaMa or Qwen Image Lightning, Automatic runs the methods artists rated best for a selection of that size and shows both results with the method under each thumbnail. Keep the better one. Results from a method chosen by hand are labelled too.
- A repair that leaves the object in place is replaced by the next method, and the panel says so.
- The order comes from ratings of 54 pictures: a selection covering 1-5% of the picture tries Qwen first and shows its repair first, with RORem beside it; smaller and larger selections get two RORem variations.
- Keep and Discard add one line to `removal-choices.jsonl` in the profile: the methods offered and the one kept. No pixels are stored.
- Warnings from one job no longer stay on screen during the next.

## [0.21.0] - 2026-11-16

- Edit can use **MOSS AnyPaint** (MOSS-Image Base with the AnyPaint adapter) on an existing ComfyUI server that has the moss-anypaint nodes and model files. Describe the finished picture; OpenFill repaints the selection in eight steps and keeps everything outside it unchanged. It accepts no reference attachments and appears only on servers that offer every required node and file.
- MOSS AnyPaint is also a manual method in **Remove**. It repaints the selection from a description of an empty background and never sees the object being removed. **Automatic** still prefers MiniMax H3 Image.

## [0.20.3] - 2026-11-12

- Automatic removal prefers MiniMax H3 Image when the selected engine offers it. The removal guide is now labeled **Kind of removal** and **Automatic**.
- Refining a WeVisOne-VL selection with PhotoCraft's tools keeps the canvas in place. The selection preview can display an exact overlay on request.
- The Grow slider has PhotoCraft's round handle, and the native Mac panel uses dark, readable section headers.

## [0.20.2] - 2026-11-12

- Remove keeps the soft edge of a feathered PhotoCraft selection and blends the repair into a small margin of nearby background.
- H3 matches the lighting of the surrounding surface. When a single narrow dark seam enters a smooth surface from both sides, the repair can continue the seam through the removed object.

## [0.20.1] - 2026-11-12

- Fixed MiniMax H3 Image Remove leaving a red copy of the selected object. OpenFill now fills the selection with surrounding background before H3 refines it. The original image supplies all pixels outside the removal mask.
- Fixed H3 Edit and Remove failing when more than one variation was requested. H3 now samples each variation separately.

## [0.20.0] - 2026-11-12

- Added MiniMax H3 Image instruction editing and selection-aware removal through compatible existing ComfyUI servers.
- Both native and browser panels discover H3 when the server has its diffusion model, image VAE and compatible 32B text encoder. The INT8 encoder is preferred when both supported variants are available.
- H3 edits support reference images and preserve pixels outside the selection. Remove uses the highlighted selection to reconstruct the background, with Keep and Undo available as usual.

## [0.19.0] - 2026-11-12

- Use **Engine → Find servers** to find running ComfyUI instances, or **Add server** to save an HTTP(S) address or a trusted SSH alias.
- Named servers are available in the shared engine picker and the Select, Edit, and Remove assignments in both panels. OpenFill remembers them between sessions.
- macOS upgrades preserve an existing native OpenFill launcher and its Local Network permission.

## [0.18.2] - 2026-11-10

- The native Select panel now reserves space for the Grow slider and pixel field at its standard width. You can click into the field, type the amount, and apply it with Enter.

## [0.18.1] - 2026-11-10

- In Select, type an exact Grow amount from 1 to 500 document pixels or use the slider. Press Enter in the field or click Grow to apply it once. The native and browser panels share the last applied amount across sessions.

## [0.18.0] - 2026-11-10

- Drag a box in the Select preview to isolate a small or overlapping object using its actual outline. The picker can inspect the original pixels inside the box on large images. Click, Add, Subtract and Undo work with the same selection.
- All modes use one engine by default. Enable Multi-engine under Engine to assign a server to Select, Edit and Remove. Mode changes preserve server sessions, model inventories and the active edit model on additional servers.

## [0.17.0] - 2026-11-10

- The native and browser panels now have three top-level modes: **Select**, **Edit**, and **Remove**. In managed mode, Fill, Expand, and Create are available under Edit.
- Select an object by clicking its image in the panel, or ask WeVisOne-VL for a selection by description. Replace, add, or subtract real PhotoCraft selections with soft edges.
- **Grow** expands any existing selection by 1–64 document pixels per press, including selections made with a lasso. Each press is a separate Undo step and needs no model.

## [0.16.2] - 2026-11-09

- Fixed Local removal copying distant people or objects into a selection on a subtly patterned background. When the colors just outside the lasso agree, PhotoCraft samples matching background patches. Gradients and boundaries spanning different colors retain their existing repair methods.
- Automatic explains when Local can continue a subtle texture on the selected source.

## [0.16.1] - 2026-11-09

- Remove now honors the 1–5 Variations setting in the native and browser panels, including automatic suggestions and manually selected LaMa or MAT. The original repair is first; extra orientations can continue the background differently.
- Local can now offer different repairs on smooth lighting as well as texture. Identical visible repairs are shown once, with the requested and distinct counts.

## [0.16.0] - 2026-11-08

- Remove now suggests an available model from the active selection and its surrounding composite pixels. Both panels show the reason and support manual override.
- The local sampler reads PhotoCraft directly. Switching documents, revising a selection or changing sources invalidates stale suggestions before a removal can run.

## [0.15.0] - 2026-11-08

- Added selectable Big-LaMa, RORem and Qwen Image 2.1 Lightning removal on compatible existing servers. Both panels offer scene-based suggestions and manual choice.
- Repair layers carry the document's RGB profile, fixing a visible seam on Adobe RGB images. Neural removals apply the prepared selection edge once.
- FIBO's input guide preserves the original source outside the prepared mask, including the texture sampler's extra donor margin.

## [0.14.0] - 2026-11-08

- Local removal automatically reconstructs smooth backgrounds with continuous lighting instead of copying texture into large holes. Textured backgrounds continue to use PhotoCraft's content-aware fill.
- Added a small, softly blended edge margin to clear object-selection fringes. Include cast shadows in the selection when they should disappear too.
- Smooth backgrounds produce one deterministic repair. The original selection remains available, and Keep, Discard and appended choices use the prepared removal mask.

## [0.13.0] - 2026-11-08

- Added a prompt-free Remove mode to the existing-ComfyUI panels. Nearby texture samples the surrounding image in PhotoCraft and works offline. Rebuild background uses FIBO Dev and its original encoder to retouch a clean plate inside the selection.
- Both methods use the captured selection for the result layer and support variation review, Keep, and Discard. The managed engine also offers Nearby texture alongside its removal models.

## [0.12.1] - 2026-11-04

- Publish the first installable release of this PhotoCraft fork.
- Restore Qwen Image Edit 2511 Q4 downloads by pinning the file revision that matches the existing checksum.
- Skip reverse hostname lookups when starting the loopback browser panel, using the approach from the Patchy companion.

## [0.12.0-portable.1]

- Drop image files into Reference Images from the Windows native panel or the browser view.

## [0.11.2-portable.1]

- Halve the section disclosure arrows in the native panel and browser view.

## [0.11.1-portable.1]

- Make the section disclosure arrows three times larger in the native panel and browser view.

## [0.11.0-portable.1]

- Add new Image Edit and Fill results to the pending choices when you generate again on the same document.
- Put Keep, Keep all, and Discard below the thumbnails, including when there is only one result.
- Keep earlier thumbnails and their selection visible while another batch runs.

## [0.10.1-portable.1]

- Apply edited Generation controls to the next job and save them when the job is accepted.

## [0.10.0-portable.1]

- Add ordered image attachments for Qwen Image 2.1 and FIBO 2.0 edits.
- Add model visibility switches in Manage Models.
- Move settings into the main panel and remember section order and collapsed state.

## [0.9.0-portable.1]

- Add native Qwen Image 2.1 and four-step Lightning v2 RL image editing.
- Add FIBO 2.0 image editing with Preserve and Replace controls.
- Soften selection edges with configurable Auto-feather and match FIBO boundary colors.
- Discover compatible edit models from an existing local ComfyUI server.

## [0.2.4] - 2026-10-26

- Fix Mac prompt typing by keeping the expanded panel keyboard-focusable.
- Use the native Mac model menu and restore focus after selection or cancellation.
- Open the no-Tk panel in the default browser on Windows, macOS and Linux.
- Let an explicitly selected ComfyUI Python run OpenFill without installing another Python.
- Fix Linux/macOS interpreter fallback and paths containing spaces; document setup and PhotoCraft update discovery.

## [0.2.3] - 2026-10-26

- Detect long Windows paths before ComfyUI startup or download and explain the shorter-folder fix.
- Add PhotoCraft installation on Apple Silicon, tested with all four tools on an M3 MacBook Air.
- Fix Finder Python architecture, Aqua panel startup and PhotoCraft discovery on macOS.
- Add uninstall launchers on Windows, Linux and macOS, preserving settings and models.
- Document downloads, model sizes, existing-engine limits and tested Mac setup.

## [0.2.2] - 2026-10-25

### Added

- AMD graphics cards. I don't have an AMD card, so this is untested on real
  AMD hardware so far; please tell me how it goes.
  - On Windows, **Download ComfyUI** gets ComfyUI's own version for AMD cards
    (ROCm 7.2.1, 1.6 GB) for a Radeon RX 7000 or RX 9000, Radeon PRO W7000,
    or Ryzen AI 300 or Max chip, from the same ComfyUI release and checked the
    same way as the NVIDIA one. The setup card says which one it gets. For an
    older Radeon it says to follow the AMD steps in the install guide and
    choose the folder.
  - On Linux, a ComfyUI with PyTorch for ROCm works through **Choose folder**,
    and **How to install** opens the AMD steps when the card is AMD.
  - Models shows an AMD card's name and graphics memory
    ("RX 7900 XT Â· 20 GB VRAM Â· ..."), and on an AMD card the GGUF models say
    that they have been reported to give only noise on some Radeon cards.
- The README says where the model manager is: the gear icon, Models.

## [0.2.1] - 2026-10-25

### Fixed

- Keep could lose the variations. Clicking in PhotoCraft (to deselect, say)
  while Keep was still working made it fail with "select.modify.feather is not
  available right now: no selection", and the variations were gone. Keep now
  makes the kept layer from the job's own selection first and only then takes
  the variations away, a click on the way is tried again, and if Keep still
  fails the variations stay as they were and Keep can be pressed again. The
  same goes for the result a Fill, Remove or Expand adds at the end.
- Remove with LaMa failed the first time on a ComfyUI you already had, with
  "needs the custom node pack(s) openfill-nodes; press Install nodes in the
  Models tab", until another job had started ComfyUI. OpenFill now puts its
  own node pack in place before ComfyUI starts, as it does for the ComfyUI it
  downloads for you.

## [0.2.0] - 2026-10-25

First public release.

### Added

- Generative Fill, Remove object, Generative Expand and Text to Image for
  PhotoCraft 0.12 to 0.16, running on a local ComfyUI with OpenFill's engine (the
  same models, model manager, seam correction and variations as OpenFill for
  GIMP).
- The OpenFill panel next to PhotoCraft: Fill, Remove, Expand and Create, a
  live preview, variations with thumbnails, and Models and settings behind the
  gear. It folds into a small strip, and on Windows it stays with PhotoCraft's
  window (it hides when PhotoCraft is minimized and comes back with it).
- Filter > Plug-ins > OpenFill in PhotoCraft brings the panel up.
- Remove object at the image's own resolution with LaMa, through OpenFill's
  own ComfyUI node. MAT, RORem, the FLUX.1 Fill object removal LoRA and every
  fill model can be picked for Remove too.
- Windows installer (`Install OpenFill for PhotoCraft.cmd`): "PhotoCraft with
  OpenFill" in the Start menu and on the desktop. It adds Pillow to a
  python.org Python that has Tk but not Pillow.
- Windows first run: **Download ComfyUI** in the panel downloads the same
  checked portable ComfyUI and inpaint nodes OpenFill for GIMP installs, in the
  background, and uses it right away.
- Linux installer (`install.sh`): hands PhotoCraft's menu entry to OpenFill, or
  adds a separate one, and can download PhotoCraft itself.

### Changed

- Every result is one step in PhotoCraft's history, an expand included (it
  crops the canvas and adds its layers, then the steps are made into one named
  Generative Expand). Keep after picking a variation leaves it one step, with
  the kept variation alone; Discard takes the result back completely.
- Create as a layer with a selection makes a layer the size of the selection,
  placed on it, as in OpenFill for GIMP.
- A removal's layer is called Object Removal, whichever model made it.

### Fixed

- The FLUX.1 Fill removal LoRA asked for the FLUX.1 Fill Q4 GGUF (another
  6.8 GB) even when the Q6 GGUF or the full FLUX.1 Fill was installed. It now
  runs on whichever FLUX.1 Fill is there.
- Picking the active fill model in the Remove menu ran LaMa instead.
- A busy ComfyUI that did not answer one status request for a moment failed
  the job with "The AI backend is not available".
- Starting a fill without a selection from the page named GIMP's tools.
- PhotoCraft is started without its own control and automation variables
  (`PHOTOCRAFT_CONTROL_TOKEN` and the others) in the environment. A token
  exported next to OpenFill's token file stopped PhotoCraft from starting.
- Image names that start with `-` reach PhotoCraft as files, not as options
  (PhotoCraft refuses an option it does not know).

### Known limits

- Fill with FLUX or Qwen, Expand with every model, and Create work at about
  1024 px on the long side and are scaled up on large images (see the README).
  A second Expand pass at full resolution for SD 1.5 and SDXL is in the code
  but off: it has not been tested on real photos yet.
