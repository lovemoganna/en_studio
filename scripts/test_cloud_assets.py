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
    def test_hold_keep_original_scenes(self):
        d=c.library()
        original=c.read(c.C/"lessons"/"hold-keep-original.json")["assets"]
        expected={
            "hold-01":"She held her child's hand as they walked across the busy street on their way to school.",
            "hold-02":"This bottle holds enough water for me to drink during a short walk in the park.",
            "hold-03":"We held a meeting to discuss the problem before deciding what to do about it.",
            "keep-01":"Keep the receipt in a safe place in case you need to return the shoes later.",
            "keep-02":"She kept walking even though it was raining, because she wanted to reach the station before dark.",
            "keep-03":"Please keep the door closed while the baby is sleeping so that the noise outside does not wake her.",
        }
        self.assertEqual({a["id"]:a["sentence"] for a in original},expected)
        rows={a["id"]:a for a in d["assets"] if a["word"] in ("hold","keep")}
        self.assertTrue(set(expected)<=set(rows))
        self.assertEqual({a["word"] for a in original},{"hold","keep"})
        self.assertEqual(len(d["index"]),65)
        tasks=[(id,role) for id,role,_ in c.audio_tasks(d) if id in expected]
        self.assertEqual(set(tasks),{(id,role) for id in expected for role in c.ROLES})
        from PIL import Image
        with tempfile.TemporaryDirectory() as t:
            digests=set()
            for id in expected:
                a=rows[id]
                self.assertEqual(a["sentence"],expected[id])
                self.assertIn("动词用法信息图",a["source"])
                self.assertEqual(c.DIAGRAM_KEYS[id],c.image_key(a))
                p=Path(t)/(id+".png")
                self.assertTrue(c.render_diagram(id,c.image_key(a),p))
                with Image.open(p) as im:
                    self.assertEqual(im.size,(640,400))
                    self.assertNotEqual(im.getextrema(),((255,255),(255,255),(255,255)))
                digests.add(c.sha(p.read_bytes()))
            self.assertEqual(len(digests),6)
    def test_audio_identity(self):
        self.assertEqual(c.audio_key("Hello",c.VOICES[0]),c.audio_key("Hello",c.VOICES[0]))
        self.assertNotEqual(c.audio_key("Hello",c.VOICES[0]),c.audio_key("Hello",c.VOICES[1]))
        self.assertNotEqual(c.audio_key("Hello",c.VOICES[0]),c.audio_key("hello",c.VOICES[0]))
    def test_image_production_priority(self):
        words=["get","go","make","need","out","be"]
        assets=[{"id":id,"word":w,"sentence":s} for id,w,s in [
            ("g1","get","I get it."),("g2","get","I got home."),
            ("go-long","go","I go to work every single morning."),
            ("go-short","go","I go home."),
            ("m1","make","I make tea."),("m2","make","I make dinner."),
            ("n1","need","I need help."),("o1","out","We are out of stock."),
            ("b1","be","Be careful."),("other","despite","Despite the rain.")]]
        d={"index":[{"word":w} for w in words],"assets":assets}
        ready={"g1"}; reviewable={"m1","n1"}
        eligible={a["id"] for a in assets}-ready-reviewable-{"b1"}
        order=[a["id"] for a in c.image_production_order(d,ready,reviewable,eligible)]
        self.assertEqual(order[:2],["go-short","o1"])
        self.assertEqual(set(order),eligible)
        self.assertEqual(len(order),len(set(order)))
        self.assertGreater(order.index("g2"),order.index("o1"))
        self.assertGreater(order.index("m2"),order.index("o1"))
        self.assertNotIn("b1",order)
        self.assertEqual(order[-1],"other")
        self.assertEqual(c.image_production_order(d,ready,reviewable,set()),[])

    def test_story_audio_tasks(self):
        passages=c.story_passages()
        self.assertEqual(len(passages),9)
        tasks=list(c.audio_tasks(c.library()))
        self.assertEqual([(word,txt) for word,role,txt in tasks if role=="story"],list(passages.items()))
        self.assertEqual(len(tasks),len(c.library()["assets"])*3+9)
        self.assertEqual(len({c.audio_key(txt,c.VOICES[0]) for txt in passages.values()}),9)
    def test_concurrent_resource_commit(self):
        import subprocess
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);remote=root/"remote.git";a=root/"a";b=root/"b"
            def git(where,*args):
                return subprocess.run(["git",*args],cwd=where,check=True,capture_output=True,text=True).stdout.strip()
            git(root,"init","--bare","--initial-branch=main",str(remote))
            git(root,"clone",str(remote),str(a))
            def config(p):
                git(p,"config","user.name","QA")
                git(p,"config","user.email","qa@example.invalid")
            config(a)
            (a/"index.html").write_text("base")
            git(a,"add",".");git(a,"commit","-m","base");git(a,"push","origin","main")
            git(root,"clone",str(remote),str(b));config(b)
            (a/"index.html").write_text("concurrent design")
            git(a,"commit","-am","design");git(a,"push","origin","main")
            audio=b/"content"/"cloud-output"/"audio";audio.mkdir(parents=True)
            (audio/"sample.mp3").write_bytes(b"test audio")
            (audio/"sample.json").write_text("{}")
            with patch.object(c,"ROOT",b),patch.object(c,"OUT",audio.parent):
                c.commit_paths([audio/"sample.mp3",audio/"sample.json"],"audio: add verified sample")
            self.assertEqual((b/"index.html").read_text(),"concurrent design")
            self.assertEqual(git(b,"rev-parse","HEAD"),git(b,"ls-remote","origin","refs/heads/main").split()[0])
            git(a,"pull","--ff-only")
            remote_audio=a/"content"/"cloud-output"/"audio"/"sample.mp3"
            remote_audio.write_bytes(b"remote change")
            git(a,"commit","-am","remote change");git(a,"push","origin","main")
            (audio/"sample.mp3").write_bytes(b"local conflicting change")
            with patch.object(c,"ROOT",b),patch.object(c,"OUT",audio.parent):
                with self.assertRaises(subprocess.CalledProcessError):
                    c.commit_paths([audio/"sample.mp3"],"audio: add verified sample")
            self.assertEqual(git(a,"rev-parse","HEAD"),git(b,"ls-remote","origin","refs/heads/main").split()[0])
            self.assertEqual((audio/"sample.mp3").read_bytes(),b"local conflicting change")
    def test_learning_queue_contract(self):
        import subprocess
        src=(c.ROOT/"index.html").read_text(encoding="utf-8")
        code=src[src.index("function learningTarget("):src.index("async function openLearning(")]
        js=code+r"""
const rows=['new','partial','later','older','pending','done'].map(id=>({id}));
const states=new Map([
 ['partial',{phase:2,cycle:[{}],history:[]}],
 ['later',{phase:4,due:90,history:[{}]}],
 ['older',{phase:4,due:10,history:[{}]}],
 ['pending',{phase:3,pendingAssessment:true,cycle:[{}],history:[]}],
 ['done',{phase:4,due:1000,history:[{}]}]
]);
function assert(ok,msg){if(!ok)throw Error(msg)}
const t=100;
assert(learningTarget(rows,states,t).reason==='assessment','pending self-assessment first');
states.set('pending',{phase:4,due:1000,history:[{}]});
assert(learningTarget(rows,states,t).a.id==='older','oldest due first');
assert(learningTarget(rows,states,t,'older').a.id==='later','explicit exclusion respected');
states.set('older',{phase:4,due:1000,history:[{}]});
states.set('later',{phase:4,due:1000,history:[{}]});
assert(learningTarget(rows,states,t).a.id==='partial','resume before new');
states.set('partial',{phase:4,due:1000,history:[{}]});
assert(learningTarget(rows,states,t).a.id==='new','new available');
states.set('new',{phase:4,due:1000,history:[{}]});
assert(learningTarget(rows,states,t)===null,'nothing due must not start arbitrary exercise');
"""
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"learning.js";p.write_text(js,encoding="utf-8")
            subprocess.run(["node",str(p)],check=True)
    def test_practice_cue_fallback(self):
        import subprocess
        src=(c.ROOT/"index.html").read_text(encoding="utf-8")
        code=src[src.index("function renderPracticeCue("):src.index("function render(){if(!asset)")]
        js=r"""
class Element {
 constructor(){this.children=[];this.hidden=false;this.textContent='';this._html='';}
 replaceChildren(){this.children=[];this._html='';}
 append(n){this.children.push(n);}
 contains(n){return this.children.includes(n);}
 set innerHTML(v){this.children=[];this._html=v;}
 get innerHTML(){return this._html;}
}
class Image {addEventListener(name,fn){if(name==='error')this.fail=fn;}}
const root=new Element(),heading=new Element(),label=new Element();
const E=id=>({'ww4Cue':root,'ww4Heading':heading,'ww4ArtLabel':label}[id]);
const D={pictures:{good:'valid.png',other:'other.png'}};
const diagram=nodes=>'diagram:'+nodes[0][1];
function ok(v,m){if(!v)throw Error(m);}
"""+code+r"""
const a={cue_image:'good',art_status:'approved',nodes:[['doc','fallback']]};
renderPracticeCue(a,2);
ok(!root.hidden&&root.children[0].src==='valid.png'&&label.textContent==='已验收资源','valid image');
const first=root.children[0];first.fail();
ok(!root.hidden&&root.innerHTML==='diagram:fallback'&&label.textContent.includes('非正式情境图'),'network error diagram fallback');
renderPracticeCue({cue_image:'missing',nodes:a.nodes},2);
ok(!root.hidden&&root.innerHTML==='diagram:fallback','missing index falls back');
renderPracticeCue({cue_image:'missing'},2);
ok(root.hidden&&heading.textContent==='按情境说英语'&&!label.hidden,'missing image text fallback');
renderPracticeCue({cue_image:'good'},2);
root.children[0].fail();
ok(root.hidden&&heading.textContent==='按情境说英语','failed image text fallback');
renderPracticeCue(a,2);const stale=root.children[0];
renderPracticeCue({cue_image:'other',art_status:'existing'},2);stale.fail();
ok(root.children[0].src==='other.png'&&label.textContent==='原作品','stale error cannot replace current cue');
const previous=root.children[0];label.textContent='transfer';renderPracticeCue(a,3);previous.fail();
ok(root.hidden&&root.children.length===0&&label.textContent==='transfer','late failure cannot affect transfer');
heading.textContent='先试说';renderPracticeCue({},0);
ok(root.hidden&&heading.textContent==='先试说','initial attempt heading preserved');
"""
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"cue.js";p.write_text(js,encoding="utf-8")
            subprocess.run(["node",str(p)],check=True)
    def test_reading_evidence_export(self):
        import subprocess
        src=(c.ROOT/"index.html").read_text(encoding="utf-8")
        code=src[src.index("const RETENTION_DELAY_MS="):src.index("function renderSemanticDepth(")]
        self.assertIn("readingChecks:exportReadingChecks(safeLocal,Date.now())",src)
        js=r"""
const semanticDepth={get:{checks:[{q:'Question A'},{q:'Question B'}]},take:{checks:[{q:'Question C'},{q:'Question D'}]},make:{checks:[{q:'Question E'},{q:'Question F'}]}};
const retentionChecks={get:{q:'New situation'},take:{q:'Different situation'},make:{q:'Recall'}};
function ok(v,m){if(!v)throw Error(m);}
"""+code+r"""
const start=Date.parse('2026-01-01T00:00:00Z'),iso=x=>new Date(x).toISOString();
const first={correct:false,at:iso(start)},second={correct:true,at:iso(start+1000)};
const key=w=>'ww:reading-check:v1:'+w;
const store=new Map([[key('get'),JSON.stringify({0:first,1:second,retention:{correct:false,at:iso(start+86401000)},audio:'private',unknown:'discard'})],[key('take'),JSON.stringify({0:first})],[key('make'),'{bad json'],[key('unknown'),JSON.stringify({0:first})]]);
const read=k=>store.get(k), results=exportReadingChecks(read,start+86402000);
ok(results.length===2,'only known valid reading records');
const [a,b]=results;
ok(a.word==='get'&&a.initial.length===2&&a.initial[0].correct===false&&a.initial[1].correct===true,'preserve first answers');
ok(a.initial[0].question==='Question A'&&a.initial[0].at===first.at,'question and time');
ok(a.delayed.state==='recorded'&&a.delayed.correct===false&&a.delayed.question==='New situation','preserve incorrect delayed first answer');
ok(a.delayed.dueAt===iso(start+86401000),'due after second initial answer');
ok(b.initial.length===1&&b.delayed.state==='not-started','partial baseline stays partial');
ok(!JSON.stringify(results).includes('private')&&!JSON.stringify(results).includes('discard'),'no unrelated stored data');
store.set(key('get'),JSON.stringify({0:first,1:second,retention:{correct:true,at:iso(start+2000)}}));
ok(exportReadingChecks(read,start+3000)[0].delayed.state==='waiting','premature delayed result ignored');
ok(exportReadingChecks(read,start+86402000)[0].delayed.state==='due','eligible without valid delayed answer');
ok(exportReadingChecks(()=>null,start).length===0,'empty storage');
ok(exportReadingChecks(()=>{throw Error('blocked');},start).length===0,'unavailable storage');
ok(readingRecallQueue(read,start+3000).length===0,'no premature due recall');
ok(readingRecallQueue(read,start+86402000).map(r=>r.word).join(',')==='get','exclude partial and malformed histories');
store.set(key('take'),JSON.stringify({0:{correct:true,at:iso(start-3000)},1:{correct:false,at:iso(start-2000)}}));
ok(readingRecallQueue(read,start+86402000).map(r=>r.word).join(',')==='take,get','oldest due first');
store.set(key('take'),JSON.stringify({0:{correct:true,at:iso(start-3000)},1:{correct:false,at:iso(start-2000)},retention:{correct:false,at:iso(start+86402000)}}));
ok(readingRecallQueue(read,start+86402000).map(r=>r.word).join(',')==='get','answered recall removed even if incorrect');
ok(readingRecallQueue(()=>null,start).length===0,'empty queue');
"""
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"reading_export.js";p.write_text(js,encoding="utf-8")
            subprocess.run(["node",str(p)],check=True)
    def test_weaving_lesson_contract(self):
        import subprocess
        src=(c.ROOT/"index.html").read_text(encoding="utf-8")
        code=src[src.index("const weaveLessons="):src.index("function renderWeaving(")]
        self.assertIn("weavingAttempts:readWeaveRecords(safeLocal)",src)
        d=c.library()
        ids={a["id"] for a in d["assets"]}
        js="const ids=new Set("+json.dumps(sorted(ids))+");\n"+code+r"""
function ok(v,m){if(!v)throw Error(m);}
ok(weaveLessons.map(l=>l.word).sort().join(',')==='get,hold,keep,make,take','five distinct core verbs');
ok(weaveLessons.every(l=>ids.has(l.source)),'all five original source IDs resolve');
ok(weaveLessons.every(l=>l.model&&l.expanded&&l.guided&&l.hint&&l.guidedExample&&l.task&&l.sample&&l.check),'complete three-stage practice');
ok(weaveLessons.every(l=>l.task!==l.guided&&l.sample!==l.guidedExample&&l.model!==l.expanded),'distinct guided and independent tasks');
ok(weaveLessons.find(l=>l.word==='hold').source==='hold-01'&&weaveLessons.find(l=>l.word==='keep').source==='keep-03','restored independent sources');
const raw={take:{result:'said',at:'2026-01-01T00:00:00Z',audio:'private'},get:{result:'stuck',at:'2026-01-02T00:00:00Z'},make:{result:'passed',at:'2026-01-01'},keep:{result:'said',at:'invalid'},unknown:{result:'said',at:'2026-01-01'}};
const records=readWeaveRecords(k=>JSON.stringify(raw));
ok(Object.keys(records).sort().join(',')==='get,take','only valid known first attempts');
ok(records.get.result==='stuck'&&records.take.result==='said','stuck is not proficiency');
ok(!JSON.stringify(records).includes('private'),'no extraneous data exported');
ok(Object.keys(readWeaveRecords(()=>'{bad')).length===0,'invalid storage');
ok(Object.keys(readWeaveRecords(()=>{throw Error('blocked');})).length===0,'unavailable storage');
"""
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"weaving.js";p.write_text(js,encoding="utf-8")
            subprocess.run(["node",str(p)],check=True)
    def test_cross_weave_contract(self):
        import subprocess
        src=(c.ROOT/"index.html").read_text(encoding="utf-8")
        code=src[src.index("const crossWeaveTasks="):src.index("function renderCrossWeaving(")]
        ids={a["id"] for a in c.library()["assets"]}
        self.assertIn("crossWeavingAttempts:readCrossWeaveRecords(safeLocal)",src)
        js="const ids=new Set("+json.dumps(sorted(ids))+");\n"+code+r"""
function ok(v,m){if(!v)throw Error(m);}
ok(crossWeaveTasks.map(t=>t.id).sort().join(',')==='learning,travel,work','distinct situations');
ok(crossWeaveTasks.every(t=>t.sources.length>=3&&t.sources.every(id=>ids.has(id))),'real original source links');
ok(new Set(crossWeaveTasks.flatMap(t=>t.sources.map(s=>s.split('-')[0]))).size===5,'all five verbs');
ok(crossWeaveTasks.every(t=>t.criteria.length===3&&t.model!==t.expanded&&t.guided!==t.task&&t.sample!==t.guidedExample),'scaffold and three concrete goals');
const at='2026-01-01T00:00:00Z';
const raw={travel:{result:'said',at,checks:[true,false,true],audio:'private'},work:{result:'stuck',at,checks:[false,false,false]},learning:{result:'stuck',at,checks:[true,false,false]},unknown:{result:'said',at,checks:[true,true,true]}};
const r=readCrossWeaveRecords(()=>JSON.stringify(raw));
ok(Object.keys(r).sort().join(',')==='travel,work','reject inconsistent and unknown evidence');
ok(r.travel.checks.filter(Boolean).length===2&&r.work.checks.every(x=>!x),'preserve self-assessed goals');
ok(!JSON.stringify(r).includes('private'),'exclude extraneous data');
ok(!Object.keys(readCrossWeaveRecords(()=>JSON.stringify({travel:{result:'said',at,checks:[true]}}))).length,'reject incomplete checklist');
ok(!Object.keys(readCrossWeaveRecords(()=>JSON.stringify({travel:{result:'said',at,checks:[true,1,false]}}))).length,'reject nonboolean checks');
ok(!Object.keys(readCrossWeaveRecords(()=>'{bad')).length,'corrupt storage');
ok(!Object.keys(readCrossWeaveRecords(()=>{throw Error('blocked');})).length,'unavailable storage');
"""
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"cross-weave.js";p.write_text(js,encoding="utf-8")
            subprocess.run(["node",str(p)],check=True)
    def test_wiki_navigation_contract(self):
        import subprocess
        src=(c.ROOT/"index.html").read_text(encoding="utf-8")
        code=src[src.index("function wikiSearch("):src.index("let wikiRouted=")]
        assets=c.library()["assets"]
        js="const rows="+json.dumps(assets,ensure_ascii=False)+";\n"+code+r"""
function ok(v,m){if(!v)throw Error(m);}
const lookup=new Map(rows.map(a=>[a.id,a])),groups=new Map();
for(const a of rows){if(!groups.has(a.word))groups.set(a.word,[]);groups.get(a.word).push(a);}
ok(wikiSearch(rows,'').length===0,'blank search');
ok(wikiSearch(rows,'  HOLD  ')[0].word==='hold','word matches first');
ok(wikiSearch(rows,'hold a meeting')[0].id==='hold-03','phrase search');
ok(wikiSearch(rows,'busy street').some(a=>a.id==='hold-01'),'sentence search');
ok(wikiSearch(rows,'retain-this-nonexistent-phrase').length===0,'empty search results');
ok(wikiSearch(rows,'keep').some(a=>a.id==='keep-03'),'new word discoverable');
ok(wikiSearch(rows,'GET').every(a=>lookup.has(a.id)),'results use actual published lesson IDs');
for(const a of rows)ok(wikiScene(wikiHash(a.id),lookup)===a.id,'all stable scene routes round trip');
ok(wikiScene('#scene=nonexistent',lookup)===null&&wikiScene('#scene=%zz',lookup)===null&&wikiScene('#other',lookup)===null,'invalid routes rejected');
const edges=[['hold-03','make-02','meeting versus decision'],['hold-01','take-01','holding versus carrying'],['hold-03','make-02','duplicate'],['hold-01','missing','missing']];
ok(wikiRelations('hold',groups,lookup,edges).map(x=>x.target).join(',')==='make-02,take-01','article-wide links, dedup and filter missing');
ok(wikiRelations('make',groups,lookup,edges).some(x=>x.target==='hold-03'),'reverse link');
ok(wikiRelations('take',groups,lookup,edges).some(x=>x.target==='hold-01'),'reverse link from other scene');
"""
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"wiki-navigation.js";p.write_text(js,encoding="utf-8")
            subprocess.run(["node",str(p)],check=True)
    def test_complete_scene_entry(self):
        import subprocess
        src=(c.ROOT/"index.html").read_text(encoding="utf-8")
        code=src[src.index("function sceneReadiness("):src.index("async function openLearning(")]
        js=r"""
const rows=[
{id:'text',word:'w'},{id:'partial',word:'w'},{id:'audio',word:'w'},
{id:'candidate',word:'w',cue_image:'candidate',art_status:'candidate'},
{id:'image',word:'w',cue_image:'approved',art_status:'approved'},
{id:'full',word:'w',cue_image:'approved',art_status:'approved'},
{id:'poster',word:'w',cue_image:'poster',poster:'p'}];
const D={pictures:{candidate:'x',approved:'y',poster:'z'}},groups=new Map([['w',rows]]);
let asset=null;
const resolvePublishedVoice=(id,role)=>(id==='partial'&&role==='sentence'||['audio','full','candidate','poster'].includes(id))?'voice':null;
"""+code+r"""
function ok(v,m){if(!v)throw Error(m)}
const score=a=>sceneReadiness(a).score;
ok(score(rows[0])===1,'text only');ok(score(rows[1])===2,'partial audio');ok(score(rows[2])===3,'audio only');
ok(!sceneReadiness(rows[3]).image&&score(rows[3])===3,'candidate not approved');
ok(score(rows[4])===2,'image only');ok(score(rows[5])===4,'complete');ok(score(rows[6])===4,'original poster');
ok(wordEntry('w').id==='full','new word best scene');asset=rows[1];ok(wordEntry('w').id==='partial','preserve current scene');asset=null;
ok(learningTarget(rows,new Map(),100,null,score).a.id==='full','fresh best');
ok(learningTarget(rows,new Map(),100,'full',score).a.id==='poster','exclude current');
ok(learningTarget(rows,new Map([['text',{phase:3,pendingAssessment:true,cycle:[],history:[]}]]),100,null,score).a.id==='text','assessment first');
ok(learningTarget(rows,new Map([['text',{phase:4,due:10,history:[{}]}]]),100,null,score).a.id==='text','due first');
ok(learningTarget(rows,new Map([['text',{phase:2,cycle:[{}],history:[]}]]),100,null,score).a.id==='text','resume first');
ok(learningTarget(rows,new Map(),100).a.id==='text','default order stable');
"""
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"readiness.js";p.write_text(js,encoding="utf-8")
            subprocess.run(["node",str(p)],check=True)
    def test_batch_approval_records(self):
        d=c.library()
        choices=[a for a in d["assets"] if a["id"] in c.BATCH_RECIPES]
        self.assertEqual(len(choices),72)
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            a,b=choices[:2]
            def rec(a):
                return {"id":a["id"],"image_key":c.image_key(a),"source":"candidate","sha256":"a"*64,"approved":True}
            single=root/"approvals"/(a["id"]+".json")
            batch=root/"approval-batches"/"checked.json"
            c.write(single,rec(a))
            c.write(batch,{"schema":1,"approvals":[rec(b)]})
            self.assertEqual(c.approval_records(d,root),{a["id"]:rec(a),b["id"]:rec(b)})
            for bad in ([rec(a)],[rec(b),rec(b)],[dict(rec(b),approved=False)],[dict(rec(b),sha256="invalid")],[dict(rec(b),image_key="wrong")],[dict(rec(b),id="unknown-id")],[dict(rec(b),source="unknown")],[]):
                c.write(batch,{"schema":1,"approvals":bad})
                with self.assertRaises(ValueError):
                    c.approval_records(d,root)
            c.write(batch,{"schema":2,"approvals":[rec(b)]})
            with self.assertRaises(ValueError):
                c.approval_records(d,root)
    def test_remaining_candidates_have_unique_renders(self):
        d=c.library()
        ids={a["id"] for a in d["assets"]}
        self.assertEqual(len(c.BATCH_RECIPES),72)
        self.assertTrue(set(c.BATCH_RECIPES)<=ids)
        digests=set()
        from PIL import Image
        with tempfile.TemporaryDirectory() as t:
            for id in c.BATCH_RECIPES:
                file=Path(t)/(id+".png")
                self.assertTrue(c.render_diagram(id,c.DIAGRAM_KEYS[id],file))
                with Image.open(file) as im:
                    self.assertEqual(im.size,(640,400))
                    self.assertNotEqual(im.getextrema(),((255,255),(255,255),(255,255)))
                digests.add(c.sha(file.read_bytes()))
        self.assertEqual(len(digests),72)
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
        self.assertNotIn("readingMode",src)
        self.assertNotIn('id="ww4Practice" hidden',src)
        self.assertIn('class="ww-layout ww-parallel ww-immersion-first"',src)
        self.assertIn('data-practice-open="false"',src)
        self.assertIn('id="wwImmersionToggle"',src)
        self.assertIn('id="ww4Practice" class="ww-card ww-practice-card"',src)
        self.assertIn("if(asset?.id===id&&phase===3",src)
        d=c.library()
        # Execute the actual renderer with a small DOM harness, not a reimplementation.
        code=src[src.index("function highlight("):src.index("const relationTargets=")]
        code+=src[src.index("const semanticDepth="):src.index("function render(){if(!asset)")]
        code+=src[src.index("function voiceCoverage("):src.index("function activeVoiceRole(")]
        code+=src[src.index("function latestPracticeAudio("):src.index("function button(label,fn") ]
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
const D=DATA, byId=new Map(D.assets.map(a=>[a.id,a])), groups=new Map();for(const a of D.assets){if(!groups.has(a.word))groups.set(a.word,[]);groups.get(a.word).push(a)}
let asset;
const opt=(select,value,label)=>{const o=document.createElement('option');o.value=value;o.textContent=label;select.append(o)};
const safeLocal=()=>null, currentVoice=()=> 'Jenny',neuralRoles={Ava:'Ava · US',Jenny:'Jenny · US'};
const voiceURL=(id,role,v)=>id==='poster-get-01'&&role==='sentence'&&v==='Ava'?'media/audio/test.mp3':'';
function flat(n){return [n,...(n.children||[]).flatMap(flat)]}
function assert(ok,msg){if(!ok)throw Error(msg)}
for(const [word,rows] of groups){
 asset=rows[0];renderReading();
 assert(!E('ww4Reading').hidden&&!E('ww4Practice').hidden,word+': both panes must remain visible');
 const all=flat(E('ww4Works')), images=all.filter(n=>n.tag==='img');
 const posters=[...new Set(rows.filter(a=>a.poster&&D.pictures[a.poster]).map(a=>D.pictures[a.poster]))];
 for(const p of posters)assert(all.filter(i=>i.tag==='a'&&i.href===p).length===1,word+': original full work link missing or duplicated');
 assert(!images.some(i=>posters.includes(i.src)),word+': full poster must not be the reading body');
 for(const a of rows.filter(a=>a.poster&&a.cue_image&&D.pictures[a.cue_image])){const card=all.find(n=>n.id==='ww-read-'+a.id);assert(card&&flat(card).some(n=>n.tag==='img'&&n.src===D.pictures[a.cue_image]),a.id+': semantic illustration missing');}
 const content=n=>typeof n==='string'?n:n.children.length?n.children.map(content).join(''):n.textContent;
 const sentences=all.filter(n=>n.className==='ww-reference').map(content);
 for(const a of rows)assert(sentences.includes(a.sentence),word+': original sentence changed or absent');
}
asset=groups.get('get')[0];renderReading();
const getAll=flat(E('ww4Works'));
assert(Object.keys(semanticDepth).sort().join(',')==='do,get,give,go,have,make,put,set,take','nine priority words');
assert(Object.values(semanticDepth).reduce((n,l)=>n+l.groups.length,0)===46,'semantic coverage');
assert(Object.values(semanticDepth).reduce((n,l)=>n+l.checks.length,0)===18,'new context checks');
assert(Object.values(semanticDepth).every(l=>l.story.length===4&&l.story.every(s=>s.length>25)),'complete connected passages');
for(const [word,lesson] of Object.entries(semanticDepth)){
 const ids=lesson.groups.flatMap(g=>g[2]);
 assert(new Set(ids).size===ids.length,'duplicate reference '+word);
 assert(ids.every(id=>byId.get(id)?.word===word),'broken semantic reference '+word);
 assert(lesson.groups.every(g=>g[0].length>0&&g[1].length>20&&g[2].length>0),'missing construction detail '+word);
 assert(lesson.checks.every(q=>q.answer>=0&&q.answer<q.options.length&&new Set(q.options).size===q.options.length),'invalid comprehension check');
}
assert(!E('wwSemanticMap').hidden&&!E('wwDepth').hidden,'GET depth unavailable');
assert(Object.keys(retentionChecks).sort().join(',')===Object.keys(semanticDepth).sort().join(','),'nine independent retention prompts');
for(const [word,q] of Object.entries(retentionChecks)){assert(!semanticDepth[word].checks.some(old=>old.q===q.q)&&q.options.length===3&&q.options[q.answer],'distinct delayed item '+word);}
const start=Date.parse('2026-01-01T00:00:00Z'), later=start+1000;
const h={0:{correct:true,at:new Date(start).toISOString()},1:{correct:false,at:new Date(later).toISOString()}};
assert(retentionState({},start).state==='not-started','incomplete initial checks');
assert(retentionState({0:h[0]},start+RETENTION_DELAY_MS).state==='not-started','one baseline answer insufficient');
assert(retentionState(h,later+RETENTION_DELAY_MS-1).state==='waiting','cannot unlock early');
assert(retentionState(h,later+RETENTION_DELAY_MS).state==='due','unlock at 24h after second answer');
assert(retentionState({...h,retention:{correct:false,at:new Date(later+RETENTION_DELAY_MS).toISOString()}},later+RETENTION_DELAY_MS).state==='recorded','preserve incorrect first delayed answer');
assert(retentionState({...h,retention:{correct:true,at:new Date(later).toISOString()}},later+RETENTION_DELAY_MS).state==='due','ignore premature retention record');
assert(resolveStoryVoice('get','Jenny')===null,'no unpublished story voice');
globalThis.window={WW_STORY_AUDIO:{'get|Ava':'media/audio/story.mp3'}};
assert(resolveStoryVoice('get','Jenny')==='Ava','published story voice fallback');
renderReading();
assert(flat(E('wwDepth')).some(n=>n.textContent==='▶ Listen to the passage'),'published story control');
assert(resolveStoryVoice('take','Jenny')===null,'no cross-word audio fallback');
delete globalThis.window;
const testRows=[{word:'a',id:'a1'},{word:'b',id:'b1'},{word:'c',id:'c1'}];
const ready=a=>a.word!=='b';
assert(nextIllustratedWord(testRows,'a',ready).id==='c1','skip incomplete reading group');
assert(nextIllustratedWord(testRows,'c',ready).id==='a1','cycle illustrated groups');
assert(nextIllustratedWord(testRows,'b',ready).id==='a1','leave text-only group');
assert(nextIllustratedWord(testRows,'a',a=>a.word==='a')===null,'no other group');
assert(nextIllustratedWord(testRows,'a',()=>false)===null,'no resources');
assert(getAll.some(i=>i.tag==='a'&&i.href===D.pictures['get_three_everyday_meanings.png']),'GET complete original link missing');
const first=flat(getAll.find(n=>n.id==='ww-read-poster-get-01'));
assert(first.some(n=>n.textContent==='▶ Ava 朗读')&&first.some(n=>n.textContent==='0.75× 慢读')&&first.some(n=>n.textContent?.includes('Jenny 尚未发布')),'explicit alternate voice missing');
const second=flat(getAll.find(n=>n.id==='ww-read-poster-get-02'));
assert(second.some(n=>n.textContent==='原句语音尚未发布。')&&!second.some(n=>n.textContent==='▶ 朗读'),'missing audio must not be advertised');
assert(E('ww4Works')['data-size']==='normal','reading font default');
assert(resolvePublishedVoice('poster-get-01','sentence','Jenny')==='Ava','missing preferred voice should resolve to published voice');
assert(resolvePublishedVoice('poster-get-02','sentence','Jenny')===null,'no published audio must remain unavailable');
assert(voiceCoverage('Ava')===1&&voiceCoverage('Jenny')===0,'voice coverage must count real role paths');
assert(effectiveVoicePlan('poster-get-01','Jenny')[0].voice==='Ava','cache plan must match fallback');
assert(effectiveVoicePlan('poster-get-02','Jenny').length===0,'unpublished files excluded');
const recording=new Blob(['sample']), empty=new Blob([]);
assert(latestPracticeAudio({phase:1,cycle:[{audio:recording},{kind:'self'}]})===recording,'self attempt must not erase earlier recording');
assert(latestPracticeAudio({phase:3,pendingAssessment:true,cycle:[{audio:recording},{kind:'self'}]})===null,'old recording must not be treated as current transfer');
assert(latestPracticeAudio({phase:4,history:[{attempts:[{audio:recording},{audio:empty}]}]})===recording,'completed recording must survive reload');
asset=groups.get('get').find(a=>a.id==='poster-get-02');renderReading();
assert(!E('ww4Reading').hidden&&!E('ww4Practice').hidden,'selecting a scene hid a pane');
assert(flat(E('ww4Works')).filter(n=>n['aria-current']==='true').length===1,'must highlight exactly one scene');
assert(flat(E('ww4Works')).find(n=>n.id==='ww-read-poster-get-02')['aria-current']==='true','active scene not highlighted');
"""
        js="const DATA="+json.dumps(d,ensure_ascii=True)+";\n"+code+"\n"+harness
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"reading.js";p.write_text(js,encoding="utf-8")
            subprocess.run(["node",str(p)],check=True)
    @unittest.skipUnless(__import__("os").environ.get("WW_BROWSER_TEST")=="1","browser QA only")
    def test_browser_reading_layout(self):
        from functools import partial
        from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
        from threading import Thread
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as t:
            dest=Path(t)/"dist";c.build(dest)
            server=ThreadingHTTPServer(("127.0.0.1",0),partial(SimpleHTTPRequestHandler,directory=str(dest)))
            thread=Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                with sync_playwright() as p:
                    browser=p.chromium.launch(headless=True,args=["--no-sandbox","--use-fake-device-for-media-stream","--use-fake-ui-for-media-stream"])
                    out=c.ROOT/"reading-qa";out.mkdir(exist_ok=True)
                    for width,height in [(1280,900),(390,844)]:
                        page=browser.new_page(viewport={"width":width,"height":height})
                        page.goto(f"http://127.0.0.1:{server.server_port}/",wait_until="domcontentloaded")
                        first=page.locator("#ww-read-poster-get-01")
                        first.wait_for(state="visible",timeout=30000)
                        practice=page.locator("#ww4Practice")
                        # Fresh load is for comprehension, not an obligatory speaking exercise.
                        self.assertTrue(practice.is_hidden())
                        self.assertTrue(page.locator("#wwWikiSearch").is_visible())
                        self.assertTrue(page.locator("#wwWikiCrumb").is_visible())
                        self.assertIn("GET",page.locator("#wwWikiCrumb").inner_text())
                        search=page.locator("#wwWikiSearch")
                        search.fill("hold a meeting")
                        hit=page.locator('#wwWikiHits a[href="#scene=hold-03"]')
                        hit.wait_for(state="visible")
                        hit.click()
                        page.wait_for_function("document.getElementById('ww4ReadingTitle').textContent==='HOLD'&&!document.getElementById('ww4ReadWord').disabled")
                        self.assertTrue(page.url.endswith("#scene=hold-03"))
                        self.assertTrue(page.locator("#ww-read-hold-03").is_visible())
                        inline_toc=page.locator("#wwWikiMobileToc")
                        if width<1180:
                            self.assertTrue(inline_toc.is_visible())
                            self.assertFalse(inline_toc.evaluate("(e)=>e.open"))
                            inline_toc.locator("summary").click()
                            self.assertTrue(inline_toc.locator("#wwWikiToc").is_visible())
                        else:
                            self.assertTrue(inline_toc.is_hidden())
                            self.assertTrue(page.locator("#wwWikiDesktopToc #wwWikiToc").is_visible())
                        self.assertTrue(page.locator('#wwWikiToc a[href="#scene=hold-03"][aria-current=true]').is_visible())
                        self.assertTrue(page.locator('#ww4Rel a[href="#scene=make-02"]').is_visible())
                        page.locator('#ww4Rel a[href="#scene=make-02"]').click()
                        page.wait_for_function("document.getElementById('ww4ReadingTitle').textContent==='MAKE'&&!document.getElementById('ww4ReadWord').disabled")
                        self.assertTrue(page.locator('#ww4Rel a[href="#scene=hold-03"]').is_visible())
                        page.go_back()
                        page.wait_for_function("document.getElementById('ww4ReadingTitle').textContent==='HOLD'&&!document.getElementById('ww4ReadWord').disabled")
                        self.assertTrue(page.url.endswith("#scene=hold-03"))
                        page.reload(wait_until="domcontentloaded")
                        page.locator("#ww-read-hold-03").wait_for(state="visible")
                        self.assertEqual(page.locator("#ww4ReadingTitle").inner_text(),"HOLD")
                        self.assertTrue(page.locator("#ww4Practice").is_hidden())
                        search.fill("thisphraseisnotinanycourse")
                        self.assertIn("没有找到",page.locator("#wwWikiSearchStatus").inner_text())
                        search.press("Escape")
                        self.assertTrue(page.locator("#wwWikiResults").is_hidden())
                        page.locator("#ww4ReadWord").select_option("get")
                        first.wait_for(state="visible")
                        page.wait_for_function("!document.getElementById('ww4ReadWord').disabled")
                        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth-window.innerWidth"),1)
                        if width>=1000:
                            search.scroll_into_view_if_needed()
                            box_before=search.bounding_box()
                            page.locator(".ww-wiki-nav .ww-category-panel").evaluate("(e)=>e.scrollTop=e.scrollHeight")
                            box_after=search.bounding_box()
                            self.assertAlmostEqual(box_before["y"],box_after["y"],delta=2)
                            page.locator(".ww-wiki-nav .ww-category-panel").evaluate("(e)=>e.scrollTop=0")
                        else:
                            self.assertTrue(page.locator("#wwWikiMobileToc").is_visible())
                            self.assertLess(page.locator("#wwWikiMobileToc").bounding_box()["y"],page.locator("#ww4Works").bounding_box()["y"])
                        page.evaluate("window.scrollTo(0,0)")
                        # Editorial layout: surface the actual lesson rather than a second header.
                        title=page.locator("#ww4ReadingTitle")
                        scene_y=first.evaluate("(e)=>e.getBoundingClientRect().top+window.scrollY")
                        self.assertLess(scene_y,620 if width>=1000 else 790)
                        self.assertGreaterEqual(float(title.evaluate("(e)=>parseFloat(getComputedStyle(e).fontSize)")),36)
                        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth-window.innerWidth"),1)
                        self.assertTrue(page.locator("#wwImmersionToggle").is_visible())
                        if width>=1000:
                            self.assertTrue(page.locator("#ww4Catalog button[data-word='get']").is_visible())
                            self.assertLess(page.locator("#ww4Catalog").bounding_box()["y"],page.locator("#ww4CategoryGrid").bounding_box()["y"])
                        else:
                            self.assertLess(page.locator("#wwWikiSearch").bounding_box()["y"],title.bounding_box()["y"])
                        page.screenshot(path=str(out/f"wiki-first-screen-{width}.png"),full_page=False)
                        toggle=page.locator("#wwImmersionToggle")
                        self.assertEqual(toggle.get_attribute("aria-expanded"),"false")
                        self.assertTrue(page.locator("#wwSemanticOverview").is_visible())
                        weave=page.locator("#wwWeave")
                        self.assertFalse(weave.evaluate("(e)=>e.open"))
                        weave.locator("summary").first.click()
                        weave_word=page.locator("#wwWeaveWord")
                        weave_word.wait_for(state="visible")
                        self.assertEqual(weave_word.locator("option").count(),5)
                        self.assertIn("原课程",weave.inner_text())
                        self.assertEqual(page.locator("#wwWeaveSample").count(),0)
                        self.assertIn("0/5",page.locator("#wwWeaveStatus").inner_text())
                        weave.get_by_role("button",name="暂时卡住").click()
                        self.assertTrue(page.locator("#wwWeaveSample").is_visible())
                        self.assertIn("1/5",page.locator("#wwWeaveStatus").inner_text())
                        self.assertEqual(page.evaluate("JSON.parse(localStorage.getItem('ww:weave:v1')).take.result"),"stuck")
                        weave_word.select_option("hold")
                        self.assertIn("She held her child",weave.inner_text())
                        self.assertEqual(weave.get_by_role("button",name="查看原图文").count(),1)
                        weave_word.select_option("keep")
                        self.assertIn("Please keep the door closed",weave.inner_text())
                        self.assertEqual(weave.get_by_role("button",name="查看原图文").count(),1)
                        self.assertEqual(page.locator("#wwWeaveSample").count(),0)
                        weave_word.select_option("take")
                        self.assertIn("首次自述：卡住",weave.inner_text())
                        self.assertEqual(weave.get_by_role("button",name="已开口").count(),0)
                        self.assertEqual(page.locator("#ww4Done").inner_text(),"0")
                        weave.locator("summary").first.click()
                        cross=page.locator("#wwCrossWeave")
                        self.assertFalse(cross.evaluate("(e)=>e.open"))
                        cross.locator("summary").first.click()
                        task=page.locator("#wwCrossWeaveTask")
                        task.wait_for(state="visible")
                        self.assertEqual(task.locator("option").count(),3)
                        self.assertEqual(page.locator("#wwCrossWeaveSample").count(),0)
                        cross.get_by_role("button",name="已完成口头表达").click()
                        self.assertEqual(cross.get_by_role("checkbox").count(),3)
                        cross.get_by_role("checkbox").nth(0).check()
                        cross.get_by_role("checkbox").nth(2).check()
                        self.assertEqual(page.locator("#wwCrossWeaveSample").count(),0)
                        cross.get_by_role("button",name="保存自评").click()
                        self.assertTrue(page.locator("#wwCrossWeaveSample").is_visible())
                        self.assertIn("2/3",page.locator("#wwCrossWeaveFeedback").inner_text())
                        self.assertIn("1/3",page.locator("#wwCrossWeaveStatus").inner_text())
                        cross.get_by_role("button",name="重新尝试（不改首次记录）").click()
                        self.assertEqual(page.locator("#wwCrossWeaveSample").count(),0)
                        cross.get_by_role("button",name="暂时卡住").click()
                        cross.get_by_role("button",name="保存自评").click()
                        self.assertEqual(page.evaluate("JSON.parse(localStorage.getItem('ww:cross-weave:v1')).travel.checks"),[True,False,True])
                        task.select_option("work")
                        self.assertEqual(page.locator("#wwCrossWeaveSample").count(),0)
                        self.assertEqual(page.locator("#ww4Done").inner_text(),"0")
                        self.assertEqual(page.evaluate("JSON.parse(localStorage.getItem('ww:weave:v1')).take.result"),"stuck")
                        cross.locator("summary").first.click()
                        self.assertIn("receive",page.locator("#wwSemanticOverview").inner_text())
                        self.assertTrue(first.locator(".ww-reference").is_visible())
                        self.assertTrue(first.locator("img").is_visible())
                        self.assertGreaterEqual(first.locator("img").evaluate("(e)=>e.getBoundingClientRect().width"),180)
                        page.screenshot(path=str(out/f"immersion-{width}.png"),full_page=True)
                        semantic=page.locator("#wwSemanticMap details")
                        self.assertFalse(semantic.evaluate("(e)=>e.open"))
                        semantic.locator("summary").click()
                        self.assertEqual(semantic.locator(".ww-depth-entry").count(),6)
                        self.assertTrue(semantic.get_by_role("button",name="get someone to do something").is_visible())
                        semantic.locator("summary").click()
                        story=page.locator("#wwDepth details").nth(0)
                        story.locator("summary").click()
                        self.assertEqual(story.locator(".ww-story-sentence").count(),4)
                        has_story=page.evaluate("()=>Object.keys(window.WW_STORY_AUDIO||{}).some(k=>k.startsWith('get|'))")
                        if has_story:
                            self.assertTrue(story.get_by_role("button",name="Listen to the passage").is_visible())
                            self.assertTrue(story.get_by_role("button",name="Download MP3").is_visible())
                        else:
                            self.assertIn("audio not yet published",story.inner_text())
                            self.assertEqual(story.get_by_role("button",name="Listen to the passage").count(),0)
                        story.locator("summary").click()
                        checks=page.locator("#wwDepth details").nth(1)
                        checks.locator("summary").click()
                        first_question=checks.locator(".ww-depth-entry").first
                        first_question.get_by_role("button",name="The mechanic or another repairer.").click()
                        self.assertIn("Correct.",first_question.locator(".ww-check-feedback").inner_text())
                        self.assertTrue(first_question.get_by_role("button").first.is_disabled())
                        self.assertTrue(page.locator("#ww4Practice").is_hidden())
                        self.assertEqual(page.locator("#ww4Done").inner_text(),"0")
                        self.assertTrue(page.evaluate("JSON.parse(localStorage.getItem('ww:reading-check:v1:get'))[0].correct"))
                        self.assertIn("Complete both",page.locator("#wwRetention").inner_text())
                        self.assertEqual(page.locator("#wwRetention button").count(),0)
                        page.evaluate("()=>localStorage.setItem('ww:reading-check:v1:take', JSON.stringify({0:{correct:true,at:new Date(Date.now()-90000000).toISOString()},1:{correct:true,at:new Date(Date.now()-90000000).toISOString()}}))")
                        checks.locator("summary").click()
                        recall=page.locator("#wwReadingRecallDue")
                        page.evaluate("()=>window.dispatchEvent(new Event('focus'))")
                        self.assertTrue(recall.is_visible())
                        self.assertIn("1",recall.inner_text())
                        recall.click()
                        page.wait_for_function("document.getElementById('ww4ReadingTitle').textContent==='TAKE'&&!document.getElementById('ww4ReadWord').disabled")
                        self.assertTrue(page.locator("#wwRetention").is_visible())
                        self.assertEqual(page.locator("#wwRetention button").count(),3)
                        self.assertTrue(practice.is_hidden())
                        self.assertEqual(page.locator("#ww4Done").inner_text(),"0")
                        page.locator("#ww4ReadWord").select_option("get")
                        page.wait_for_function("document.getElementById('ww4ReadingTitle').textContent==='GET'&&!document.getElementById('ww4ReadWord').disabled")
                        for word in ("go","make","do","have","give","set","put","take"):
                            page.locator("#ww4ReadWord").select_option(word)
                            page.wait_for_function("word=>document.getElementById('ww4ReadingTitle').textContent===word.toUpperCase()&&!document.getElementById('ww4ReadWord').disabled",arg=word)
                            self.assertTrue(practice.is_hidden())
                            page.locator("#wwSemanticMap summary").click()
                            self.assertEqual(page.locator("#wwSemanticMap .ww-depth-entry").count(),5)
                            self.assertTrue(page.locator("#wwSemanticMap .ww-depth-entry button").first.is_visible())
                            page.locator("#wwDepth details").nth(0).locator("summary").click()
                            self.assertEqual(page.locator("#wwDepth .ww-story-sentence").count(),4)
                            page.locator("#wwDepth details").nth(1).locator("summary").click()
                            self.assertEqual(page.locator("#wwDepth details").nth(1).locator(".ww-depth-entry").count(),2)
                            if word=="take":
                                delayed=page.locator("#wwRetention")
                                self.assertEqual(delayed.get_by_role("button").count(),3)
                                delayed.get_by_role("button",name="Baking the bread.").click()
                                self.assertIn("First delayed answer recorded",delayed.inner_text())
                                self.assertTrue(delayed.get_by_role("button").first.is_disabled())
                                self.assertTrue(page.evaluate("JSON.parse(localStorage.getItem('ww:reading-check:v1:take')).retention.correct"))
                                self.assertTrue(recall.is_hidden())
                        page.locator("#ww4ReadWord").select_option("get")
                        first.wait_for(state="visible")
                        page.wait_for_function("!document.getElementById('ww4ReadWord').disabled")
                        if page.evaluate("()=>new Set(WW4_DATA.assets.filter(a=>a.cue_image&&WW4_DATA.pictures[a.cue_image]&&(a.poster||a.art_status==='approved'||a.art_status==='existing')&&Object.keys(window.WW_AUDIO||{}).some(k=>k.startsWith(a.id+'|sentence|'))).map(a=>a.word)).size>1"):
                            page.locator("#wwReadNext").click()
                            page.wait_for_function("document.getElementById('ww4ReadingTitle').textContent!=='GET'&&!document.getElementById('ww4ReadWord').disabled")
                            self.assertTrue(practice.is_hidden())
                            page.locator("#ww4ReadWord").select_option("get")
                            first.wait_for(state="visible")
                            page.wait_for_function("!document.getElementById('ww4ReadWord').disabled")
                        toggle.click()
                        self.assertTrue(practice.is_visible())
                        self.assertEqual(toggle.get_attribute("aria-expanded"),"true")
                        page.locator("#wwImmersionClose").click()
                        self.assertTrue(practice.is_hidden())
                        self.assertTrue(first.is_visible())
                        toggle.click()
                        self.assertTrue(practice.is_visible())
                        self.assertTrue(page.locator("#ww4Reading").is_visible())
                        read_box=page.locator("#ww4Reading").bounding_box()
                        practice_box=practice.bounding_box()
                        if width>=1000:
                            self.assertGreaterEqual(practice_box["x"],read_box["x"]+read_box["width"]-1)
                            self.assertLess(abs(practice_box["y"]-read_box["y"]),4)
                        else:
                            self.assertGreaterEqual(practice_box["y"],read_box["y"]+read_box["height"]-1)
                            self.assertTrue(page.locator("#ww4JumpPractice").is_visible())
                            self.assertTrue(page.locator("#ww4JumpReading").is_visible())
                        self.assertEqual(page.locator("#ww4ReadingTitle").inner_text(),"GET")
                        tools=page.locator("#wwAudioTools")
                        self.assertFalse(tools.evaluate("(e)=>e.open"))
                        self.assertTrue(page.locator("#ww4Voice").is_visible())
                        self.assertTrue(page.locator("#ww4NextDue").is_visible())
                        self.assertEqual(page.locator("#ww4Total").inner_text(),str(c.library()["assets"].__len__()))
                        self.assertTrue(page.locator("#wwDownload").is_hidden())
                        catalog=page.locator("#ww4CategoryDetails")
                        self.assertEqual(catalog.evaluate("(e)=>e.open"),width>=1000)
                        self.assertIn("GET",page.locator("#ww4CategoryCurrent").text_content())
                        if width<1000:
                            catalog.locator(":scope > summary").click()
                        page.locator("#ww4AllCategories").click()
                        self.assertEqual(page.locator("#ww4Catalog button:disabled").count(),0)
                        planned=page.locator("#ww4Planned")
                        expected_pending=page.evaluate("()=>WW4_DATA.index.filter(x=>!WW4_DATA.assets.some(a=>a.word===x.word)).length")
                        self.assertEqual(planned.is_visible(),expected_pending>0)
                        self.assertFalse(planned.evaluate("(e)=>e.open"))
                        if expected_pending:
                            planned.locator("summary").click()
                            self.assertEqual(page.locator("#ww4PlannedWords button:disabled").count(),expected_pending)
                        else:
                            self.assertEqual(page.locator("#ww4PlannedWords button").count(),0)
                        page.locator("#ww4Catalog button[data-word='get']").click()
                        page.wait_for_function("(desktop)=>document.getElementById('ww4CategoryDetails').open===desktop&&!document.getElementById('ww4Asset').disabled",arg=width>=1000)
                        self.assertTrue(first.is_visible())
                        self.assertTrue(practice.is_visible())
                        rows=page.locator("#ww4Works article:visible")
                        published=c.read(dest/"resource-index.json")
                        expected_ids={"ww-read-"+r["id"] for r in published["rows"] if r["word"]=="get" and r["image"]}
                        self.assertTrue({"ww-read-poster-get-01","ww-read-poster-get-02","ww-read-poster-get-03"}<=expected_ids)
                        self.assertEqual(rows.count(),len(expected_ids))
                        self.assertEqual(set(rows.evaluate_all("(els)=>els.map(e=>e.id)")),expected_ids)
                        for i in range(len(expected_ids)):
                            row=rows.nth(i);text=row.locator(".ww-reference")
                            self.assertGreaterEqual(float(text.evaluate("(e)=>parseFloat(getComputedStyle(e).fontSize)")),19)
                            img=row.locator("img");img.scroll_into_view_if_needed();img.evaluate("(e)=>e.decode()")
                            self.assertTrue(img.evaluate("(e)=>e.complete&&e.naturalWidth>0"))
                            self.assertLessEqual(text.evaluate("(e)=>e.scrollWidth-e.clientWidth"),1)
                            self.assertTrue(row.get_by_role("button",name="练这句").is_visible())
                        self.assertLessEqual(page.locator("#ww4Works").evaluate("(e)=>e.scrollWidth-e.clientWidth"),1)
                        page.locator("#ww4ReadSize").select_option("xlarge")
                        self.assertEqual(first.locator(".ww-reference").evaluate("(e)=>parseFloat(getComputedStyle(e).fontSize)"),30)
                        page.locator("#ww4ReadSize").select_option("normal")
                        page.evaluate("window.scrollTo(0,0)")
                        page.screenshot(path=str(out/f"get-{width}.png"),full_page=True)
                        page.locator("#ww4ReadWord").select_option("take")
                        page.locator("#ww-read-art-take-1").wait_for(state="visible")
                        self.assertEqual(page.locator("#ww4ReadingTitle").inner_text(),"TAKE")
                        page.locator("#ww4ReadWord").select_option("get")
                        first.wait_for(state="visible")
                        page.wait_for_function("!document.getElementById('ww4ReadWord').disabled")
                        scene=page.locator("#ww4Asset")
                        options=scene.locator("option").evaluate_all("(os)=>os.map(o=>o.value)")
                        self.assertTrue(page.locator("#ww4Prev").is_disabled())
                        page.locator("#ww4Browse").click()
                        page.wait_for_function("(v)=>document.getElementById('ww4Asset').value===v&&!document.getElementById('ww4Asset').disabled",arg=options[1])
                        page.locator("#ww4Prev").click()
                        page.wait_for_function("(v)=>document.getElementById('ww4Asset').value===v&&!document.getElementById('ww4Asset').disabled",arg=options[0])
                        self.assertTrue(page.locator("#ww4Prev").is_disabled())
                        scene.select_option(options[-1])
                        page.wait_for_function("(v)=>document.getElementById('ww4Asset').value===v&&!document.getElementById('ww4Asset').disabled",arg=options[-1])
                        self.assertTrue(page.locator("#ww4Browse").is_disabled())
                        self.assertEqual(page.locator("#ww4ReadingTitle").inner_text(),"GET")
                        scene.select_option(options[0])
                        page.wait_for_function("(v)=>document.getElementById('ww4Asset').value===v&&!document.getElementById('ww4Asset').disabled",arg=options[0])
                        second=page.locator("#ww-read-poster-get-02")
                        second.get_by_role("button",name="练这句").click()
                        page.locator("#ww4Mic").wait_for(state="visible")
                        self.assertEqual(page.locator("#ww4Asset").input_value(),"poster-get-02")
                        self.assertEqual(second.get_attribute("aria-current"),"true")
                        self.assertTrue(first.is_visible())
                        self.assertTrue(practice.is_visible())
                        self.assertEqual(page.locator("#ww4Heading").inner_text(),"看图说英语")
                        self.assertTrue(page.locator("#ww4Question").is_visible())
                        self.assertTrue(page.locator("#ww4Select").is_hidden())
                        page.locator("#ww4TranscriptDetail summary").click()
                        page.locator("#ww4Transcript").fill("I need to get to the airport.")
                        page.locator("#ww4Actions").get_by_role("button",name="听读对照").click()
                        page.wait_for_function("document.getElementById('ww4Heading').textContent==='准备开口'&&!document.getElementById('ww4Asset').disabled")
                        self.assertTrue(page.locator("#ww4Question").is_visible())
                        self.assertTrue(page.locator("#ww4Cue").is_hidden())
                        self.assertTrue(page.locator("#ww4Reference").is_visible())
                        page.locator("#ww4ReferenceDetail summary").click()
                        self.assertTrue(page.locator("#ww4Reference").is_hidden())
                        page.locator("#ww4ReferenceDetail summary").click()
                        self.assertTrue(page.locator("#ww4Reference").is_visible())
                        page.locator("#ww4Actions").get_by_role("button",name="开始说").click()
                        page.wait_for_function("document.getElementById('ww4Heading').textContent==='看图说英语'&&!document.getElementById('ww4Asset').disabled")
                        self.assertEqual(page.locator("#ww4Transcript").input_value(),"I need to get to the airport.")
                        page.locator("#ww4Actions").get_by_role("button",name="说完了（未录音）").click()
                        page.wait_for_function("document.getElementById('ww4Heading').textContent==='准备开口'&&!document.getElementById('ww4Asset').disabled")
                        self.assertIn("ww-primary",page.locator("#ww4Actions").get_by_role("button",name="换情境说").get_attribute("class"))
                        page.locator("#ww4Actions").get_by_role("button",name="再说一次").click()
                        page.wait_for_function("document.getElementById('ww4Heading').textContent==='看图说英语'&&!document.getElementById('ww4Asset').disabled")
                        self.assertEqual(page.locator("#ww4Transcript").input_value(),"")
                        self.assertEqual(page.locator("#wwDownload").text_content(),"下载当前原句")
                        if width==1280 and second.get_by_role("button",name="下载 MP3").count():
                            tools.locator(":scope > summary").click()
                            with page.expect_download() as info:
                                page.locator("#wwDownload").click()
                            self.assertIn("poster-get-02-sentence-",info.value.suggested_filename)
                            page.wait_for_function("!document.getElementById('wwDownload').disabled")
                            tools.locator(":scope > summary").click()
                        if width==1280 and first.get_by_role("button",name="朗读",exact=False).count():
                            page.wait_for_function("!document.getElementById('ww4Asset').disabled")
                            first.get_by_role("button",name="朗读",exact=False).click()
                            page.locator("#wwNowPlaying").wait_for(state="visible")
                            self.assertIn("get a job",page.locator("#wwNowPlaying").inner_text())
                            self.assertEqual(page.locator("#ww4Asset").input_value(),"poster-get-02")
                            self.assertEqual(second.get_attribute("aria-current"),"true")
                            self.assertEqual(first.get_attribute("aria-current"),"false")
                            self.assertEqual(page.locator("#ww4Heading").inner_text(),"看图说英语")
                            self.assertLessEqual(page.locator('[data-playing="true"]').count(),1)
                            page.locator("#wwSharedStop").click()
                            self.assertTrue(page.locator("#wwNowPlaying").is_hidden())
                            self.assertEqual(page.locator('[data-playing="true"]').count(),0)
                        page.wait_for_function("!document.getElementById('ww4Asset').disabled")
                        page.locator("#ww4Asset").select_option("poster-get-03")
                        page.wait_for_function("document.getElementById('ww-read-poster-get-03').getAttribute('aria-current')==='true'")
                        self.assertTrue(first.is_visible())
                        self.assertTrue(practice.is_visible())
                        page.screenshot(path=str(out/f"parallel-{width}.png"),full_page=True)
                        if width==1280:
                            page.context.grant_permissions(["microphone"])
                            third=page.locator("#ww-read-poster-get-03")
                            third.get_by_role("button",name="练这句").click()
                            mic=page.locator("#ww4Mic")
                            mic.wait_for(state="visible")
                            mic.click()
                            page.wait_for_function("document.getElementById('ww4Mic').textContent.includes('结束录音')")
                            self.assertTrue(first.get_by_role("button",name="练这句").is_disabled())
                            self.assertTrue(page.locator("#wwDownload").is_disabled())
                            self.assertTrue(page.locator("#ww4Hear").is_disabled())
                            self.assertTrue(mic.is_enabled())
                            page.wait_for_timeout(900)
                            mic.click()
                            page.locator("#ww4AudioReview").wait_for(state="visible")
                            self.assertTrue(page.locator("#ww4ReviewAudio").get_attribute("src").startswith("blob:"))
                            self.assertTrue(page.get_by_role("button",name="再说一次").is_visible())
                            page.locator("#ww4Actions").get_by_role("button",name="换情境说").click()
                            mic.wait_for(state="visible")
                            mic.click()
                            page.wait_for_function("document.getElementById('ww4Mic').textContent.includes('结束录音')")
                            page.wait_for_timeout(900)
                            mic.click()
                            assess=page.get_by_role("button",name="表达清楚（自评）")
                            assess.wait_for(state="visible")
                            self.assertEqual(page.locator("#ww4ReviewLabel").inner_text(),"回听本次迁移录音")
                            assess.click()
                            page.locator("#ww4AudioReview").wait_for(state="visible")
                            page.wait_for_function("!document.getElementById('ww4Asset').disabled")
                            page.reload(wait_until="domcontentloaded")
                            page.wait_for_function("document.getElementById('ww4Asset').value==='poster-get-03'&&!document.getElementById('ww4Asset').disabled")
                            self.assertTrue(practice.is_hidden())
                            self.assertTrue(first.is_visible())
                            page.locator("#wwImmersionToggle").click()
                            page.locator("#ww4AudioReview").wait_for(state="visible",timeout=30000)
                            self.assertEqual(page.locator("#ww4Asset").input_value(),"poster-get-03")
                            self.assertEqual(page.locator("#ww4Heading").inner_text(),"本轮学习记录")
                            self.assertTrue(page.locator("#ww4ReviewAudio").get_attribute("src").startswith("blob:"))
                            self.assertTrue(first.is_visible())
                            page.screenshot(path=str(out/"recording-recovered.png"),full_page=True)
                        page.goto(f"http://127.0.0.1:{server.server_port}/resources.html",wait_until="domcontentloaded")
                        page.locator("#metrics .metric").first.wait_for(state="visible")
                        idx=c.read(dest/"resource-index.json")
                        self.assertEqual(page.locator("#rows .item").count(),idx["courses"])
                        self.assertTrue(page.get_by_text("连续情境可听",exact=True).is_visible())
                        candidate=next((a for a in idx["image_tasks"] if a.get("candidate") and a.get("sha256")),None)
                        if candidate:
                            page.locator("#find").fill(candidate["id"])
                            approval=page.locator("#pending .item").filter(has_text=candidate["id"]+" ·").get_by_role("button",name="下载此图验收记录")
                            page.wait_for_function("()=>[...document.querySelectorAll('#pending button')].some(b=>!b.disabled)")
                            self.assertTrue(approval.is_enabled())
                            checkbox=page.locator("#pending .item").filter(has_text=candidate["id"]+" ·").get_by_role("checkbox")
                            checkbox.wait_for(state="visible")
                            page.wait_for_function("()=>[...document.querySelectorAll('#pending input[type=checkbox]')].some(b=>!b.disabled)")
                            checkbox.check()
                            self.assertTrue(page.locator("#batchExport").is_enabled())
                            self.assertIn("1 张",page.locator("#batchCount").inner_text())
                            page.once("dialog",lambda dialog:dialog.accept())
                            with page.expect_download() as download:
                                page.locator("#batchExport").click()
                            exported=c.read(Path(download.value.path()))
                            self.assertEqual(exported,{"schema":1,"approvals":[{"id":candidate["id"],"image_key":candidate["image_key"],"source":"candidate","sha256":candidate["sha256"],"approved":True}]})
                            pattern="**/"+candidate["candidate"]
                            page.route(pattern,lambda route:route.fulfill(status=200,content_type="image/png",body=b"invalid image bytes"))
                            page.locator("#reload").click()
                            page.wait_for_function("()=>document.querySelector('#pending').textContent.includes('图片哈希不一致')")
                            self.assertTrue(approval.is_disabled())
                            page.wait_for_function("document.getElementById('batchExport').disabled")
                            self.assertTrue(checkbox.is_disabled())
                            page.unroute(pattern)
                            page.locator("#find").fill("")
                        for mode,count in [("ready",idx["readiness"]["illustrated_all_roles"]),("image",idx["courses"]-idx["images_ready"]),("audio",idx["courses"]-idx["readiness"]["all_roles"])]:
                            page.locator("#readinessFilter").select_option(mode)
                            self.assertEqual(page.locator("#rows .item").count(),count)
                        page.close()
                    browser.close()
            finally:
                server.shutdown();server.server_close();thread.join(timeout=5)
    def test_no_paid_default(self):
        c.generate_images({},0)
    def test_story_bootstrap_scope(self):
        import asyncio
        d=c.library()
        expected=[(w,"story",t) for w,t in c.story_passages().items()]
        self.assertEqual(list(c.audio_tasks(d,stories_only=True)),expected)
        self.assertEqual(len(expected),9)
        with self.assertRaises(ValueError):
            asyncio.run(c.generate_audio(d,c.VOICES[1],1,stories_only=True))
        with self.assertRaises(ValueError):
            asyncio.run(c.generate_audio(d,c.VOICES[0],10,stories_only=True))
        asyncio.run(c.generate_audio(d,c.VOICES[0],0,stories_only=True))
        workflow=(c.ROOT/".github/workflows/vite-deploy.yml").read_text(encoding="utf-8")
        self.assertEqual(workflow.count("github.actor == 'lovemoganna' && contains(github.event.head_commit.message, '[story-audio]')"),4)
        self.assertIn("audio --voice en-US-AvaNeural --limit 9 --stories-only",workflow)
        self.assertIn("github.event_name == 'workflow_dispatch' && github.actor == 'lovemoganna' && inputs.image_limit > 0",workflow)
    def test_automatic_voice_scope(self):
        workflow=(c.ROOT/".github/workflows/vite-deploy.yml").read_text(encoding="utf-8")
        self.assertIn('for v in c.VOICES[:1]:',workflow)
        self.assertIn('AUDIO_LIMIT="$MANUAL_LIMIT"',workflow)
        self.assertIn('extra voices require a manual request',workflow)
    def test_build(self):
        with tempfile.TemporaryDirectory() as t:
            dest=Path(t)/"dist";c.build(dest);idx=c.read(dest/"resource-index.json")
            self.assertGreaterEqual(idx["courses"],66)
            self.assertEqual(idx["audio_capacity"],idx["courses"]*15)
            story=json.loads((dest/"story-audio-index.js").read_text().removeprefix("window.WW_STORY_AUDIO=").strip().removesuffix(";"))
            status=idx["story_audio"]
            self.assertEqual(status["passages"],9)
            self.assertEqual(status["audio_capacity"],45)
            self.assertEqual(status["audio_ready"],len(story))
            self.assertEqual(status["playable"],sum(any(r["audio"].values()) for r in status["rows"]))
            for word,passage in c.story_passages().items():
                for voice in c.VOICES:
                    key=c.audio_key(passage,voice)
                    source=c.OUT/"audio"/(key+".mp3")
                    expected=c.checked_audio(source,source.with_suffix(".json"),key)
                    self.assertEqual(word+"|"+voice in story,expected)
                    if expected:
                        self.assertEqual((dest/story[word+"|"+voice]).read_bytes(),source.read_bytes())
            paths=json.loads((dest/"audio-index.js").read_text().removeprefix("window.WW_AUDIO=").strip().removesuffix(";"))
            for row in idx["rows"]:
                expected={role:any(row["id"]+"|"+role+"|"+v in paths for v in c.VOICES) for role in c.ROLES}
                self.assertEqual(row["playable"],expected)
            self.assertEqual(idx["readiness"],{"listen":sum(r["playable"]["sentence"] for r in idx["rows"]),"all_roles":sum(all(r["playable"].values()) for r in idx["rows"]),"illustrated_all_roles":sum(r["image"] and all(r["playable"].values()) for r in idx["rows"])})
            self.assertGreaterEqual(idx["images_ready"],20)
            # Release invariant: every one of the original 65 core words has
            # an approved image and all three playable roles in at least one scene.
            core=[a["word"] for a in c.library()["index"]]
            self.assertEqual(len(core),65)
            self.assertEqual(len(set(core)),65)
            complete={r["word"] for r in idx["rows"] if r["image"] and all(r["playable"].values())}
            self.assertFalse(set(core)-complete,"Core word image/audio coverage regressed: "+str(sorted(set(core)-complete)))
            # Execute the actual entry-selection and voice-resolution code against
            # the built library and MP3 index, including unavailable preferred voices.
            import subprocess
            html=(dest/"index.html").read_text(encoding="utf-8")
            start=html.index("const neuralRoles=")
            voices=html[start:html.index("const roleKey=",start)]
            start=html.index("const voiceURL=")
            voice_url=html[start:html.index("const cacheStatus=",start)]
            start=html.index("function resolvePublishedVoice(")
            resolve=html[start:html.index("function activeVoiceRole(",start)]
            entry=html[html.index("function sceneReadiness("):html.index("async function openLearning(")]
            js="const window={};\n"+(dest/"library.js").read_text(encoding="utf-8")+(dest/"audio-index.js").read_text(encoding="utf-8")
            js+=r"""
const D=WW4_DATA,groups=new Map();
D.assets.forEach(a=>{if(!groups.has(a.word))groups.set(a.word,[]);groups.get(a.word).push(a)});
let asset=null,preferred;
const currentVoice=()=>preferred;
"""+voices+voice_url+resolve+entry+r"""
for(const voice of Object.keys(neuralRoles)){
 preferred=voice;
 for(const {word} of D.index){
  const a=wordEntry(word);
  if(!a||!sceneReadiness(a).complete)throw Error('Incomplete entry: '+word+' / '+voice);
 }
}
"""
            runner=Path(t)/"published-core-entry.js"
            runner.write_text(js,encoding="utf-8")
            subprocess.run(["node",str(runner)],check=True)
            self.assertTrue((dest/"library.js").is_file())
            self.assertTrue((dest/"audio-index.js").is_file())
            self.assertTrue((dest/"resources.html").is_file())
            tasks={a["id"]:a for a in idx["image_tasks"]}
            approved=c.approval_records(c.library())
            for id,k in c.DIAGRAM_KEYS.items():
                if id in approved or (c.OUT/"images"/(k+".json")).exists(): continue
                a=tasks[id]
                self.assertEqual(a["status"],"candidate")
                self.assertTrue(a["candidate"].endswith("-diagram.png"))
                self.assertEqual(c.sha((dest/a["candidate"]).read_bytes()),a["sha256"])
                self.assertFalse(next(r["image"] for r in idx["rows"] if r["id"]==id))
            for rel in c.read(c.C/"seed.json")["pictures"].values():
                raw=base64.b64decode((c.C/"image-seed"/(Path(rel).name+".b64")).read_text().strip())
                self.assertEqual((dest/rel).read_bytes(),raw)
if __name__=="__main__": unittest.main()
