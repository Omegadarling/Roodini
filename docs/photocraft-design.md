# How Roodini works with PhotoCraft

For anyone who wants to know what happens behind the toolbar: how Roodini reads and changes a picture, what it sends where, and what it keeps. To learn how to *use* it, read the [guide](../photocraft/README.md). For the GIMP plug-in, see [design.md](design.md) and [security.md](security.md).

## The parts

```text
PhotoCraft  <— control channel, this computer only —>  Roodini  <— HTTP —>  ComfyUI, on this or another computer
                                                          |
                                                          └── HTTPS, only when you turn it on —>  a cloud service
```

PhotoCraft has no plug-in system that can reach an AI model, so Roodini runs as a program beside it. It starts PhotoCraft with its *control channel* switched on and steers it through that. This is why PhotoCraft has to be opened through **PhotoCraft with Roodini**. On Linux, PhotoCraft’s own icon does this, because the installer gives it to Roodini. A PhotoCraft opened any other way has no channel: close it first.

## What happens when you press the green button

1. **Roodini makes a copy.** Only Select reads a picture with a single layer straight from your tab. Otherwise it opens a merged copy in a tab called *Roodini export*, and with a selection a second one called *Roodini mask*. If you work on one layer and what is below it, the layers above are hidden in the copy first.
2. **It saves both** as PNG files in its *exchange* folder, closes the tabs and brings your picture back to the front. That is the short flicker you see. A job reads once and works from what it read.
3. **It sends the job** to ComfyUI: the area around the selection, a mask, any references, and your words. The whole canvas goes when the selection is large, when FIBO’s context is **Full image**, and in most **Automatic** edits with FIBO.
4. **It checks the result.** **Automatic** in Remove, for example, tries the next method if the object is still there.
5. **It builds the layers** in a scratch tab, each with its mask, and copies them into your picture in one command: directly above the layer you chose and the results you kept on it, or on top of everything with **Whole picture**.
6. **It hides the selection outline** while results wait, so that you can see the edge, and shows it again afterwards.

You can keep working during a job. If your picture changed, Roodini asks before it adds the results of an edit, a removal or an Expand. Only an Expand on Roodini’s own AI engine goes in without a question. If you closed or resized the picture, it offers to open the results as a new one. While a PhotoCraft dialog is open it waits, and so it does while you draw or work in another picture. **Add results** on the card brings them in at once.

## Undo, Keep and Discard

| What you do | In the Layers panel | What **Ctrl+Z** does then |
| --- | --- | --- |
| Results arrive | One layer, or a folder of layers | Takes them all out, however many of the small pictures you clicked |
| **Keep** | The one you chose stays, the others go | Takes out the one you kept, and the others do not return. If you did other work before Keep, it brings them back instead. |
| **Keep all** | All stay, one is visible | Takes them all out |
| **Discard** after Edit, Remove or a new layer from Generate | All go | Brings them back |
| **Discard** after Expand | All go, and the canvas gets its old size | Nothing: Discard deletes this step from the History. Use **Ctrl+Z** *instead of* Discard to keep the way back. |
| **Discard** of a new picture from Generate | It closes without being saved | Nothing |

**Bring back** returns what Discard or Keep took out and opens the results card again. After a Keep it is the only way to get the other results. It works after Edit and Remove, until you run a tool again. Selecting and **Grow** do not end it.

If you did other work in the meantime, Keep and Discard touch only Roodini’s own layers.

After Keep and Discard the layer you worked on is chosen again. A result that covers the whole picture stays chosen, and so does a new layer from Generate. Roodini knows its own results by their names, also in a file you open again.

## The PhotoCraft commands it uses

| Step | Commands |
| --- | --- |
| Watch the picture, every 0.4 seconds | `document.inspect`, `ui.inspect` |
| Read the picture and the selection | `image.duplicate`, `select.saveSelection` into the copy, `channel.duplicate`, `app.save` |
| Build a result | `app.open` of a PNG for each layer, `layer.copyToDocument`, `select.loadSelection`, `layer.layerMask.revealSelection`, `layer.new.group` |
| Put it in your picture | one `layer.copyToDocument` |
| **Pick** in Select, on Windows | `ui.set` gives PhotoCraft a tool that does nothing on the picture (*Edit Toolbar*), and your own tool back afterwards. Windows tells Roodini where the pointer is; the light lies in windows that let every click through. A pick becomes one `select.loadSelection`. |
| **Paint** and the brushes on the Remove bar | `ui.set` with the Selection Brush, and your own tool back afterwards |
| Expand | `image.crop` past the edges, then all steps folded into one with `history.newSnapshot` and `history.selectSnapshot` |
| Keep | `history.deleteState` for the results, then one `layer.copyToDocument` of the kept one. After other work in the picture: `layer.delete` of the others |
| Discard | `layer.delete`; `history.deleteState` after Expand |
| Show another result | `layer.setProps`. Meanwhile `history.options` leaves the eyes of layers out of the History; your own choice there comes back right away. |
| Hide and show the selection outline while results wait | `view.show.selectionEdges` |
| **Filter › Plug-ins › Roodini** | `plugin.install`. The filter changes nothing. Roodini sees its History step, removes it and shows the toolbar. PhotoCraft 0.25 has switched this command off for other programs, so there is no entry there. |

Pictures travel as 8-bit PNG files, because the control channel offers no direct access to pixels yet ([storytold/photocraft#7779](https://github.com/storytold/photocraft/issues/7779)). On a 16-bit picture the new layer is therefore 8-bit. Your own layers stay as they are.

## What goes where

| To | What | How long it stays |
| --- | --- | --- |
| ComfyUI on this computer | The area around the selection or the whole picture, the mask, references, your words. Select sends the visible picture, at most 1,536 pixels on its long side, and close-ups. On Windows it does so as soon as the pointer rests on the picture while **Pick** is lit. | Roodini deletes its files when the job is done, unless `debug` is on in its settings file. Only the masks from Select and the shadow search stay, with your words, until ComfyUI starts again. |
| ComfyUI on another computer | The same | In ComfyUI’s temporary folder until ComfyUI restarts there. Each result file also holds the job, with your words. |
| GitHub, once a day | The question which version of Roodini is the newest, and nothing else. Off without **Look for new versions once a day** in **Settings › Updates**. [What is checked](security.md#updates-of-roodini-for-photocraft) | |
| A cloud service, only if you turn it on | Your words and references. Edit, Remove and Expand also send up to the whole picture and a mask. A text adviser gets only your words. | See the provider’s terms |

With **Include shadows and reflections** on, Remove also asks the computer that Select uses.

## What it keeps on this computer

Everything is in Roodini’s own folder: `%APPDATA%\Roodini for PhotoCraft` on Windows, `~/.config/roodini-photocraft` on Linux (or under `$XDG_CONFIG_HOME`) and `~/Library/Application Support/Roodini for PhotoCraft` on a Mac.

| File | Holds |
| --- | --- |
| `roodini/config.json` | Settings, computers |
| `roodini/config.json.last-start` | A copy of them from the last start, without any key. Roodini goes on with it if the settings file is ever damaged. |
| `bar.json` | Toolbar choices and your last 30 prompts. **History › Clear history** empties them. |
| `roodini/keys.json` | Windows only: API keys, encrypted for your account. macOS uses the Keychain and Linux the Secret Service. On its first start Roodini also copies keys it finds in environment variables such as `OPENAI_API_KEY`. |
| `roodini/loaded-files.json` | Which model files Roodini downloaded itself, with their folders, sizes and times. Of a model's helper files, these go with it when you uninstall it. In the AI engine that Roodini downloaded, those of the setup's parts go without such a note when only Roodini gives them their name. |
| `edit-choices.jsonl`, `removal-choices.jsonl` | Which methods were offered and which one you kept. No pixels and no words. |
| `canvas-reviews` | Your stars and notes, if **Rate results** is on |
| `updates.json`, `update.log` | Whether Roodini looks for new versions, the newest one it found, and what the last updates did |
| `lent-tool.json` | Only while **Pick** or a brush is on: which of PhotoCraft’s tools was yours, so that it comes back even after a crash |
| the log | What Roodini did, with file names. It can name an object found in a picture. |

Two things lie in Roodini’s program folder instead (`%LOCALAPPDATA%\Roodini for PhotoCraft` on Windows, `~/.local/share/roodini-photocraft` on Linux; on a Mac it is the same folder as above): `update/previous`, the version before the last update, and `updated.json`, how that update went.

Your choices and stars decide only which result is shown first.

## The control channel and safety

- It listens on `127.0.0.1`, port 7878 or the next free one, so only programs on this computer can reach it. A token in Roodini’s folder protects it.
- PhotoCraft may read your home folder through the channel, and write only to Roodini’s exchange folder. Pictures on another drive open with PhotoCraft’s own **File › Open**.
- Whoever holds the token can steer PhotoCraft. Keep it out of screenshots and reports.
- Roodini also runs a small web page on `127.0.0.1`, with a new key at every start. The guide opens there, too.

To report a security problem, see [SECURITY.md](../SECURITY.md).

## The browser page

If Python has no Tk, Roodini cannot draw its toolbar over PhotoCraft. It then opens the same tools as a page in your browser. It is an older layout with other names: **Kind of removal** instead of the method button, **Variations** instead of **Results**, and **Engine** instead of **Settings › Computer**. The setup stands at the top of that page: its question, how far it is, or what is in its way, with one button. Updates and the way back to the version before stand below its settings. The [guide](../photocraft/README.md) describes the toolbar.

## Start options

`sh roodini-photocraft.sh` on Linux and macOS, and `python -m roodini_photocraft` on Windows, accept these options. Run them in the unzipped Roodini folder (in the Windows download, in its folder `files`), or in `photocraft/` of the repository.

| Option | Meaning |
| --- | --- |
| `--photocraft PATH` | Use this PhotoCraft instead of the one found. `PHOTOCRAFT_BIN` does the same. |
| `--port N` | Another control port. When 7878 is taken, Roodini finds a free one by itself |
| `--page` | Also open the browser page |
| `--no-bar` | The browser page only |

## Tests

From the repository, `python -m unittest discover -s photocraft/tests` runs without PhotoCraft and without a graphics card.

The scripts in `photocraft/e2e` steer a real PhotoCraft. **They close every open picture without saving.** Use a test copy of PhotoCraft with nothing open. `smoke_install.py` also installs Roodini and uninstalls it at the end, so never run it on a computer where you use Roodini.
