import base64, hashlib, json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import cloud_assets as c

class ContractTests(unittest.TestCase):
    def test_seed(self):
        d=c.library()
        self.assertGreaterEqual(len(d["assets"]),66)
        self.assertEqual(len(c.read(c.C/"seed.json")["assets"]),66)
        self.assertEqual(len(c.read(c.C/"seed.json")["pictures"]),28)
        self.assertEqual(len(d["index"]),65)
        self.assertEqual(len({x["id"] for x in d["assets"]}),len(d["assets"]))
    def test_audio_identity(self):
        self.assertEqual(c.audio_key("Hello",c.VOICES[0]),c.audio_key("Hello",c.VOICES[0]))
        self.assertNotEqual(c.audio_key("Hello",c.VOICES[0]),c.audio_key("Hello",c.VOICES[1]))
        self.assertNotEqual(c.audio_key("Hello",c.VOICES[0]),c.audio_key("hello",c.VOICES[0]))
    def test_invalid_cache(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"x.mp3";m=p.with_suffix(".json");p.write_bytes(b"fake")
            c.write(m,{"key":"k","audio_sha256":"wrong","duration_seconds":1})
            self.assertFalse(c.checked_audio(p,m,"k"))
    def test_diagram_identity(self):
        d=c.library()
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"a.png";q=Path(t)/"b.png";invalid=Path(t)/"invalid.png"
            for id,k in c.DIAGRAM_KEYS.items():
                a=next(x for x in d["assets"] if x["id"]==id)
                self.assertEqual(c.image_key(a),k)
                self.assertTrue(c.render_diagram(id,k,p))
                self.assertTrue(c.render_diagram(id,k,q))
                self.assertEqual(p.read_bytes(),q.read_bytes())
                self.assertEqual(c.image_bytes(p),"png")
                self.assertFalse(c.render_diagram(id,"wrong",invalid))
                self.assertFalse(invalid.exists())
    def test_reading_default_and_original_artwork(self):
        import subprocess
        src=(c.ROOT/"index.html").read_text(encoding="utf-8")
        self.assertIn("let readingMode=true;",src)
        self.assertIn('id="ww4Practice" hidden',src)
        self.assertIn('id="ww4ReadMode" type="button" aria-pressed="true"',src)
        self.assertIn("if(!readingMode&&asset?.id===id",src)
        d=c.library()
        # Execute the actual renderer with a small DOM harness, not a reimplementation.
        code=src[src.index("function highlight("):src.index("const relationTargets=")]
        code+=src[src.index("function renderReading()"):src.index("function render(){if(!asset)")]
        harness=r"""
class Element {
 constructor(tag){this.tag=tag;this.children=[];this.hidden=false;this.classList={toggle(){}};this.textContent='';}
 append(...nodes){this.children.push(...nodes)}
 replaceChildren(...nodes){this.children=nodes}
 setAttribute(k,v){this[k]=v}
 addEventListener(){}
}
const nodes=new Map(), E=id=>{if(!nodes.has(id))nodes.set(id,new Element('root'));return nodes.get(id)};
const document={createElement:t=>new Element(t),createTextNode:t=>t};
const D=DATA, groups=new Map();for(const a of D.assets){if(!groups.has(a.word))groups.set(a.word,[]);groups.get(a.word).push(a)}
let readingMode=true,asset;
function flat(n){return [n,...(n.children||[]).flatMap(flat)]}
function assert(ok,msg){if(!ok)throw Error(msg)}
for(const [word,rows] of groups){
 asset=rows[0];renderReading();
 assert(!E('ww4Reading').hidden&&E('ww4Practice').hidden,word+': reading must be default');
 const all=flat(E('ww4Works')), images=all.filter(n=>n.tag==='img');
 const posters=[...new Set(rows.filter(a=>a.poster&&D.pictures[a.poster]).map(a=>D.pictures[a.poster]))];
 for(const p of posters)assert(images.filter(i=>i.src===p).length===1,word+': original full work missing or duplicated');
 const content=n=>typeof n==='string'?n:n.children.length?n.children.map(content).join(''):n.textContent;
 const sentences=all.filter(n=>n.className==='ww-reference').map(content);
 for(const a of rows)assert(sentences.includes(a.sentence),word+': original sentence changed or absent');
}
asset=groups.get('get')[0];renderReading();
const getImages=flat(E('ww4Works')).filter(n=>n.tag==='img');
assert(getImages.some(i=>i.src===D.pictures['get_three_everyday_meanings.png']),'GET complete original missing');
readingMode=false;renderReading();assert(E('ww4Reading').hidden&&!E('ww4Practice').hidden,'practice toggle failed');
"""
        js="const DATA="+json.dumps(d,ensure_ascii=True)+";\n"+code+"\n"+harness
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"reading.js";p.write_text(js,encoding="utf-8")
            subprocess.run(["node",str(p)],check=True)
    def test_no_paid_default(self):
        c.generate_images({},0)
    def test_build(self):
        with tempfile.TemporaryDirectory() as t:
            dest=Path(t)/"dist";c.build(dest);idx=c.read(dest/"resource-index.json")
            self.assertGreaterEqual(idx["courses"],66)
            self.assertEqual(idx["audio_capacity"],idx["courses"]*15)
            self.assertGreaterEqual(idx["images_ready"],20)
            self.assertTrue((dest/"library.js").is_file())
            self.assertTrue((dest/"audio-index.js").is_file())
            self.assertTrue((dest/"resources.html").is_file())
            tasks={a["id"]:a for a in idx["image_tasks"]}
            for id,k in c.DIAGRAM_KEYS.items():
                if (c.C/"approvals"/(id+".json")).exists() or (c.OUT/"images"/(k+".json")).exists(): continue
                a=tasks[id]
                self.assertEqual(a["status"],"candidate")
                self.assertTrue(a["candidate"].endswith("-diagram.png"))
                self.assertEqual(c.sha((dest/a["candidate"]).read_bytes()),a["sha256"])
                self.assertFalse(next(r["image"] for r in idx["rows"] if r["id"]==id))
            for rel in c.read(c.C/"seed.json")["pictures"].values():
                raw=base64.b64decode((c.C/"image-seed"/(Path(rel).name+".b64")).read_text().strip())
                self.assertEqual((dest/rel).read_bytes(),raw)
if __name__=="__main__": unittest.main()
