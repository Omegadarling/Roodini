# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""What the page in the browser makes of a newer Roodini (updates.Updates.state): its own code, under Node."""

import json
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests"), str(ROOT / "tests")]

import test_generate_browser as page  # noqa: E402

STATE = {"version": "1.0.0", "can": True, "newest": "", "news": [], "phase": "", "done": 0, "size": 0, "waits": "", "why": "",
         "look": True, "auto": False, "atEnd": False, "current": False, "previous": "", "last": {}}


@unittest.skipUnless(shutil.which("node"), "Node is not installed")
class ThePagesOwnCode(unittest.TestCase):
    setUp = page.GenerateBrowserTests.setUp
    part = page.GenerateBrowserTests.part
    run_node = page.GenerateBrowserTests.run_node

    def test_the_line_the_button_and_the_choices(self):
        self.run_node(r"""
const posted=[], said=[]; let answer=null;
async function post(path,body){posted.push([path,body]);if(!answer)throw new Error("Keep or discard the results first.");return answer}
function say(text){said.push(text)} El.prototype.scrollIntoView=function(){said.push("to "+this.id)};
""" + self.part("const esc=", "const short=") + self.part('let updateDo="";', "function fmt(s)") + f"const base={json.dumps(STATE)};" + r"""
const line=()=>$("update-line").textContent, press=()=>$("update-do").textContent, show=change=>updateBlock({...base,...change});
updateBlock(null); assert.ok($("update-area").hidden&&$("update-go").hidden);
show({can:false}); assert.ok($("update-area").hidden);
show({}); assert.ok(!$("update-area").hidden&&$("update-go").hidden);
assert.equal(line(),"This is Roodini 1.0.0."); assert.equal(press(),"Look for a new version");
show({current:true}); assert.equal(line(),"This is Roodini 1.0.0, the newest version.");
show({newest:"1.1.0",news:["<b>New</b>"]});
assert.ok(!$("update-go").hidden&&$("update-go").textContent==="Update to 1.1.0"&&line().includes("PhotoCraft and your pictures stay open."));
assert.ok($("update-news").innerHTML.includes("&lt;b&gt;New")&&press()==="Update now"&&$("update-barbox").hidden);
show({newest:"1.1.0",phase:"loading",done:1,size:4}); assert.equal($("update-bar").style.width,"25%"); assert.equal(press(),"Stop");
show({newest:"1.1.0",phase:"loading",waits:"No connection"}); assert.equal(line(),"No connection. It goes on by itself.");
show({newest:"1.1.0",phase:"trying"}); assert.ok($("update-do").disabled&&!$("update-barbox").hidden);
show({newest:"1.1.0",phase:"ready",auto:true,atEnd:true}); assert.ok(line().endsWith("It is installed when you close PhotoCraft."));
show({newest:"1.1.0",phase:"ready",auto:true}); assert.ok(line().endsWith("stay open."));  // one they went back from
show({}); assert.ok($("update-back").hidden);
show({previous:"0.9.0"}); assert.ok(!$("update-back").hidden&&$("update-back").textContent==="Go back to 0.9.0");
show({previous:"0.9.0",newest:"1.1.0",phase:"loading"}); assert.ok($("update-back").hidden);
show({newest:"1.1.0",last:{ok:false,from:"1.0.0",to:"1.1.0",why:"It is full."}}); assert.equal(line(),"The update to 1.1.0 did not work, so you still have 1.0.0. It is full.");
show({newest:"1.1.0",why:"No."}); assert.equal(line(),"No.");
(async()=>{
  $("update-go").onclick(); assert.deepEqual(said,["to update-area"]);
  await $("update-do").onclick(); assert.deepEqual(posted.pop(),["/api/update",{do:"get"}]);
  assert.equal(said.pop(),"Keep or discard the results first.");
  await $("update-back").onclick(); assert.deepEqual(posted.pop(),["/api/update",{do:"back"}]); said.pop();
  answer={...base,look:false}; $("update-look").checked=false; await $("update-look").onchange();
  assert.deepEqual(posted.pop(),["/api/update",{look:false}]); assert.equal($("update-look").checked,false);
  answer={...base,auto:true}; $("update-auto").checked=true; await $("update-auto").onchange();
  assert.deepEqual(posted.pop(),["/api/update",{auto:true}]); assert.equal($("update-auto").checked,true);
})().catch(e=>{console.error(e);process.exitCode=1});
""")

    def test_what_the_script_uses_is_on_the_page(self):
        for name in ("area", "line", "news", "barbox", "bar", "do", "back", "look", "auto", "go"):
            self.assertEqual(self.html.count(f'id="update-{name}"'), 1, name)


if __name__ == "__main__":
    unittest.main()
