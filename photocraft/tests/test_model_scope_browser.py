# SPDX-License-Identifier: Apache-2.0
"""Exercise the shipped model scope controls in a minimal, offline browser fixture."""

import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT.parent / "gimp-openfill")]
try:
    from openfill_photocraft import web
finally:
    del sys.path[:3]


@unittest.skipUnless(shutil.which("node"), "JavaScript tests use Node.js")
class ModelScopeBrowserTests(unittest.TestCase):
    def test_all_per_mode_is_local_only_and_recovers_after_failed_write(self):
        page = (web.STATIC / "index.html").read_text("utf8")
        local = page[page.index('id="local-library"') : page.index('id="available"')]
        self.assertIn('type="checkbox" id="all-per-mode"', local)
        script = page[page.index("function mnote(") : page.index('$("save-token").onclick=')]
        run = subprocess.run(
            ["node", "-"],
            input=f"{PRELUDE}\n{script}\n{EXERCISE}",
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
const nodes = {}, $ = id => nodes[id] ??= {querySelectorAll:()=>[]};
const document = {body:{}, activeElement:null, querySelectorAll:()=>[]};
const esc = v=>String(v), detail = r=>r.name, svg = ()=>"", layout = {collapsed:[]};
function fillSelect(){} function tipSelects(){} function applyTips(){}
let mode="generate", inventoryReady=false, backendSource="", models=[], removalScenes=[], autoEdit;
let generateDefault, generateNone, modelTips, generateTips, writes=[], fail=false;
const row = id=>({id,name:id,installed:true,runnable:true,supportedModes:["generate","edit"]});
let current = [
  {...row("prior"),visibleModes:[]}, {...row("hidden"),visible:false,supportedModes:["remove"]},
  {...row("component"),runnable:false}, {...row("download"),installed:false},
  {...row("legacy"),supportedModes:[]}, row("cloud:other:model")
];
const get=async()=>({rows:JSON.parse(JSON.stringify(current))});
async function post(path,data) {
  writes.push([path,data]);
  if(fail) throw new Error("No write access");
  if(path==="/api/models/visibility") { current[0].visibleModes = null; return; }
  for(const r of current) if(Object.hasOwn(data.models, r.id)) r.visibleModes = data.perMode ? [] : null;
}
"""

EXERCISE = r"""
(async()=>{
  await loadModels();
  const input = $("all-per-mode");
  assert(!input.disabled && !input.checked && input.indeterminate);
  input.checked=true;
  const pending=input.onchange();
  assert(input.disabled && $("installed").inert);
  await input.onchange();
  await pending;
  const eligible={prior:["generate","edit"],hidden:["remove"]};
  assert.deepEqual(writes,[["/api/models/visibility-all",{perMode:true,models:eligible}]]);
  assert(input.checked && !input.indeterminate && !input.disabled && !$("installed").inert);
  assert.equal($("mnote").hidden,true);
  fail=true;
  input.checked=false;
  await input.onchange();
  assert(input.checked && !input.disabled && !$("installed").inert);
  assert.equal($("mnote").textContent,"No write access");
  fail=false;
  const group = {dataset:{visible:"prior"},querySelectorAll:()=>[]};
  await $("installed").onchange({target:{tagName:"SELECT",closest:()=>group}});
  assert(input.indeterminate && !input.checked && !input.disabled);
  current[0].visibleModes=["generate"];
  await loadModels();
  input.checked=false;
  await input.onchange();
  assert.deepEqual(writes.at(-1),["/api/models/visibility-all",{perMode:false,models:eligible}]);
  assert(!input.checked && !input.indeterminate && !input.disabled);
  current=current.slice(2);
  await loadModels();
  assert(input.disabled && !input.indeterminate && !input.checked);
  await input.onchange();
  assert.equal(writes.length,4);
  console.log("OK");
})().catch(e=>{console.error(e);process.exitCode=1});
"""
