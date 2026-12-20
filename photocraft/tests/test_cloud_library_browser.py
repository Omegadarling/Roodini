# SPDX-License-Identifier: Apache-2.0
"""Run the actual menu and submit handlers in a minimal offline DOM."""

import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT.parent / "gimp-roodini")]
try:
    from roodini_photocraft import web
finally:
    del sys.path[:3]


@unittest.skipUnless(shutil.which("node"), "JavaScript tests use Node.js")
class CloudLibraryBrowserTests(unittest.TestCase):
    def test_manual_choice_is_explicit_scoped_and_revocable(self):
        page = (web.STATIC / "index.html").read_text("utf8")

        def section(start, end):
            begin = page.index(start)
            return page[begin : page.index(end, begin)]

        script = "\n".join(
            [
                PRELUDE,
                section("function fillSelect()", "function setupCard("),
                section("function cloudLibrary()", "function cloudPanel("),  # 0.50: the key dialog became rows
                section('$("model").onchange=', "function seedOf("),
                section("async function start(kind,body)", '$("cancel").onclick='),
                EXERCISE,
            ]
        )
        run = subprocess.run(
            ["node", "-"],
            input=script,
            text=True,
            encoding="utf8",
            capture_output=True,
            timeout=12,
            check=False,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("OK", run.stdout)


PRELUDE = r"""
const assert = require("node:assert/strict");
class Element {
  constructor() { this.dataset={}; this.value=""; this.style={}; this.children=[]; }
  setAttribute(k,v){this[k]=v}
  append(...nodes){this.children.push(...nodes)}
  appendChild(n){this.append(n)}
  replaceChildren(...nodes){this.children=nodes}
  set innerHTML(value){assert.equal(value,"");this.children=[]}
}
class Option extends Element {
  constructor(text,value){super();this.textContent=text;this.value=value}
}
const nodes = {}, $ = id => nodes[id] ??= new Element;
const document = {createElement: () => new Element};
const picker=$("model"), provider=$("model-provider"), list=$("library-models");
let mode="generate", generateId="",generateDefault="",activeId="",autoEdit=false,editAuto=false,
    busy=false, remoteFibo=true, comfy=false, models=[], selectedScene="auto", quickRemove="",
    removal="", lastSeq=0, backendSource="local", sel=true, variations=1, message="";
const local={id:"local",name:"Local",capabilities:["txt2img","fill"]};
const usable=()=>models,referenceLimit=()=>0,autoWaiting=()=>false,referenceBlocked=()=>false;
function drawReferences(){} function updateSize(){} function showRemovalGuide(){}
function removalChoices(){return [["Local", "local"]]}
function say(s){message=s}
// The layer-scope choice adds nothing when its row is not shown (scopeParams in the page).
function scopeParams(){return {}}
const id="cloud:openai:paint";
const state={enabled:false,allow_images:false,providers:{
  openai:{enabled:true,configured:true,name:"OpenAI"},
  openrouter:{enabled:true,configured:true,name:"OpenRouter"},
  anthropic:{name:"Anthropic"}
},models:[
  {name:"Studio",id,provider:"openai",added:false,available:true,modes:[],tasks:["generate","edit","remove"]},
  {name:"Other",id:"cloud:openai:other",provider:"openai",added:false,available:true,modes:[],tasks:["generate"]}
],revision:1,refreshable:["openrouter"]};
const snapshot=()=>JSON.parse(JSON.stringify(state));
const get=async path=>{assert.equal(path,"/api/cloud/models");return snapshot()};
let submissions=[];
async function post(path,body) {
  if (path==="/api/cloud/models") {
    const m=state.models.find(m=>m.id===body.id);
    m.added=!!body.modes.length; m.modes=body.modes; state.revision++;return snapshot();
  }
  submissions.push([path,body]);
}
"""

EXERCISE = r"""
(async()=>{
  await picker.cloud.refresh();
  const values=()=>picker.children.map(e=>e.value);
  const setProvider=v=>{provider.value=v;provider.onchange()};
  const action=()=>list.children[0].children[0].children[1];
  setProvider("anthropic");
  assert.match($("library-access").textContent,/text advice/);
  setProvider("openrouter");
  assert.equal($("library-refresh").hidden,false);
  setProvider("openai");
  assert.equal($("library-refresh").hidden,true);
  assert.equal(list.children.length,2);
  $("library-added").onclick();assert.equal(list.children.length,0);
  $("library-added").onclick();
  $("library-tool").value="remove";$("library-tool").onchange();
  assert.equal(list.children.length,1);
  await action().onclick();assert.deepEqual(state.models[0].modes,["remove"]);
  await action().onclick();
  $("library-tool").value="";$("library-tool").onchange();
  $("library-search").value="paint";$("library-search").oninput();
  assert.equal(list.children.length,1);
  assert.equal(action().textContent,"Add");
  await action().onclick();
  assert.equal(action().textContent,"Remove");
  assert(!values().includes(id));
  state.enabled=true;await picker.cloud.refresh();
  assert(values().includes(id));
  assert.equal(picker.value,"");assert($("go").disabled);
  models=[local];fillSelect();assert.equal(picker.value,"local");
  picker.value=id;await picker.onchange();assert.equal(picker.value,id);
  assert.equal($("manual-cloud-hint").hidden,false);
  mode="remove";fillSelect();assert(!values().includes(id));
  state.allow_images=true;await picker.cloud.refresh();
  assert.equal(picker.value,"local");assert(values().includes(id));
  picker.value=id;await picker.onchange();assert.equal(selectedScene,"");
  variations=2;$("go").onclick();assert.match(message,/one variation/);
  assert.equal(submissions.length,0);
  variations=1;$("go").onclick();
  assert.equal(submissions.length,1);
  assert.equal(submissions[0][0],"/api/fill");
  assert.equal(submissions[0][1].removal,id);
  assert(!("generation_settings" in submissions[0][1]));
  await list.children[0].children[1].children[2].onclick();
  assert(!values().includes(id));assert.equal(picker.value,"");assert($("go").disabled);
  mode="generate";fillSelect();assert.equal(picker.value,id);
  state.enabled=false;await picker.cloud.refresh();
  assert.equal(picker.value,"");assert($("go").disabled);
  $("go").onclick();assert.equal(submissions.length,1);
  await action().onclick();assert.equal(state.models[0].added,false);
  setProvider("");assert.equal($("local-library").hidden,false);
  console.log("OK");
})().catch(e=>{console.error(e);process.exitCode=1});
"""
