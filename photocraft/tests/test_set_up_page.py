# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""What the page in the browser makes of the setup and of a download that waits: its own code, under Node. (A module of its own, so that
the others of ``test_set_up_around`` run where there is no Node.)"""

import json
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import test_generate_browser as page  # noqa: E402


@unittest.skipUnless(shutil.which("node"), "Node is not installed")
class ThePagesOwnCode(unittest.TestCase):
    setUp = page.GenerateBrowserTests.setUp
    part = page.GenerateBrowserTests.part
    run_node = page.GenerateBrowserTests.run_node

    def rig(self):
        return (r"""
let mode="fill", models=[], TIPS={controls:{}}, generateNone=null, remoteFibo=false, posted=[], heard=[];
const TEXTURE_REMOVAL="photocraft-texture", H3_IMAGE_ID="h3";
const svg=name=>"["+name+"]", short=n=>n, C={warn:"#fa0",accent:"#08f"}; function applyTips(){} function openSection(name){heard.push(name)}
async function post(path,body){posted.push([path,body])} function say(text){heard.push(text)} El.prototype.focus=()=>{};
let seen=0; El.prototype.scrollIntoView=()=>{seen++}; $("setup-area").hidden=true;
"""
                + self.part("const esc=", "const short=") + self.part("function share(st)", "const PROMPT_FREE")
                + self.part("function usable()", "function removalChoices") + self.part("function setupBlock(u)", "function fmt(s)"))

    def test_the_block(self):
        asks = {"title": "Set up Roodini", "lines": [["Take <people> out.", ""], ["It can do all of it.", "strong"], ["Drive C is full.\nPlug it in.", "amber"]],
                "button": ["start", "Set it up"], "part": "engine", "asks": True, "guide": False, "percent": None, "amber": False}
        runs = {**asks, "title": "Set up Roodini", "lines": [["1.2 GB of 13 GB.", ""]], "button": ["pause", "Pause"], "asks": False, "percent": 9}
        needs = {**runs, "title": "Another file has this name", "button": None, "amber": True}
        self.run_node(self.rig() + f"const asks={json.dumps(asks)}, runs={json.dumps(runs)}, needs={json.dumps(needs)};" + r"""
const s={comfyReady:false,remoteFibo:false,setup:asks}, card=$("setup"), html=()=>card.innerHTML;
setupCard(s);
assert.ok(html().includes("Take &lt;people&gt; out.")&&html().includes("Set it up")&&html().includes("Choose folder"));
assert.ok(!html().includes("How to install")&&!html().includes("%</span>")&&html().includes("font-weight:600")&&!html().includes("[warn]"));
assert.ok($("setup-area").children.includes(card)&&!$("setup-area").hidden);              // above everything else on the page
(async()=>{
  await $("setup-do").onclick();
  assert.deepEqual(posted,[["/api/comfy/setup",{action:"start",part:"engine"}]]);
  $("setup-folder").onclick(); assert.deepEqual(heard,["engine"]);
  s.setup=runs; setupCard(s);
  assert.ok(html().includes("width:9%")&&html().includes("9%</span>")&&!html().includes("Choose folder")&&html().includes("[download]"));
  s.comfyReady=true; models=[{id:"l",name:"LaMa",statusText:"Downloading 40%"}]; setupCard(s);
  assert.ok(html().includes("1.2 GB of 13 GB.")&&!html().includes("LaMa"));             // the setup says it, once
  mode="select"; setupCard(s); assert.equal(card.hidden,false);                         // Select waits for its part too
  mode="fill"; $("model").value="cloud:fal:x"; setupCard(s); assert.equal(card.hidden,true); $("model").value="";
  s.setup=needs; setupCard(s); assert.ok(html().includes("[warn]")&&!html().includes("setup-do"));
  s.setup={...asks,button:["comfy_page","Open its page"],guide:true}; setupCard(s); assert.ok(html().includes("How to install"));
  s.setup=null; models=[]; setupCard(s); assert.equal(card.hidden,true);
  assert.ok($("result-area").children.includes(card)&&$("setup-area").hidden);
  assert.equal(seen,2);                                                                 // when it comes, not at every change: it left once for a paid model
})().catch(e=>{console.error(e);process.exitCode=1});
""")

    def test_a_download_that_waits(self):
        """catalog.row_status: "Waiting at 43%: no connection" is still a download that can be stopped."""
        self.run_node(self.rig() + r"""
assert.deepEqual(["Downloading 43%","Waiting","Waiting at 43%: no connection","Installed",undefined].map(share),[43,null,43,null,null]);
assert.deepEqual(["Downloading 43%","Waiting","Waiting at 43%: no connection","Waiting at 0%"].map(waitsFor),["","","no connection",""]);
const s={comfyReady:true,remoteFibo:false}, card=$("setup");
models=[{id:"l",name:"LaMa",statusText:"Waiting at 43%: no connection"}]; setupCard(s);
assert.ok(card.innerHTML.includes("Downloading LaMa")&&card.innerHTML.includes("width:43%")&&card.innerHTML.includes("Waiting at 43%: no connection."));
models=[{id:"l",name:"LaMa",statusText:"Waiting"}]; setupCard(s);
assert.ok(card.innerHTML.includes("0%")&&card.innerHTML.includes("You can keep working."));
""")

    def test_its_row_in_the_list(self):
        row = self.part("const row=(r)=>{", "// A background poll")
        self.run_node(self.rig() + "let modelTips={}; const detail=()=>'d', visibilityControls=()=>'';" + row + r"""
const shown=st=>row({id:"l",name:"LaMa",installed:false,runnable:true,statusText:st});
assert.ok(shown("Downloading 43%").includes('<span class="pct">43%</span>')&&shown("Downloading 43%").includes("width:43%"));
const waits=shown("Waiting at 43%: no connection");
assert.ok(waits.includes('<span class="pct">Waiting</span>')&&waits.includes("data-stop")&&waits.includes("width:43%")&&waits.includes("no connection."));
assert.ok(shown("Waiting").includes("data-stop")&&!shown("Waiting").includes("width:"));
assert.ok(shown("").includes("data-get")&&!shown("").includes("note bad"));
const stopped=row({id:"l",name:"LaMa",installed:false,runnable:true,statusText:"",problem:"Not downloaded: <b> is in the way."});
assert.ok(stopped.includes('<div class="note bad">Not downloaded: &lt;b&gt; is in the way.</div>')&&stopped.includes("data-get"));
""")


if __name__ == "__main__":
    unittest.main()
