"""Cloud resource library. Public learning assets only; never user recordings."""
import argparse, asyncio, base64, hashlib, json, os, re, shutil, subprocess, sys, tempfile, urllib.request
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
C=ROOT/"content"
OUT=C/"cloud-output"
VOICES=("en-US-AvaNeural","en-US-JennyNeural","en-US-AriaNeural","en-US-AndrewNeural","en-GB-SoniaNeural")
ROLES=("sentence","cue","transfer")
ID=re.compile(r"[a-z0-9][a-z0-9_-]{0,79}")
def sha(b): return hashlib.sha256(b).hexdigest()
def read(p): return json.loads(p.read_text(encoding="utf-8"))
def write(p,d):
    p.parent.mkdir(parents=True,exist_ok=True)
    t=p.with_suffix(p.suffix+".tmp"); t.write_text(json.dumps(d,ensure_ascii=False,indent=2)+"\n",encoding="utf-8"); t.replace(p)
def safeid(s): return isinstance(s,str) and bool(ID.fullmatch(s))
def text(s): return isinstance(s,str) and 0<len(s.strip())<=1500
def library():
    d=read(C/"seed.json")
    original={a["id"]:a for a in d["assets"]}
    if len(original)!=len(d["assets"]): raise ValueError("duplicate seed ID")
    seen=dict(original)
    for f in sorted((C/"lessons").glob("*.json")):
        batch=read(f)
        for a in batch["assets"]:
            if not isinstance(a,dict) or not safeid(a.get("id")) or not safeid(a.get("word")): raise ValueError("invalid lesson ID/word: "+f.name)
            if not all(text(a.get(k)) for k in ("pattern","meaning","sentence","cue","transfer","visual_contract")): raise ValueError("incomplete lesson: "+a["id"])
            if a["id"] in seen:
                if seen[a["id"]]==a: continue
                raise ValueError("conflicting lesson ID: "+a["id"])
            allowed=("id","word","pattern","meaning","sentence","cue","transfer","visual_contract","focus","boundary","source")
            if any(k not in allowed for k in a): raise ValueError("unexpected lesson field: "+a["id"])
            if any(not isinstance(v,str) for v in a.values()): raise ValueError("non-text lesson field")
            seen[a["id"]]=a
            d["assets"].append(dict(a,origin="import",art_status="candidate",focus=a.get("focus",a["pattern"])))
    return d
def audio_key(t,v): return sha(("edge-tts:7.4.2|+0%|+0Hz|+0%|"+v+"|"+t).encode())
def image_prompt(a):
    return ("Minimal clean semantic diagram on white background, black stick figures, simple lines and meaningful objects, restrained blue arrows and one accent. Show only the semantic relationship, not a decorative scene. No letters, words, sentences, captions or answer text. Preserve the facts; no added causes or outcomes. Context: "+a["sentence"]+". Semantic focus: "+a.get("focus",a["pattern"])+". Visual contract: "+a.get("visual_contract",""))
def image_key(a): return sha((a["id"]+"\n"+image_prompt(a)).encode())
def image_bytes(p):
    from PIL import Image
    with Image.open(p) as im:
        if im.format not in ("PNG","JPEG","WEBP") or im.width*im.height>30_000_000: raise ValueError("bad image format/size")
        fmt=im.format; im.verify()
    return {"PNG":"png","JPEG":"jpg","WEBP":"webp"}[fmt]
def checked_audio(p,meta,k):
    if not p.is_file() or not meta.is_file(): return False
    try:
        m=read(meta)
        return m["key"]==k and m["audio_sha256"]==sha(p.read_bytes()) and m["duration_seconds"]>0.1 and p.stat().st_size>0
    except (ValueError,KeyError,OSError,TypeError): return False
def commit_paths(paths,message):
    subprocess.run(["git","add","--",*[str(x.relative_to(ROOT)) for x in paths]],cwd=ROOT,check=True)
    if subprocess.run(["git","diff","--cached","--quiet"],cwd=ROOT).returncode==0: return
    subprocess.run(["git","commit","-m",message],cwd=ROOT,check=True)
    # Never force push; another writer causes a visible failure instead of data loss.
    subprocess.run(["git","push","origin","HEAD:main"],cwd=ROOT,check=True)
def build(dest):
    d=library()
    if dest.exists(): shutil.rmtree(dest)
    (dest/"media").mkdir(parents=True)
    shutil.copyfile(ROOT/"index.html",dest/"index.html")
    shutil.copyfile(ROOT/"resources.html",dest/"resources.html")
    (dest/".nojekyll").touch()
    for k,rel in d["pictures"].items():
        if not re.fullmatch(r"media/seed-\d+\.(png|jpg|webp)",rel): raise ValueError("bad seed path")
        p=C/"image-seed"/(Path(rel).name+".b64")
        raw=base64.b64decode(p.read_text(encoding="ascii").strip(),validate=True)
        file=dest/rel;file.write_bytes(raw)
        if image_bytes(file)!=file.suffix[1:]: raise ValueError("seed format mismatch")
    rows=[]; audio={}; seen_audio=set(); image_pending=[]
    for a in d["assets"]:
        id=a["id"]; ik=image_key(a); folder=OUT/"images"; journal=folder/(ik+".json")
        st=read(journal) if journal.exists() else {}
        candidate=folder/(ik+".png"); candidate_url=None
        if candidate.exists() and st.get("status")=="candidate" and st.get("image_sha256")==sha(candidate.read_bytes()):
            image_bytes(candidate);rel="media/candidates/"+ik+".png";(dest/"media/candidates").mkdir(exist_ok=True);shutil.copyfile(candidate,dest/rel);candidate_url=rel
        approval=C/"approvals"/(id+".json")
        if approval.exists():
            # Approval binds the specific content ID, semantic prompt and exact bytes.
            ap=read(approval)
            if ap.get("id")!=id or ap.get("image_key")!=ik or ap.get("approved") is not True: raise ValueError("invalid approval: "+id)
            if ap.get("source")=="candidate":
                if not candidate_url: raise ValueError("missing candidate "+id)
                src=candidate
            elif ap.get("source")=="import":
                name=ap.get("filename","")
                if not re.fullmatch(re.escape(id)+r"\.(png|jpg|webp)",name): raise ValueError("invalid import path")
                src=C/"imported-images"/name
            else: raise ValueError("unknown approval source")
            ext=image_bytes(src);digest=sha(src.read_bytes())
            if ap.get("sha256")!=digest: raise ValueError("approval hash mismatch "+id)
            rel="media/approved/"+digest+"."+ext;(dest/"media/approved").mkdir(exist_ok=True);shutil.copyfile(src,dest/rel)
            d["pictures"]["approved:"+id]=rel;a["cue_image"]="approved:"+id;a["art_status"]="approved"
        if not a.get("cue_image"):
            image_pending.append({"id":id,"filename":id+".png","image_key":ik,"prompt":image_prompt(a),"sentence":a["sentence"],"status":st.get("status","missing"),"candidate":candidate_url,"sha256":st.get("image_sha256")})
        have={}
        for v in VOICES:
            n=0
            for role in ROLES:
                key=audio_key(a[role],v);p=OUT/"audio"/(key+".mp3");m=p.with_suffix(".json")
                if checked_audio(p,m,key):
                    rel="media/audio/"+key+".mp3";(dest/"media/audio").mkdir(exist_ok=True)
                    if key not in seen_audio: shutil.copyfile(p,dest/rel);seen_audio.add(key)
                    audio[id+"|"+role+"|"+v]=rel;n+=1
            have[v]=n
        rows.append({"id":id,"word":a["word"],"sentence":a["sentence"],"image":bool(a.get("cue_image")),"audio":have})
    # Data is a separate versioned artifact, not duplicated inside the workspace source.
    (dest/"library.js").write_text("const WW4_DATA="+json.dumps(d,ensure_ascii=True,separators=(",",":"))+";\n",encoding="utf-8")
    (dest/"audio-index.js").write_text("window.WW_AUDIO="+json.dumps(audio,separators=(",",":"))+";\n",encoding="utf-8")
    write(dest/"resource-index.json",{"schema":1,"courses":len(rows),"images_ready":sum(r["image"] for r in rows),"audio_ready":len(audio),"audio_capacity":len(rows)*3*len(VOICES),"voices":VOICES,"rows":rows,"image_tasks":image_pending})
    # Fail before publishing a site with missing images or audio.
    for path in list(d["pictures"].values())+list(audio.values()):
        if not (dest/path).is_file(): raise ValueError("unresolved resource: "+path)
    if sum(x.stat().st_size for x in dest.rglob("*") if x.is_file())>850_000_000: raise ValueError("site exceeds safety threshold; move media to external storage")
    print("BUILD",len(rows),"courses",len(d["pictures"]),"picture files",len(audio),"audio entries")
async def generate_audio(d,voice,limit):
    if voice not in VOICES or not 0<=limit<=60: raise ValueError("invalid voice/limit")
    if not limit: return
    import edge_tts
    # Reuse the pinned Edge-TTS-Studio production audio inspection implementation.
    sys.path.insert(0,str(ROOT/"_edge"/"scripts"))
    from synthesize import inspect_audio
    live=await asyncio.wait_for(edge_tts.list_voices(),timeout=30)
    if voice not in {x.get("ShortName") for x in live}: raise ValueError("voice not available")
    n=0;folder=OUT/"audio";folder.mkdir(parents=True,exist_ok=True)
    # Begin with the same three GET picture scenes shown first in the learning UI.
    ordered=sorted(d["assets"],key=lambda a: 0 if a.get("origin")=="poster" else 1)
    for a in ordered:
        for role in ROLES:
            t=a[role];k=audio_key(t,voice);p=folder/(k+".mp3");m=p.with_suffix(".json")
            if checked_audio(p,m,k): continue
            if n>=limit: return
            tmp=p.with_suffix(".tmp.mp3")
            try:
                await asyncio.wait_for(edge_tts.Communicate(t,voice,rate="+0%",pitch="+0Hz",volume="+0%").save(str(tmp)),timeout=90)
                check=inspect_audio(tmp)
                if check["duration_seconds"]<=0.1: raise ValueError("invalid audio")
                tmp.replace(p);write(m,{"key":k,"voice":voice,"text_sha256":sha(t.encode()),"audio_sha256":check["sha256"],"duration_seconds":check["duration_seconds"],"quality":"decoded; human listening pending"})
            finally:
                tmp.unlink(missing_ok=True)
            commit_paths([p,m],"audio: add verified "+k[:16])
            n+=1
def generate_images(d,limit):
    if not 0<=limit<=10: raise ValueError("image limit 0-10")
    if not limit: return
    key=os.environ.get("OPENAI_API_KEY")
    if not key: raise ValueError("OPENAI_API_KEY is not configured; no paid request made")
    n=0;folder=OUT/"images";folder.mkdir(parents=True,exist_ok=True)
    for a in d["assets"]:
        if n>=limit: return
        if a.get("cue_image") or (C/"approvals"/(a["id"]+".json")).exists(): continue
        ik=image_key(a);j=folder/(ik+".json");p=folder/(ik+".png")
        if j.exists(): continue # Never automatically repeat an uncertain or completed paid request.
        write(j,{"id":a["id"],"image_key":ik,"status":"submitted_unknown","model":"gpt-image-1.5"})
        commit_paths([j],"image: reserve paid request "+ik[:16])
        n+=1
        payload={"model":"gpt-image-1.5","prompt":image_prompt(a),"size":"1024x1024","quality":"medium","output_format":"png","n":1}
        req=urllib.request.Request("https://api.openai.com/v1/images/generations",data=json.dumps(payload).encode(),headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"},method="POST")
        try:
            with urllib.request.urlopen(req,timeout=300) as r: raw=base64.b64decode(json.load(r)["data"][0]["b64_json"],validate=True)
            tmp=p.with_suffix(".tmp.png");tmp.write_bytes(raw)
            if image_bytes(tmp)!="png": raise ValueError("invalid image")
            tmp.replace(p);write(j,{"id":a["id"],"image_key":ik,"status":"candidate","image_sha256":sha(raw),"model":"gpt-image-1.5"})
            commit_paths([p,j],"image: store candidate "+ik[:16])
        except Exception:
            # Reservation is already durable. Operator must reconcile before retrying.
            print("Image request unresolved:",ik[:16],file=sys.stderr)
            raise RuntimeError("Paid image request requires manual reconciliation") from None
def main():
    p=argparse.ArgumentParser();p.add_argument("mode",choices=["build","audio","images"]);p.add_argument("--voice",default=VOICES[0]);p.add_argument("--limit",type=int,default=0);p.add_argument("--dest",default="dist");a=p.parse_args()
    if a.mode=="build":
        dest=(ROOT/a.dest).resolve()
        if dest!=ROOT/"dist": raise ValueError("build only writes dist")
        build(dest)
    elif a.mode=="audio": asyncio.run(generate_audio(library(),a.voice,a.limit))
    else: generate_images(library(),a.limit)
if __name__=="__main__": main()
