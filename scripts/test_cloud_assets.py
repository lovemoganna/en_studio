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
