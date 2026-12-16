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
def story_passages():
    # The JSON constant is the same source rendered by the learning workspace.
    raw=(ROOT/"index.html").read_text(encoding="utf-8")
    marker="const semanticDepth="
    if raw.count(marker)!=1: raise ValueError("semanticDepth must have exactly one source")
    tail=raw.split(marker,1)[1]
    lessons,end=json.JSONDecoder().raw_decode(tail)
    if not tail[end:].startswith(";"): raise ValueError("invalid semanticDepth boundary")
    if set(lessons)!={"get","take","go","make","do","have","give","set","put"}: raise ValueError("invalid story coverage")
    passages={}
    for word,lesson in lessons.items():
        story=lesson.get("story")
        if not isinstance(story,list) or len(story)!=4 or not all(text(x) for x in story): raise ValueError("invalid story "+word)
        joined=" ".join(story)
        if not text(joined): raise ValueError("story too long "+word)
        passages[word]=joined
    return passages

def audio_tasks(d,stories_only=False):
    if not stories_only:
        ordered=sorted(d["assets"],key=lambda a: 0 if a.get("origin")=="poster" else 1)
        for a in ordered:
            for role in ROLES:
                yield a["id"],role,a[role]
    for word,passage in story_passages().items():
        yield word,"story",passage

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

# Original text-free semantic diagrams. Candidate only, bound to exact lesson/prompt.
DIAGRAM_KEYS = {"get-01":"378ac869fc82d9e8df47ce1c2a5f171ff7b1716f53597bcdada14fb5809cba91","get-02":"76af996432dcf06acaeb7bfc2a249b1ee9f8c2b9eebf5f9b9e98a5950009da8b","get-03":"5bdc86aad81ca158f88b8182fa40a7098e4365f53a62e04ddf2b955779ad43d3","get-04":"c6b67bc02b98b44521ed6aecf0f2de592f78cd4a00d94150287bc4d4ca17042b","get-05":"7d67b9b7017f49fa2bb1bdce762ec1815ba8f410cd91942a47776a3b22844a84","get-06":"80f18e3ebf70a95dd5ebd0ccb21ec397265feab6613d9e1177fc3d3a5c84f352","core65-in-01":"b65f1c2f3265b0e3ff390cde3d8627e70231a50c26ad2fbde5dbbb73dd120420","core65-off-01":"0f584887710cd6776fc159f3098f3dcd5ee614a3e538a524b117c2f59ccd082f","core65-up-01":"83693c2f22d060e95970a144e2123bf95ebda0e1b6c63e72fd63d1cbf360c73f","core65-down-01":"7c0415941e2343f7e2467ea8307c07c0c041798fbd001a9b324dffd56dd73878","core65-across-01":"00b0dfa346d7b2013fe9a9ac07a99cd68ceb20a3841cb1139c3f6ce5c74d6023","core65-to-01":"7ea86ece2658bac3e3a49d3baa87289ceb312bfe45d23c44d72943ad178697c6","core65-contrast-24-up":"21f3db8f902d846698f675ad24debd6d32552b670346c2d022ac84ca172e4220","core65-contrast-26-over":"98bc76bceb0b6a7690abdebe9c1a11687e7abc5e318fa8c47e99c9a313cff1ad","core65-contrast-30-to":"4c77e2d8092d670e6ec55e84aa00dcf6b2ca98a6cdd4bf6dc884503e370d6e94","core65-contrast-32-by":"67402a8088e3f5a6b60294136edff29250efffaa5eea826219f160be4048fa4f"}
DIAGRAM_KEYS.update({"take-01":"3bf0aa5ba28f5d894e885e520974c7963028032029afe32489df04e8841ed7ae","take-02":"2d4276930e251ceb7b32037026ab3db4a48e7b774e737e03d71a85fd842a9e12","take-03":"d4084901d839977bc1ea6c2f9cdaaad8801db33281192e7682790c1e4dc70ce2","take-04":"904ee352c8327d7518015ac317404c27ffcfbf02982d61f718adeb6ad26c42c1","take-05":"5427b5ab57538f700bce8bd4e531d9c5a0135b5b1c71f2d23d41578ce92f2257"})

DIAGRAM_KEYS.update({"core65-at-01":"9f466ef9de14989236cf30d7573a17edb98ba050e2854106a576d6bb20631035","core65-contrast-29-with":"4dc149db241aa44a99ddd7d45699d62ce394e7a84d462af8e4870b62160a4f2e","core65-contrast-31-from":"6833ca401a6c4b1317bcdc89cacfeeb9cad103328529ac869d17d82e67ce6515"})

DIAGRAM_KEYS.update({"core65-come-01":"3d23b7bbba95b71bdf897b98800c4cf682eaa3a8be48b886014c6ade75e81daa","core65-feel-01":"77444f0cf976d80e0988d3d3bb911f62f67fc2786327fed65a27d80296fccfcc","core65-need-01":"5beb7ee8d5216ff668baa7e10df07279bd09c62b2321ba4e12a8c9763e79908b","core65-out-01":"93e84947e09690dd5f5cff5c9a8a5f11a03e936eb88d8d246d51539a50a6a285"})

DIAGRAM_KEYS.update({"go-03":"f19160f18d6c1a4d641e9f4a94a94903e0a0cbdbe93766646c2d8ec007cb6c81","core65-contrast-02-make":"fd09f523dbb26fbd045e569d3f05104faf3479bd267797e059effc0b1ad1895b","core65-contrast-03-do":"2e35bd2adf31755433122f4e00a7e03628ce69533f02f1f530261716f0d04daa","have-04":"3e94c4a45443e55c0fe9f8a3329171a12106ce25df855d2bce714a0144e468c2","give-02":"51bff8904e56fc7bb59827b12f09562c020537495b0285a312ddb377ab658aa0","set-03":"135091623f6780396302ac6105508c9f5bbf02412a7e8a3dbde93420fa2f6865","put-05":"21e1a862b070e875410c9e09e5a42230471a5678bf946676f56f4e0ff13e39a8","core65-contrast-05-be":"0cd4ead36fd0a7395a0ba3c197ef4134f00b06bbd603cc7b1ba5e62a15c033de","core65-contrast-11-try":"68e6d17af1b52cecf86218fae6580e1abb6d142dfefad2f916b11db878444c54","core65-contrast-16-see":"fa948cd0004ef391d93399ce841e081512bc3373b89a84d44ba152c1f2c46bdb"})

DIAGRAM_KEYS.update({"core65-contrast-09-let":"1dec36ace9742f2137b9d35f6d86727c5c5e2d4881f86716c8423fed4473f739","core65-happen-01":"5d8da1e0631b4262bea08e1b6eb2fc27661905e7b916053e57b61807d40d6caa","core65-contrast-12-know":"9c634c24a625752f29cefdf5b43b24114fe8f645fc4c6e3571dbeafc56e6e084","core65-find-01":"5aa7cef58243f342d03464c0c4bd0e88af03d66b5376aef54abbaf5b1c6b1b5f"})

DIAGRAM_KEYS.update({"core65-tell-01":"e8d2ca7e0659ebd47aa7a35ad6653ce7bc92dfeebf758622bd68d3c7e5ffacb3","core65-ask-01":"49aacd66b29ab65a2a3821e85546d6e60baecee76efa4e95f51b3023dc7192e9","core65-contrast-28-for":"c13ad0f5248b307619770f4b9fd3d6de3e27e09c8d090a76217a52a0cf71e64b","core65-like-01":"8fe7113ee9e54aa15277ed6c0a4111cf52de94e4dc7e10fb43b1cb981f9f0cf8","core65-contrast-17-look":"53b1b689187938a4faebb9693eb32044bbe74cbcc24778d638474312b2fb0b76","core65-if-01":"4f181fd04731e61f966aca7b2ac36fe375711317c752e9eadda28b9bd263465c"})

DIAGRAM_KEYS.update({"core65-want-01":"85321bf1cc39fa7a84b3d0cca158b3ef671c7b0f2bb4a1f2e7d04160fa7e7fdc","core65-say-01":"3b6b0925ff142b82f9d988e2bb17066e314e43a7756eb048b65cda5d7c4d0ae6","core65-talk-01":"78d56f8e441de4c9213b8cd43fd85c8b87d47bb205add8c42d2993f3f99b012d","core65-call-01":"cf105ddbe65e1f6cd7c69603e3b2aa66a4f9e7dd4c6fbe7a14d743b562838327","core65-but-01":"0a2454c3d8946d03e7b6b39b097c69e113b1cf61189ccd51b6f62852c9670c6c","core65-so-01":"26f6c94d1b14acb30da0f35c26979b1c41d1b6a726c7ff63b646a0251c1854a8","core65-contrast-34-while":"7b893a674143a0ece0a037b4b2937324539efd79194c34ca1c9a242bd10a0343","core65-contrast-36-until":"c32486a17e3015c276d2741106e878e0c18a66c0d0c4ed313450e1bb562df628"})

DIAGRAM_KEYS.update({"core65-think-01":"9373985ce0c406475e3516fab4dc64995cce4986dc8096d47e4e4d1931d6063e","core65-contrast-14-mean":"abdb4a4c983dd2463d8ca17750c4523b0225094f464610996f24b5be4fbd2e2e","core65-believe-01":"73fceebd2c5a14dd616b568553d6a44021fa7e8f0f4e516eca8f4b862bc81a9c","core65-contrast-22-on":"7d4ba130642e12058078670e3aecb3562c1728dc9b1c2187cb161f7b78d17329","core65-contrast-35-since":"3516477dac1b5185b23f3643c393e1bc10691bcea34415e255986feca11e7245","core65-whether-01":"0127dbbab73fc5a8557dd31b0959d12b8010ce0531e70261b7f2fb9945f500d5","core65-contrast-38-can":"9497bc58e2874d1a49401584b75a06c6943f3a261feaa1ca00f3dc8d065b3733","core65-could-01":"d9afa1404ef873211968a50c98595503d7325a28dbbd4913f6efda67e7fc33c3","core65-contrast-40-will":"2b977a5f1f5eb419131c369f800c87c860fe490e7ca7080d6b6cd287958bdbde","core65-contrast-41-would":"8d9d2b7fd34b4757b54dd95b05dee8e04619a3c31db43ef8b2ec57d783bcd476","core65-should-01":"caeef5d854a01b09a5605adff4930e45b8e7ad4b8fc9b59d9b6ad499768ff264","core65-must-01":"3a0253f4aab83465415a83321b0f87a62d403c2b0268fd60d4ce8c1ef4d0278e","core65-contrast-44-just":"be3ba90da5bb598c812d10110c4f2dac45e38eeabeeccb1cd5080c1c26ff7b3b","core65-still-01":"3950f0f924ed7fe3ba1f091e1ef8c8c9c2c2a50772d8273e4fe1926d839ebaca","core65-contrast-46-even":"10879a35822256b845b244ecdf8518dc870a347fd5f0b3dfefeb59d1c62a0686"})


# A compact, deterministic pictogram grammar for the remaining constructions.
# The recipes specify distinct objects, panels and relations; no text is drawn.
BATCH_RECIPES = {
  "core65-contrast-01-get": [
    "room,bag,scatter",
    "room,bag,check",
    "door,people",
    "sequence"
  ],
  "go-01": [
    "home,person",
    "train,rails",
    "office,person",
    "sequence"
  ],
  "go-04": [
    "people,doc",
    "person,alert,doc",
    "people,doc,check",
    "sequence"
  ],
  "go-02": [
    "office,person,stress",
    "park,walker",
    "home,calm",
    "sequence"
  ],
  "go-05": [
    "calendar,people,check",
    "booking,doc",
    "check",
    "condition"
  ],
  "make-02": [
    "home,home2",
    "person,question",
    "home,check",
    "choice"
  ],
  "make-04": [
    "person,sad",
    "mail,heart",
    "person,happy",
    "sequence"
  ],
  "make-05": [
    "train,delay",
    "station,people,clock",
    "train,rails",
    "sequence"
  ],
  "make-03": [
    "person,book",
    "book,person,progress",
    "goal,progress",
    "sequence"
  ],
  "make-01": [
    "vegetables,pot",
    "cook,pot",
    "meal,people",
    "sequence"
  ],
  "do-05": [
    "person,key",
    "question,person",
    "key,home",
    "question"
  ],
  "do-02": [
    "computer,computer2",
    "person,magnifier,doc",
    "question,computer",
    "sequence"
  ],
  "do-04": [
    "mail,alert,mail",
    "person,doc,alert",
    "person,tools",
    "sequence"
  ],
  "do-01": [
    "office,person",
    "cart,food",
    "home,people",
    "sequence"
  ],
  "do-03": [
    "person,interview",
    "person,doc,speech",
    "goal,question",
    "sequence"
  ],
  "have-05": [
    "person,doc",
    "doc,check",
    "people,doc",
    "sequence"
  ],
  "have-01": [
    "person,bag,key",
    "bag,key",
    "home,person",
    "contain"
  ],
  "have-02": [
    "person,speech",
    "people,speech",
    "people,doc",
    "sequence"
  ],
  "have-03": [
    "person,card,alert",
    "phone,person",
    "card,question",
    "sequence"
  ],
  "give-05": [
    "car,alert",
    "person,sad,person",
    "car,person,question",
    "sequence"
  ],
  "give-04": [
    "person,doc",
    "speaker,board",
    "people,question",
    "sequence"
  ],
  "give-01": [
    "person,key",
    "key,person",
    "plant,home",
    "sequence"
  ],
  "give-03": [
    "person,office",
    "door,question",
    "person,doc",
    "thought"
  ],
  "set-04": [
    "calendar,question",
    "people,calendar",
    "calendar,question",
    "condition"
  ],
  "set-05": [
    "person,phone",
    "calendar,people",
    "computer,alert",
    "question"
  ],
  "set-01": [
    "person,speech",
    "calendar,speech",
    "goal",
    "sequence"
  ],
  "set-02": [
    "coin,calendar",
    "budget,coin",
    "bag,train",
    "sequence"
  ],
  "put-01": [
    "person,doc",
    "doc,desk",
    "person,desk",
    "sequence"
  ],
  "put-03": [
    "person,speech",
    "doc,complex",
    "doc,simple",
    "sequence"
  ],
  "put-04": [
    "calendar,bag",
    "rain,people,alert",
    "calendar2,bag",
    "sequence"
  ],
  "put-02": [
    "calendar,clock",
    "people,doc,stress",
    "rocket,question",
    "sequence"
  ],
  "core65-contrast-04-be": [
    "school",
    "teacher,board",
    "people,book",
    "scene"
  ],
  "core65-be-01": [
    "bag,person",
    "door,people",
    "clock7",
    "scene"
  ],
  "core65-contrast-06-come": [
    "shop,person",
    "walker",
    "shop,people",
    "return"
  ],
  "core65-contrast-07-come": [
    "person,goal",
    "book,progress",
    "goal,check",
    "sequence"
  ],
  "core65-let-01": [
    "plane,station",
    "person,phone",
    "mail,person",
    "sequence"
  ],
  "core65-contrast-08-let": [
    "person,door",
    "dooropen,person",
    "people,home",
    "sequence"
  ],
  "core65-try-01": [
    "lock,alert",
    "person,computer",
    "lock,question",
    "sequence"
  ],
  "core65-contrast-10-try": [
    "doc,moon",
    "person,doc",
    "doc,question",
    "thought"
  ],
  "core65-know-01": [
    "person,doc,check",
    "person,speech",
    "person,listen",
    "scene"
  ],
  "core65-contrast-13-think": [
    "person,doc",
    "clock,progress",
    "question",
    "thought"
  ],
  "core65-mean-01": [
    "person,speech,person",
    "speech,alert",
    "person,listen,speech",
    "sequence"
  ],
  "core65-contrast-15-believe": [
    "person,alert",
    "person,heart",
    "person,goal",
    "sequence"
  ],
  "core65-see-01": [
    "person,receipt",
    "receipt,coin",
    "person,check",
    "sequence"
  ],
  "core65-look-01": [
    "person,bag",
    "desk,magnifier",
    "key,question",
    "question"
  ],
  "core65-contrast-18-find": [
    "person,stress",
    "speech,alert",
    "person,question",
    "scene"
  ],
  "core65-contrast-19-feel": [
    "meal,person",
    "walker,moon",
    "heart",
    "thought"
  ],
  "core65-contrast-20-like": [
    "person,phone",
    "table,people",
    "calendar,question",
    "question"
  ],
  "core65-contrast-21-in": [
    "calendar,clock",
    "people,doc",
    "alert",
    "condition"
  ],
  "core65-on-01": [
    "calendarMon",
    "people,table",
    "calendarMon",
    "scene"
  ],
  "core65-contrast-23-off": [
    "calendar,office",
    "calendar2,office,ban",
    "people,speech",
    "sequence"
  ],
  "core65-contrast-25-down": [
    "person,speech",
    "pen,doc",
    "doc,pin",
    "sequence"
  ],
  "core65-over-01": [
    "people,doc",
    "magnifier,doc",
    "people,table",
    "sequence"
  ],
  "core65-contrast-27-across": [
    "person,desk",
    "desk,scatter",
    "photo,magnifier",
    "sequence"
  ],
  "core65-for-01": [
    "people,station",
    "clockHour",
    "bus,people",
    "sequence"
  ],
  "core65-with-01": [
    "person,meal",
    "table,people",
    "person,meal",
    "scene"
  ],
  "core65-from-01": [
    "office,person",
    "mail",
    "person,happy",
    "sequence"
  ],
  "core65-by-01": [
    "calendarFri,doc",
    "doc,mail",
    "calendarFri,check",
    "deadline"
  ],
  "core65-contrast-33-so": [
    "doc,complex",
    "person,stress",
    "person,question,person",
    "sequence"
  ],
  "core65-while-01": [
    "station,person",
    "person,book",
    "bus,question",
    "duration"
  ],
  "core65-since-01": [
    "calendarMon,doc",
    "person,doc",
    "doc,progress",
    "duration"
  ],
  "core65-until-01": [
    "person,clock",
    "clockNoon",
    "person,door",
    "deadline"
  ],
  "core65-contrast-37-whether": [
    "charger,phone",
    "person,question",
    "battery,question",
    "choice"
  ],
  "core65-can-01": [
    "meal",
    "computer,alert",
    "person,tools,person",
    "thought"
  ],
  "core65-contrast-39-could": [
    "rain,cloud",
    "train,clock",
    "delay,question",
    "condition"
  ],
  "core65-will-01": [
    "station,people",
    "clockTen",
    "train,rails",
    "thought"
  ],
  "core65-would-01": [
    "person,window",
    "person,speech",
    "windowclosed,question",
    "question"
  ],
  "core65-contrast-42-should": [
    "truck",
    "home,pin",
    "truck,question",
    "thought"
  ],
  "core65-contrast-43-must": [
    "moon,person,computer",
    "person,doc",
    "person,tired",
    "thought"
  ],
  "core65-just-01": [
    "bag,hotel",
    "person,hotel",
    "person,phone",
    "sequence"
  ],
  "core65-contrast-45-still": [
    "rain,people",
    "rain,walker",
    "walker",
    "sequence"
  ],
  "core65-even-01": [
    "doc,check",
    "doc,progress",
    "doc,star",
    "sequence"
  ]
}
DIAGRAM_KEYS.update({"core65-contrast-01-get":"72d3812616a2cf63ddfa0e48773728a69b35b681c057e0c7f0c06b638c51b60a","go-01":"153570e49bb161615be723205037d6161253a5c76159f8775dca126f0a33c397","go-04":"c5d729780dc97ee3841b8e868eb76fc2278088b6e2ec6a2a137d846ac66a904d","go-02":"b6b414e1ec83c7fc1d15347a8b6db815f33dd0b73d41bc99adac19a3ad00ab9d","go-05":"18c7820b284bc4de43faa8d60a58fd07b55b7784ded3b11edb5bb1cd213866f3","make-02":"600e1490697b7f7a8021fedaad3f39370ba5b0247169b06f32f6d3518d76c08a","make-04":"f1f21209289b10642b2f21e3d4d558efd135fe378c54c34cff6d2a82fc8b7e20","make-05":"2dc6918e6818a4f31954daf65ba68932029b78ed3e5a326313b7ae864646f472","make-03":"6d4013fafb982716fdd8cc8cb2001e678cc07f1e06abc68505318ae4a011b4e2","make-01":"f744f10204ab13ba885946e5cdf5561aa8ac9ee1eee8cf82efc07ef8b33618c4","do-05":"02856ae6f82245fa72b1aece34dddc60a29010d517bb5490971947caa7567634","do-02":"4ddf1c8d329155971bfd5ae57a656368bfb8fe381317cb059b35afe5ab696f1a","do-04":"2c3e5b8fb8960054a17ab0622853513ada755cc78c65cc9883980393b8d92dca","do-01":"61cecc66f3bfa5e3ce5117927203ff42b0bc46c4464adf326535acc0d51f4a85","do-03":"eb4e85c311c5c5d72f5e4040bb3d607af2981d698b803029f78070ecb54f3504","have-05":"6b42e0a1ad69cbb726810783168be32665aa0bc8003061c31297daf64cb7b78a","have-01":"44084f7ca63f1fd32c986b8ccc02bf0ef9ec085b57360480893ee3221ebbd35a","have-02":"dd28ccb67a7ac9cc1fbff78a00f440c2fbd1faf824c08f9ff8f05a21534eb603","have-03":"d116c8f7282ec87311253c14375c121051e137257fb4dd8db0451339b361d41e","give-05":"9d96a4040f0bac9f0624825df3ca3a9df03a0117c281bf1f5463ddc7a8ea8958","give-04":"82c30648dbdc15b9bc5cd1b9907aa41770c15f416003c52c372d6deb1c0d5f3d","give-01":"0d0e25ca8fdce0bbbe4dc792b0750ad819d5f7be4e8a216fd4b9af96d3a0684a","give-03":"45957d05f26927b0448acec0165071d0147fc9c89c663cf14082c6f3d9239ce3","set-04":"89f3c6f13c6d46eefb9edc674e699cd2aa1b9d34406363f40e3a4cbb3891937c","set-05":"114b7b26a9f5fe98dbe4d9d19ae94ffc3c29dc9becfeaed310d2fedb95b8b268","set-01":"fb68856371e0cccee7b9d20e79b65135cff4b2282953a54d6a80e1b67f424637","set-02":"a027da7766233306bdf2c60e92d9e814d4f973100ebc18160147951af5b3ea8e","put-01":"3159d854be3563de32f5e1d3d57b389b21ae1a0e4e7fea6ff3076c1787635646","put-03":"95da33aac67d0c62d8647c6944c445613c6d236316a0155c65bf5f4a6501b751","put-04":"b7c4de6d0c72fefbb56823c4f87ea111509b90cac6de8f578de8c2f7bbc2bceb","put-02":"3360e678022871a1dbd55be5cbc54bc55eb8ef9d9521e0888c6f9b5ac63e2580","core65-contrast-04-be":"86534f0ea5c521b12aa07abf8974489e1df987b8fe6ff38eb8cb01ed171f247f","core65-be-01":"df9c6462c1298ba7eb927ad187a887abaddafc88110f314a1d5d56e4ace1c4e2","core65-contrast-06-come":"639a74ba57b690de79ea23bce28dad37b480baefc07b5e021ab9a9a606551dfb","core65-contrast-07-come":"bd5ef2f3db4a0a4835c964fad27b63b38004bde3d0765d51836c6730f23ed232","core65-let-01":"aba5680a2cb52dd963e31e56d40c76206e2f7ef207c737aadf8bae0d9f777d24","core65-contrast-08-let":"8c9f3ecaecd9af718abbfaaa110a88f8d5d90f4c0e633fbd5b3b4d736d6f9cd9","core65-try-01":"03929307b32e146cfbe945d1eb61810488832c01c0ea4df30acf1110c0706c09","core65-contrast-10-try":"9f5089b6f5d69b23a1e776a6f7a7bc14941d1d8155cfa4df9d0f14b2e01d47a9","core65-know-01":"99456bc9c14cce85361d5c3c538ebeecfc281a4672efd2e1f998d4d97564d7f5","core65-contrast-13-think":"fe288b27ab27de7f1d2937abcf891cdf41cd4c3f3116c38c09e41bb2e91df1ad","core65-mean-01":"d94668ac4b7683c5d96bb177020a7feb772114477b44ca8ce54a94796a09a1dc","core65-contrast-15-believe":"74ca4a4eaf92280191e62280399f1b7248747336ee61aebe38ca36213f9f4ddc","core65-see-01":"12ab6794a45fbc3c40a634abc4c8bf5e5d77031e864f4f1da059895a363d6c91","core65-look-01":"195f3e7734cbf28a926bf83255c9aaa9cb62be9b481d9e5c7ca4caeb757dfe94","core65-contrast-18-find":"01d52557da5fafd1c8ac416db1924a04238fae3222913dba8cda837d88144006","core65-contrast-19-feel":"6f7ffbd9ea0599f9350002e1b73466426f135e9994fbbeaa4b6cc0a07b1257ed","core65-contrast-20-like":"3397e6e4e44186a2d10701e6de0e36ed3506db1928ade1adbda46504005543aa","core65-contrast-21-in":"3945aa74a34b2d4db4d43129b3132225f0812a133a1c48f5ac8bcd0ab3697210","core65-on-01":"6ce25b406685b92e2c3abbbadb4c200e21607f89cfe75fdd8357435b14f58b9c","core65-contrast-23-off":"e16f4c8f7376e88bcec9fef616b622a27c22e0882908bb56c87f97575a0022ea","core65-contrast-25-down":"8858ddcb0545c4fbfd4ebd2f3427c6c5d7d0de5b3e90bb82df9e75c8a999aead","core65-over-01":"4ac50d5e54495cc696e56ae2fbbed4a51702ff01972ed2bd8e28e52149017be0","core65-contrast-27-across":"ca01d0b7ad711fb88a257db9f9b4cc1ce3768af432cde83d7f6fd9377f034093","core65-for-01":"8399031a20c4c9ec62c0fc56d79b970db4708ba23631958f7bcdcb8769dc1e8b","core65-with-01":"abc7a3ddb8ecf8cf6492acb198319d64881dd973e6a86ea2c2add4b613246075","core65-from-01":"ab6bec759f772a27cd29bef9b520666f84ff370918e9699183201d45557352f5","core65-by-01":"ae4fa2f3b99daa78ebef237ec01a8c4c1517feb1d1c7534c8ac340544b3f64fa","core65-contrast-33-so":"35decd9444cec70b341044d3e7c11ceaa894e14647f50d5e5aaad0b0cde7b27d","core65-while-01":"46a3bb162b33af16615625663cf6a7b87bbf1bf60b62898c5c0321c896037be2","core65-since-01":"2cbc63ad63e5a94d9a5ac8a3cd3a998ae58cf26ed9cf3166988c45463d53e9f6","core65-until-01":"0570de2decf437c69f881ecca012e5654e83c8638daaad398d1b06d3ff7ca34a","core65-contrast-37-whether":"bc3829870341c356c3bdf9e4dbfe01bc920a364e00912b7ea5c03e631ff0df06","core65-can-01":"5dccee89405424c388690fc40ca762daf8d0bbf2def4ce8eb83fb4e679881fb6","core65-contrast-39-could":"e8c4f37102edf3aeb394460c2f7e68110b03ee1e04a372234459ac1e673d11c7","core65-will-01":"ecb2999018c12fa2a526d48263f58f4155d1f678d9e83cb8ed63017bb5044623","core65-would-01":"4175bfb00a21977f45488eee54c044f8a9f3df2eaea10500417a0fa3cae90993","core65-contrast-42-should":"d0d6877efec9c957a6ba7e86857ed924fa3dd80b914eeadec34ea9c07117a270","core65-contrast-43-must":"9a3c41911d7f0353f39e0c98b7d1ca30c4a1c4eb729b55e651f269a803c51039","core65-just-01":"7c0c501271c5c884cad92dc9bbcce51668e27cf007d7983b8b90bb5bed71eaa7","core65-contrast-45-still":"0e5f676a9fbaa9b7b5a4df896183713f241d481ee2b53bb65b6556999c5e9860","core65-even-01":"83569ab5aae3768829987fe615254e7356aaee7f8d52f77d3b60e8ec3717edf1"})

# Explicit semantic geometry for previously unapproved diagrams only.
BATCH_RELATIONAL_LAYOUTS = {
  "go-02": "office,81,108,1.15;park,322,163,2.1;walker,321,248,1.55;home,557,108,1.1;stress,81,237,1.1|a,140,224,231,224;l,205,318,450,318",
  "go-04": "teamdoc,109,201,2.0;alert,318,101,.9;walker,318,243,1.3;teamdoc,531,201,2.0|a,210,205,254,205;a,380,205,430,205;d,317,230,317,135",
  "go-05": "calendar,125,164,1.6;people,125,277,1.0;check,255,178,.8;booking,493,207,1.7|t,393,86,594,312;a,290,183,390,183",
  "make-02": "home,118,137,1.45;home2,118,282,1.45;person,325,218,1.65;question,511,218,1.1|l,190,137,233,137;l,190,282,233,282;l,233,137,233,282;a,233,210,260,210;d,398,210,453,210",
  "make-03": "workdesk,105,208,1.85;goaltrack,412,218,3.25;book,105,67,.9|a,205,208,250,208",
  "make-04": "sad,116,205,1.8;mail,320,184,1.55;heart,320,277,.75;happy,525,205,1.8|a,185,200,235,200;a,402,200,451,200;l,55,285,585,285",
  "do-01": "office,79,167,1.1;shopping,321,215,2.45;home,561,167,1.1|a,136,212,205,212;a,435,212,502,212;l,213,313,429,313",
  "do-03": "interviewpair,230,215,3.0;goal,521,145,1.2;question,521,261,.8|d,379,210,447,210;t,450,66,593,331",
  "do-05": "talkpair,310,224,3.0;key,264,75,1.0;question,368,75,.8|t,199,19,429,131;l,305,131,263,169",
  "have-01": "person,143,221,1.9;bagkey,429,212,2.65|l,173,214,301,214;l,71,306,555,306",
  "give-01": "handoff,285,215,3.35;plant,542,238,1.15|l,120,330,605,330",
  "give-03": "person,118,219,1.65;opportunity,442,209,2.55;question,560,77,.75|t,302,56,602,332;d,193,213,302,213",
  "give-04": "presentation,328,212,3.65;calendarFri,90,87,.9|t,142,54,589,362;d,124,103,166,121",
  "give-05": "driving,113,220,1.75;alert,113,87,.8;supportpair,320,215,1.8;driving,530,220,1.6;question,547,88,.7|a,196,215,225,215;d,411,215,453,215;t,446,38,612,320",
  "set-01": "talkpair,125,212,2.05;calendar,319,111,1.1;goaltrack,450,248,2.85|a,226,205,276,205;l,318,166,318,200",
  "set-02": "budgetcap,255,210,3.4;bag,530,192,1.5;train,530,287,.85|a,421,210,462,210",
  "set-04": "people,115,187,1.6;calendar,115,295,1.0;calendar,460,215,2.45;question,553,111,.8|d,211,218,332,218;t,328,62,608,346",
  "set-05": "phoneperson,135,214,2.0;meeting,435,202,2.55;calendar,436,63,.9;alert,565,304,.7|t,306,24,601,337;d,226,206,307,206",
  "put-01": "person,106,208,1.7;doc,263,136,1.15;docdesk,467,238,2.35|a,316,154,414,198;l,367,331,582,331",
  "put-02": "calendar,110,110,1.45;clock,110,255,1.35;pressuredteam,446,211,2.8|a,192,172,300,200;a,186,246,300,223",
  "put-04": "calendar,126,172,1.7;bag,126,285,.9;rain,320,106,1.25;people,320,225,.95;calendar2,528,172,1.7;bag,528,285,.9|a,213,197,438,197",
  "core65-contrast-01-get": "unpacked,116,213,1.8;packed,345,213,2.0;people,552,204,1.4|a,203,214,244,214;l,439,86,439,332;d,485,211,441,211",
  "core65-contrast-04-be": "presentation,328,218,3.65;school,88,107,1.0|l,146,335,579,335",
  "core65-contrast-08-let": "doorentry,320,214,3.5|l,122,339,519,339",
  "core65-contrast-13-think": "person,130,232,1.8;doc,355,172,1.25;clock,516,172,1.25;question,437,280,.8|t,271,57,603,336;d,198,220,270,220;a,417,170,452,170",
  "core65-contrast-15-believe": "practiceerror,118,202,1.85;supportpair,410,218,2.65|a,212,207,273,207;l,275,325,557,325",
  "core65-contrast-18-find": "nervousspeech,318,210,3.4|l,131,340,509,340",
  "core65-contrast-19-feel": "lunchpair,125,214,2.05;park,446,150,1.8;walker,440,254,1.45;moon,554,91,.65;heart,552,284,.65|t,306,35,608,334;d,221,210,304,210",
  "core65-contrast-21-in": "calendar,105,125,1.5;clock,105,260,1.4;teamdoc,365,211,2.15;alert,554,208,1.15|d,180,210,256,210;d,465,210,494,210;t,490,125,617,288",
  "core65-contrast-23-off": "calendar2,116,136,1.65;office,116,278,1.15;ban,116,276,.85;talkpair,463,218,2.45|a,205,213,339,213;t,337,65,595,339",
  "core65-contrast-27-across": "photoDesk,318,216,3.3|l,148,335,491,335",
  "core65-contrast-33-so": "complex,125,208,1.95;nervousspeech,445,215,2.55|a,223,209,315,209",
  "core65-contrast-37-whether": "charging,174,210,2.65;batteryfull,505,111,1.3;batteryempty,505,287,1.3;question,364,207,.8|d,300,204,433,112;d,300,217,433,284;t,430,40,591,177;t,430,219,591,355",
  "core65-contrast-39-could": "rain,126,188,1.7;train,455,193,1.7;delay,455,295,1.0;question,565,99,.75|d,212,192,332,192;t,330,43,609,355",
  "core65-contrast-42-should": "truck,171,210,2.15;home,470,210,2.0;clockTen,330,80,.95|d,274,210,367,210;t,366,107,576,327",
  "core65-contrast-43-must": "workdesk,140,225,2.15;moon,113,84,.9;person,359,231,1.45;tired,532,135,1.35|t,453,43,606,228;d,409,204,454,166;l,56,316,433,316",
  "core65-contrast-45-still": "rain,111,105,1.5;walkrain,395,223,3.2|a,192,207,231,207;l,229,345,570,345",
  "core65-be-01": "packed,210,225,2.9;clock7,508,144,1.6|l,408,76,408,318;a,367,205,400,205;l,85,345,560,345",
  "core65-know-01": "solvedstudent,153,218,2.45;talkpair,468,218,2.45|l,299,64,299,337;d,264,218,320,218",
  "core65-mean-01": "interruptpair,140,214,2.35;talkpair,476,214,2.35|a,259,214,355,214",
  "core65-see-01": "receiptpair,317,210,3.5|l,132,340,511,340",
  "core65-look-01": "searchdesk,315,224,3.4;key,531,74,.9;question,584,74,.55|t,471,21,617,127",
  "core65-on-01": "calendarMon,140,202,2.6;meeting,470,216,2.6|a,276,205,335,205",
  "core65-over-01": "teamdoc,184,210,3.0;meeting,510,214,1.9|a,333,208,414,208",
  "core65-for-01": "waiting,124,208,2.05;clockHour,320,136,1.6;bus,526,212,1.8|l,126,315,526,315;e,126,315,526,315;a,240,208,253,208;a,390,208,433,208",
  "core65-with-01": "lunchpair,320,216,3.5|l,133,342,507,342",
  "core65-from-01": "office,90,105,1.1;phoneperson,105,235,1.55;mail,321,195,1.4;phoneperson,535,235,1.55|a,179,207,246,207;a,391,207,465,207;l,43,317,604,317",
  "core65-by-01": "doc,102,185,1.55;mail,305,185,1.3;calendarFri,520,185,1.75|a,179,185,234,185;a,373,185,423,185;e,95,310,520,310;v,520,289,520,331",
  "core65-while-01": "readwait,250,215,3.0;bus,528,145,1.4|t,448,68,607,236;e,104,341,415,341;d,401,210,449,210",
  "core65-since-01": "calendarMon,111,147,1.6;workdesk,351,207,2.5;doc,565,205,1.15|e,111,331,552,331;a,552,331,614,331;l,111,302,111,351",
  "core65-until-01": "waiting,130,209,2.0;clockNoon,324,159,1.6;walker,528,216,1.7;door,582,116,.8|e,105,320,324,320;v,324,296,324,342;a,405,211,454,211",
  "core65-can-01": "meal,111,210,1.55;helpdesk,445,220,2.75|a,189,208,298,208;t,299,58,602,348",
  "core65-just-01": "hotel,190,188,2.55;phoneperson,448,223,2.3;bag,536,284,.9|a,320,222,348,222;l,54,337,592,337",
  "core65-even-01": "qualitygood,155,215,2.7;qualitybetter,488,215,2.7|a,292,215,350,215"
}

def render_batch_diagram(id,path):
    from PIL import Image, ImageDraw
    from math import sin,cos,pi,atan2
    im=Image.new("RGB",(640,400),"white");d=ImageDraw.Draw(im)
    ink="#273746"; blue="#2679B5"; pale="#EAF3FA"; gray="#AAB8C3"; green="#4C8D6B"; red="#B54C3D"; gold="#C18B25"
    def draw_icon(name,x,y,s=1.0):
        def pt(a,b):return (round(x+a*s),round(y+b*s))
        def line(points,c=ink,w=3):d.line([pt(*p) for p in points],fill=c,width=max(1,round(w*s)),joint="curve")
        def rect(a,b,c,e,fill="white",outline=ink,w=2):d.rounded_rectangle((*pt(a,b),*pt(c,e)),radius=max(1,round(4*s)),fill=fill,outline=outline,width=max(1,round(w*s)))
        def ell(a,b,c,e,fill="white",outline=ink,w=2):d.ellipse((*pt(a,b),*pt(c,e)),fill=fill,outline=outline,width=max(1,round(w*s)))
        def poly(points,fill=pale,outline=ink):d.polygon([pt(*p) for p in points],fill=fill,outline=outline)
        def arc(a,b,c,e,start,end,col=ink,w=3):d.arc((*pt(a,b),*pt(c,e)),start,end,fill=col,width=max(1,round(w*s)))
        def tick(cx,cy,c=green):line([(cx-10,cy),(cx-3,cy+7),(cx+12,cy-10)],c,4)
        def cross(cx,cy,c=red):line([(cx-9,cy-9),(cx+9,cy+9)],c,4);line([(cx+9,cy-9),(cx-9,cy+9)],c,4)
        def person(cx=45,cy=42,mood=0,walk=False):
            ell(cx-10,cy-29,cx+10,cy-9,pale)
            if mood:arc(cx-5,cy-21,cx+5,cy-13,0 if mood>0 else 180,180 if mood>0 else 360,ink,2)
            line([(cx,cy-9),(cx,cy+20),(cx-13,cy+42)])
            line([(cx,cy+20),(cx+16,cy+35 if walk else cy+42)])
            line([(cx-15,cy+7),(cx,cy-3),(cx+15,cy+7)])
        def doc(a=20,b=12,c=70,e=76):
            rect(a,b,c,e,pale)
            for h in (b+15,b+27,b+39,b+51):
                if h<e-5:line([(a+8,h),(c-8,h)],gray,2)
        def home(a=9,b=30,c=81,e=84):
            poly([(a-5,b),(45,b-23),(c+5,b)])
            rect(a,b,c,e)
            rect(38,e-28,53,e,pale);rect(a+8,b+10,a+24,b+26,pale)
        if name in ("person","walker","happy","sad","tired","stress","calm","listen"):
            person(mood=1 if name in ("happy","calm") else -1 if name in ("sad","tired","stress") else 0,walk=name=="walker")
            if name=="stress":
                for a,b in ((17,11),(73,12),(10,31)):line([(a,b),(a-5,b-7)],red,3)
            if name=="listen":arc(55,17,76,40,270,90,blue,3)
        elif name=="people":
            person(24,42);person(66,42)
        elif name in ("home","home2","room"):
            home()
            if name=="home2":rect(57,42,72,58,pale,blue)
            if name=="room":line([(12,69),(79,69)],gray,2)
        elif name in ("office","school","hotel","station","shop"):
            rect(9,13,81,84,pale);rect(37,60,54,84)
            for a in (18,56):
                for b in (23,43):rect(a,b,a+16,b+13)
            if name=="school":poly([(8,13),(45,1),(82,13)])
            elif name=="hotel":rect(21,7,69,16,pale,blue)
            elif name=="station":line([(3,86),(87,86)],blue,4)
            elif name=="shop":poly([(4,27),(16,12),(74,12),(86,27)],pale)
        elif name in ("train","bus","truck","car"):
            rect(5,31,85,69,pale);rect(14,38,35,52);rect(41,38,63,52)
            if name=="truck":rect(5,17,57,62,pale)
            if name=="train":line([(4,83),(86,83)],gray,3);line([(13,76),(77,76)],gray,2)
            ell(16,62,29,75,pale);ell(62,62,75,75,pale)
        elif name=="rails":
            line([(22,10),(8,85)],gray,4);line([(68,10),(82,85)],gray,4)
            for a in (22,39,56,73):line([(18,a),(72,a)],ink,2)
        elif name=="plane":
            poly([(4,42),(39,37),(65,16),(74,17),(64,37),(84,39),(87,47),(61,51),(48,74),(39,74),(42,52),(5,50)])
        elif name in ("doc","receipt","booking","simple","complex","progress","budget"):
            doc()
            if name=="receipt":line([(28,59),(62,59)],blue,3)
            if name=="booking":tick(58,64)
            if name=="simple":line([(28,41),(62,41)],blue,4)
            if name=="complex":
                for a,b in ((29,27),(49,43),(35,60),(60,66)):ell(a-5,b-5,a+5,b+5,pale,blue);line([(29,27),(49,43),(35,60),(60,66)],blue,2)
            if name=="progress":
                for j,h in enumerate((14,26,42)):rect(23+16*j,68-h,34+16*j,68,pale,blue)
            if name=="budget":line([(12,30),(78,30)],red,3)
        elif name in ("computer","computer2","board"):
            rect(8,14,82,66,pale);rect(15,21,75,58)
            for h in (30,40,50):line([(23,h),(66,h)],gray,2)
            line([(45,66),(45,80),(23,80),(67,80)])
            if name=="computer2":rect(24,27,66,52,pale,blue)
        elif name in ("clock","clock7","clockHour","clockNoon","clockTen","delay"):
            ell(12,9,78,75)
            for j in range(12):
                a=j*pi/6;line([(45+26*sin(a),42-26*cos(a)),(45+30*sin(a),42-30*cos(a))],gray,1)
            if name in ("clock7","clockNoon"):
                line([(45,42),(45,14)],blue,3)
                a=7*pi/6 if name=="clock7" else 0
                line([(45,42),(45+18*sin(a),42-18*cos(a))],ink,3)
            elif name=="clockTen":arc(20,17,70,67,270,330,blue,5)
            elif name=="clockHour":arc(20,17,70,67,270,629,blue,3)
            else:arc(20,17,70,67,270,400,red if name=="delay" else blue,4)
            ell(43,40,47,44,blue,blue)
            if name=="clockNoon":ell(66,4,84,22,"#FFF3C6",gold)
        elif name in ("calendarEmpty","calendarToday","calendarTomorrow","calendarPage","calendarPage2"):
            if name in ("calendarPage","calendarPage2"):
                rect(9,6,90,67,"white",gray)
                rect(6,9,86,72,"white",gray)
            rect(4,12,86,76);line([(4,27),(86,27)],ink,3)
            line([(21,7),(21,17)],blue,4);line([(69,7),(69,17)],blue,4)
            for j in range(7):
                for k in range(3):
                    a=8+j*11;b=31+k*13
                    selected=k==1 and ((j==2 and name=="calendarToday") or (j==3 and name=="calendarTomorrow")) or (j==2 and k==0 and name=="calendarPage") or (j==1 and k==1 and name=="calendarPage2")
                    rect(a,b,a+8,b+9,blue if selected else "white",blue if selected else gray,1)
            if name in ("calendarPage","calendarPage2"):
                line([(5,20),(85,20)],blue if name=="calendarPage2" else gray,2)
        elif name in ("calendar","calendar2","calendarMon","calendarFri"):
            rect(4,12,86,76);line([(4,27),(86,27)],ink,3);line([(21,7),(21,17)],blue,4);line([(69,7),(69,17)],blue,4)
            for j in range(7):
                for k in range(3):
                    a=8+j*11;b=31+k*13
                    chosen=(j==0 and k==1 and name=="calendarMon") or (j==4 and k==1 and name=="calendarFri") or (j==2 and k==(2 if name=="calendar2" else 0) and name in ("calendar","calendar2"))
                    rect(a,b,a+8,b+9,blue if chosen else "white",blue if chosen else gray,1)
        elif name in ("mail","speech","question","alert","check","ban","heart","star","goal"):
            if name=="mail":rect(7,22,83,66,pale);line([(9,25),(45,48),(81,25)],blue,3)
            elif name=="speech":rect(7,15,83,60,pale,blue);line([(25,60),(19,75),(40,60)],blue,2);[ell(a,35,a+5,40,blue,blue,1) for a in (26,42,58)]
            elif name=="question":ell(18,13,72,67,pale,blue);arc(32,24,58,47,180,480,blue,4);line([(45,45),(45,50)],blue,3);ell(43,55,47,59,blue,blue)
            elif name=="alert":poly([(45,9),(82,77),(8,77)],"#FFF1EE",red);line([(45,30),(45,52)],red,4);ell(42,60,48,66,red,red)
            elif name=="check":ell(15,15,75,75,"white",green);tick(45,45)
            elif name=="ban":ell(15,15,75,75,"white",red);line([(24,24),(66,66)],red,5)
            elif name=="heart":poly([(45,78),(13,45),(12,28),(25,17),(45,30),(65,17),(78,28),(77,45)],"#FFF1EE",red)
            elif name=="star":poly([(45+ (34 if j%2==0 else 14)*sin(j*pi/5),45-(34 if j%2==0 else 14)*cos(j*pi/5)) for j in range(10)],"#FFF3C6",gold)
            else:
                for r in (34,23,11):ell(45-r,45-r,45+r,45+r,"white",blue)
                ell(41,41,49,49,blue,blue)
        elif name in ("bag","cart","key","lock","coin","card","phone","charger","battery","batteryFull","batteryEmpty","pen","tools","magnifier","pin"):
            if name=="bag":rect(13,29,77,79,pale);arc(28,10,62,43,180,360,ink,4)
            elif name=="cart":poly([(8,24),(80,24),(67,64),(23,64)]);line([(8,24),(3,13),(0,13)]);ell(25,69,37,81);ell(62,69,74,81)
            elif name=="key":ell(6,18,39,51,pale);ell(17,29,28,40);line([(37,40),(79,76),(79,65),(67,65),(67,54)],blue,6)
            elif name=="lock":rect(15,39,75,79,pale);arc(25,8,65,55,180,360,ink,4);ell(41,50,49,58,blue,blue);line([(45,58),(45,66)],blue,3)
            elif name=="coin":ell(14,14,76,76,pale,blue);ell(23,23,67,67,"white",blue);line([(45,32),(45,58)],blue,4)
            elif name=="card":rect(7,23,83,68,pale);line([(7,35),(83,35)],ink,5);line([(17,55),(36,55)],gray,3)
            elif name=="phone":rect(25,4,65,85,pale);rect(30,13,60,70);ell(42,76,48,82,blue,blue)
            elif name=="charger":rect(8,25,37,62,pale);line([(18,25),(18,14)],ink,3);line([(28,25),(28,14)],ink,3);line([(37,44),(52,44),(52,69),(75,69)],blue,3);rect(75,63,85,75,pale)
            elif name=="battery":rect(7,28,77,63);rect(77,39,84,52,pale);rect(12,34,44,57,pale,blue)
            elif name in ("batteryFull","batteryEmpty"):
                rect(7,28,77,63);rect(77,39,84,52,pale)
                if name=="batteryFull":rect(12,34,72,57,pale,blue)
                else:rect(12,34,19,57,"white",red)
            elif name=="pen":poly([(10,74),(18,56),(65,10),(79,24),(32,71)]);line([(18,56),(32,71)],blue,3)
            elif name=="tools":line([(15,76),(71,20)],blue,8);arc(51,3,85,37,0,265,ink,5);line([(18,15),(72,69)],ink,6)
            elif name=="magnifier":ell(10,9,60,59,pale,blue,3);line([(52,52),(79,79)],blue,6)
            else:ell(23,9,67,53,pale,blue);poly([(25,42),(65,42),(45,81)],pale,blue);ell(37,20,53,36)
        elif name in ("desk","table","door","dooropen","window","windowclosed"):
            if name in ("desk","table"):rect(7,35,83,47,pale);line([(16,47),(16,82)],ink,4);line([(74,47),(74,82)],ink,4)
            elif name in ("door","dooropen"):
                rect(18,5,72,85,pale)
                if name=="dooropen":poly([(18,5),(47,16),(47,77),(18,85)])
                ell(36 if name=="dooropen" else 58,46,42 if name=="dooropen" else 64,52,blue,blue)
            else:
                rect(6,12,84,76,pale);line([(45,12),(45,76)],gray,3);line([(6,44),(84,44)],gray,3)
                if name=="window":poly([(6,12),(31,22),(31,67),(6,76)])
        elif name in ("meal","food","vegetables","pot","cook"):
            if name=="cook":person(26,42);rect(50,50,85,79,pale);line([(40,45),(66,60)],blue,4)
            elif name=="pot":rect(13,35,77,74,pale);line([(6,35),(84,35)],ink,5);line([(36,27),(54,27)],ink,3)
            elif name=="vegetables":
                for a,b,c in ((25,43,green),(50,27,gold),(66,55,red)):ell(a-15,b-15,a+15,b+15,pale,c);line([(a,b-14),(a+7,b-23)],c,3)
            else:ell(7,9,83,85);ell(20,22,70,72,pale,gray);ell(29,30,46,47,pale,green);ell(48,45,65,62,pale,gold)
        elif name in ("rain","cloud","moon","park","plant","photo","book","scatter","rocket","teacher","speaker","interview"):
            if name in ("rain","cloud"):
                ell(10,18,53,48,pale);ell(35,12,76,48,pale)
                if name=="rain":
                    for a in (20,38,56,74):line([(a,54),(a-7,70)],blue,3)
            elif name=="moon":ell(17,11,73,67,pale,blue);ell(37,5,78,53,"white","white",1)
            elif name in ("park","plant"):
                for a in ((25,65) if name=="park" else (45,)):
                    line([(a,40),(a,75)],ink,4);ell(a-17,12,a+17,49,pale,green)
                if name=="plant":poly([(26,69),(64,69),(58,85),(32,85)])
            elif name=="photo":rect(5,14,85,76,pale);poly([(13,68),(34,36),(53,55),(66,40),(78,68)]);ell(57,21,69,33,"#FFF3C6",gold)
            elif name=="book":poly([(5,17),(45,25),(85,17),(85,72),(45,80),(5,72)]);line([(45,25),(45,80)],ink,3)
            elif name=="scatter":
                for a,b in ((14,19),(51,12),(29,51)):rect(a,b,a+27,b+19,pale,gray)
            elif name=="rocket":poly([(45,5),(64,45),(54,70),(36,70),(26,45)]);ell(36,28,54,46);line([(38,74),(45,86),(52,74)],gold,4)
            else:person(23,42);rect(46,10,86,52,pale);line([(37,45),(57,31)],blue,3);line([(54,23),(77,23)],gray,2)
        elif name in ("bagkey","docdesk","handoff","teamdoc","talkpair","lunchpair","workdesk","helpdesk","shopping","waiting","readwait","presentation","packed","unpacked","doorentry","driving","receiptpair","searchdesk","photoDesk","walkrain","supportpair","nervousspeech","interviewpair","practiceerror","phoneperson","goaltrack","budgetcap","opportunity","pressuredteam","charging","batteryfull","batteryempty","solvedstudent","interruptpair","qualitygood","qualitybetter"):
            def sub(n,a,b,z):
                draw_icon(n,*pt(a,b),s*z)
            def ground(): line([(4,84),(86,84)],gray,1)
            def desk(a=27,b=48,c=64):
                rect(a,b,c,b+7,pale);line([(a+4,b+7),(a+4,82)]);line([(c-4,b+7),(c-4,82)])
            def note(a,b,w=22):
                poly([(a,b),(a+w,b),(a+w-5,b+11),(a-5,b+11)],"white")
                line([(a+2,b+3),(a+w-3,b+3)],gray,1);line([(a,b+6),(a+w-5,b+6)],gray,1)
            def speech(a,b,c,e,tail):
                rect(a,b,c,e,"white",blue)
                line([(tail,e),(tail-4,e+7),(tail+8,e)],blue,2)
                for k in (a+8,(a+c)/2,c-8):ell(k-1,(b+e)/2-1,k+1,(b+e)/2+1,blue,blue,1)
            if name=="bagkey":
                rect(9,24,81,84,pale);poly([(9,24),(21,13),(69,13),(81,24)],"white")
                arc(26,3,64,35,180,360,ink,3);rect(15,31,75,76,"white",blue)
                sub("key",21,30,.53);line([(9,24),(81,24)],blue,3)
            elif name=="docdesk":
                desk(6,43,84);note(27,29,37);line([(27,44),(60,44)],blue,2)
            elif name=="handoff":
                person(16,42);person(74,42)
                line([(30,42),(38,40)],ink,3);line([(59,41),(52,40)],ink,3)
                sub("key",34,23,.27);line([(35,55),(55,55)],blue,3);poly([(55,55),(49,52),(49,58)],blue,blue);ground()
            elif name in ("teamdoc","talkpair","lunchpair","interviewpair","receiptpair","pressuredteam","solvedstudent","interruptpair","nervousspeech","supportpair"):
                person(16,42,mood=-1 if name in ("pressuredteam","nervousspeech") else 0)
                person(74,42,mood=1 if name in ("supportpair","receiptpair") else 0)
                if name in ("teamdoc","lunchpair","interviewpair","receiptpair","pressuredteam","solvedstudent"):
                    desk(26,48,64)
                    line([(30,45),(37,42)]);line([(60,45),(53,42)])
                    if name=="lunchpair":
                        ell(30,40,43,48,"white",gray);ell(48,40,61,48,"white",gray);ell(33,41,40,45,pale,green);ell(51,41,58,45,pale,gold)
                    elif name=="receiptpair":
                        note(34,32,23);line([(35,39),(54,39)],blue,3);tick(74,12,green)
                    else:
                        note(36,35,23)
                        if name=="solvedstudent":tick(24,14);speech(45,0,86,20,66)
                        elif name=="pressuredteam":
                            for a,b in ((4,20),(23,4),(83,18)):line([(a,b),(a+4,b-5)],red,3)
                        elif name=="interviewpair":speech(21,1,52,19,27);speech(58,1,88,19,69)
                elif name=="supportpair":
                    line([(31,42),(40,36),(60,42)],blue,3);sub("heart",33,3,.26)
                elif name=="nervousspeech":
                    for a,b in ((3,18),(24,3),(1,39)):line([(a,b),(a+4,b-5)],red,2)
                    rect(27,9,61,31,"white",blue);line([(31,30),(24,36),(43,30)],blue,2)
                    for a in (33,45,57):line([(a,19),(a+3,15)],gray,2)
                elif name=="interruptpair":
                    speech(1,0,44,21,18);speech(45,0,89,21,72);cross(45,27,red)
                else:
                    speech(27,4,65,26,32)
                ground()
            elif name in ("workdesk","helpdesk"):
                person(16,42);desk(30,49,76)
                rect(34,18,73,44,pale);rect(38,22,69,39)
                for a in (27,32,36):line([(41,a),(65,a)],gray,1)
                line([(53,44),(53,49)]);line([(30,45),(39,46),(46,48)])
                if name=="helpdesk":
                    circle_x=82;ell(74,13,88,27,pale);line([(82,27),(82,53),(76,80)]);line([(82,53),(88,80)]);line([(82,34),(72,42),(66,42)])
                    cross(56,30,red)
                ground()
            elif name=="shopping":
                person(16,42);poly([(37,40),(86,40),(78,66),(47,66)])
                line([(30,43),(37,40),(33,33)]);ell(46,68,55,77);ell(72,68,81,77)
                for a,b,col in ((50,32,green),(63,30,gold),(75,32,red)):ell(a-5,b-4,a+5,b+8,pale,col)
                ground()
            elif name in ("waiting","readwait"):
                rect(9,58,81,65,pale);line([(15,65),(15,83)]);line([(75,65),(75,83)])
                for cx in ((25,65) if name=="waiting" else (44,)):
                    ell(cx-10,13,cx+10,33,pale)
                    line([(cx,33),(cx,55),(cx+13,55),(cx+13,83)])
                    line([(cx,42),(cx+13,47)])
                if name=="readwait":poly([(45,43),(57,38),(68,43),(57,50)],"white");line([(57,38),(57,50)],blue,2)
                ground()
            elif name=="presentation":
                rect(36,5,86,39,pale);line([(43,13),(79,13)],gray,2);line([(43,20),(74,20)],gray,2);line([(43,27),(80,27)],gray,2)
                person(17,35);line([(29,33),(43,20)],blue,3)
                for a in (45,69):
                    ell(a-7,50,a+7,64,pale);line([(a,64),(a,78)]);line([(a-9,78),(a+9,78)])
                ground()
            elif name in ("packed","unpacked"):
                person(15,42);rect(55,6,87,84,pale);ell(79,45,83,49,blue,blue)
                if name=="packed":
                    rect(33,45,57,79,pale);arc(40,37,50,51,180,360);line([(42,47),(42,77)],blue,2);tick(45,25)
                else:
                    rect(32,58,57,79,pale);poly([(32,58),(41,45),(61,45),(57,58)],"white")
                    for a,b in ((35,19),(52,29),(43,40)):rect(a,b,a+10,b+7,pale,gray)
                ground()
            elif name=="doorentry":
                person(13,42);rect(34,4,62,84,pale);poly([(34,4),(51,13),(51,74),(34,84)],"white")
                person(77,42);line([(62,42),(55,39),(50,41)]);line([(22,68),(65,68)],blue,3);poly([(65,68),(59,64),(59,72)],blue,blue);ground()
            elif name=="driving":
                poly([(5,42),(19,23),(61,23),(77,38),(86,44),(86,65),(5,65)])
                rect(22,28,45,41,"white");rect(48,28,65,41,"white")
                ell(30,28,39,37,pale);ell(12,59,27,74);ell(65,59,80,74);ground()
            elif name=="photoDesk":
                person(14,42);desk(30,53,87)
                poly([(40,35),(75,35),(83,53),(32,53)],"white")
                poly([(49,38),(59,38),(63,46),(45,46)],pale,blue)
                poly([(47,44),(52,40),(57,44)],pale,ink)
                note(30,31,23);line([(27,42),(43,43)],ink,3)
                for a,b in ((56,23),(64,20),(70,26)):line([(a,b),(a+1,b-5)],gold,2)
                ground()
            elif name=="searchdesk":
                person(16,42);desk(34,45,85)
                rect(48,25,71,45,pale);poly([(48,25),(55,15),(76,15),(71,25)],"white")
                line([(29,42),(47,31)],ink,3);arc(30,25,77,73,25,140,blue,3);ground()
            elif name=="walkrain":
                person(25,42,walk=True);person(65,42,walk=True)
                for a,b in ((5,4),(26,3),(48,4),(72,3),(83,13),(10,42),(83,46)):line([(a,b),(a-4,b+10)],blue,2)
                ground()
            elif name=="phoneperson":
                person(37,42);rect(54,23,67,48,pale);rect(57,27,64,42);line([(52,42),(55,42)],ink,3);ground()
            elif name=="practiceerror":
                doc(10,8,80,77);cross(60,26);cross(60,49);line([(19,26),(43,26)],gray,2);line([(19,49),(43,49)],gray,2)
            elif name=="goaltrack":
                line([(8,57),(82,57)],gray,3)
                for a in (8,26,44,62,82):line([(a,52),(a,62)],gray,2)
                line([(8,57),(44,57)],blue,5);ell(40,53,48,61,blue,blue)
                for r in (15,10,5):ell(76-r,29-r,76+r,29+r,"white",blue,2)
                line([(76,44),(76,57)],blue,2)
            elif name=="budgetcap":
                for j,h in enumerate((17,30,48)):rect(14+21*j,76-h,29+21*j,76,pale,blue)
                line([(6,22),(84,22)],red,3);line([(7,76),(84,76)],gray,2)
                ell(7,3,21,17,pale,blue);line([(14,6),(14,14)],blue,2)
            elif name=="opportunity":
                person(18,42);rect(45,8,81,84,pale);poly([(45,8),(62,16),(62,75),(45,84)],"white")
                line([(33,43),(54,43)],blue,3);poly([(54,43),(48,39),(48,47)],blue,blue);ground()
            elif name=="charging":
                rect(5,18,29,50,pale);line([(12,18),(12,9)]);line([(22,18),(22,9)])
                rect(57,9,83,81,pale);rect(61,14,79,71);line([(29,34),(42,34),(42,76),(70,76)],blue,3);ell(68,72,72,76,blue,blue)
            elif name in ("batteryfull","batteryempty"):
                rect(6,28,76,64);rect(76,39,85,53,pale)
                if name=="batteryfull":rect(12,34,70,58,pale,blue);tick(45,18)
                else:rect(12,34,20,58,"#FFF1EE",red);cross(45,18)
            else:
                doc(16,5,74,78)
                for j,h in enumerate((13,20,30) if name=="qualitygood" else (25,36,49)):
                    rect(24+14*j,69-h,35+14*j,69,pale,blue)
                tick(72,14)
        elif name=="meeting":
            # Three participants share the same table and document.
            person(16,42);person(74,42)
            ell(37,3,53,19,pale);line([(45,19),(45,33)]);line([(34,32),(45,28),(56,32)])
            rect(26,40,64,61,pale);line([(31,61),(31,81)]);line([(59,61),(59,81)])
            poly([(37,44),(55,44),(54,55),(36,55)],"white")
            line([(40,47),(51,47)],gray,1);line([(40,51),(51,51)],gray,1)
            line([(4,84),(86,84)],gray,1)
        else:raise ValueError("unknown batch pictogram: "+name)

    # Explicit compositions for held scenes. Only unapproved scene IDs are revised.
    layouts={
      "go-02": "L 35 300 605 300;office 38 92 1.2;stress 158 185 1.12;park 360 95 1.6;walker 390 188 1.12;A 245 260 377 260;L 300 310 560 310",
      "go-04": "L 55 292 585 292;people 40 130 1.3;doc 94 55 0.85;R 235 292 380 292;alert 262 90 1.1;person 262 184 1.1;doc 365 193 0.85;people 475 130 1.3;doc 530 55 0.85;A 75 312 578 312;C 130 156 263 220;C 360 220 500 156",
      "go-05": "F 35 45 300 300;calendar 62 85 1.4;people 170 115 1.1;check 180 210 0.8;A 304 170 373 170;F 380 45 605 300;booking 425 90 1.55;A 438 246 558 246",
      "make-02": "home 45 80 1.45;home2 45 210 1.45;person 260 143 1.2;A 172 146 255 195;A 172 270 255 214;T 407 47 600 306;home 440 96 1.35;question 471 217 0.8;A 370 199 417 199",
      "make-03": "goal 510 90 1.1;L 66 250 570 250;person 55 143 1;book 100 56 0.8;C 118 250 118 275;person 285 143 1;book 330 56 0.8;C 345 250 345 275;A 122 282 340 282;L 345 299 565 299;L 118 324 565 324;C 565 250 565 330",
      "make-04": "F 38 62 268 322;F 372 62 602 322;sad 90 156 1.6;mail 277 116 0.95;heart 289 196 0.65;happy 425 156 1.6;A 253 190 381 190",
      "do-01": "office 25 105 1.1;A 131 221 198 221;person 194 143 1.25;cart 300 164 1.3;vegetables 325 124 0.75;C 255 204 301 202;A 417 221 482 221;home 489 112 1.35;L 25 276 615 276",
      "do-03": "L 34 330 605 330;person 45 188 1.6;person 454 188 1.6;table 236 180 1.8;doc 280 175 .87;Q 103 42 349 150;doc 126 59 .85;speech 229 71 .85;QR 397 47 590 151;question 454 67 .95;C 145 242 243 249",
      "do-05": "person 57 170 1.4;person 463 170 1.4;Q 160 43 461 181;key 184 77 1;question 292 80 0.9;home 367 73 0.9;L 38 292 603 292",
      "have-01": "person 66 145 1.65;bag 245 78 2.75;F 270 157 487 322;key 327 197 1.3;C 198 219 273 219;L 41 331 598 331",
      "give-01": "person 66 155 1.65;person 430 155 1.65;key 267 163 1.25;A 198 227 423 227;C 176 207 269 207;C 365 207 467 207;L 37 296 604 296",
      "give-03": "person 50 150 1.35;office 454 92 1.55;dooropen 340 135 1.3;T 191 40 448 151;doc 225 56 0.9;question 350 60 0.75;D 155 250 341 250;D 444 250 502 250",
      "give-04": "speaker 57 118 1.7;board 206 68 2;C 190 177 248 143;people 384 230 1.4;person 520 230 1.1;speech 485 80 0.85;L 32 355 607 355",
      "give-05": "F 20 70 200 314;F 228 70 412 314;F 440 70 620 314;car 40 100 1.35;alert 92 221 0.75;sad 246 172 1.1;person 329 172 0.8;heart 292 86 0.75;A 200 190 228 190;A 412 190 440 190;person 450 164 1.1;car 524 112 1;question 538 232 0.65",
      "set-01": "person 31 140 1.3;speech 164 60 1;calendar 300 55 1.05;goal 483 48 1.3;L 105 270 560 270;A 105 270 560 270;C 522 154 522 282;C 522 282 522 320;L 145 258 145 283;L 240 258 240 283;L 335 258 335 283;L 430 258 430 283",
      "set-02": "calendar 47 50 1.15;coin 200 65 1.2;F 80 172 563 330;R 90 219 551 219;L 128 312 128 247;L 204 312 204 271;L 280 312 280 229;L 356 312 356 258;L 432 312 432 243;L 508 312 508 280;C 90 219 551 219;bag 487 55 0.9",
      "set-04": "people 47 83 1.5;calendarEmpty 209 62 1.55;question 261 192 .75;D 175 189 210 189;D 350 189 396 189;T 401 50 613 329;calendarEmpty 423 79 1.65;question 480 226 .85",
      "set-05": "person 35 177 1.4;phone 148 108 0.95;Q 195 33 462 151;calendar 220 48 1.05;people 328 55 1.05;question 408 75 0.5;D 232 213 446 213;person 465 177 1.4;computer 389 223 0.85;alert 472 227 0.6;L 30 300 606 300",
      "put-01": "L 32 331 608 331;person 45 195 1.5;doc 169 124 1.25;A 270 203 372 203;desk 376 184 1.8;doc 416 129 1.55;H 414 141 529 246",
      "put-02": "calendar 226 33 1.3;clock 360 33 1;A 300 156 300 205;A 380 156 380 205;stress 175 230 1.3;people 351 232 1.3;doc 277 213 1;alert 63 200 0.9;L 52 340 597 340",
      "put-04": "F 26 42 270 344;F 371 42 615 344;calendarPage 69 58 1.65;rain 45 224 .8;bag 127 236 1.0;ban 201 242 .68;A 272 193 369 193;calendarPage2 414 58 1.65;bag 460 236 1.0;C 149 186 149 236;C 494 186 494 236",
      "core65-contrast-01-get": "F 25 58 257 320;F 372 58 615 320;person 49 130 1.45;scatter 143 124 0.95;bag 145 225 0.95;A 270 190 358 190;person 389 130 1.45;bag 471 180 1.1;check 483 80 0.85;door 531 204 0.8",
      "core65-contrast-04-be": "school 42 54 1.3;teacher 196 119 1.6;board 321 71 1.75;C 310 187 360 133;people 391 231 1.4;book 257 234 1;L 31 351 609 351",
      "core65-contrast-08-let": "dooropen 244 72 2.55;person 45 176 1.5;person 451 176 1.5;C 402 212 445 219;A 170 245 389 245;L 25 315 611 315",
      "core65-contrast-13-think": "person 45 186 1.45;doc 143 165 .9;T 245 39 607 329;doc 262 67 .8;clock 346 54 .95;clock 512 54 .95;L 294 185 568 185;C 294 185 294 204;C 568 185 568 204;L 294 236 440 236;C 294 236 294 255;C 440 236 440 255;A 568 213 440 213;question 521 241 .75;L 25 310 227 310",
      "core65-contrast-15-believe": "person 72 186 1.55;person 440 186 1.55;doc 441 95 0.8;alert 507 93 0.6;Q 173 46 433 180;heart 205 78 0.8;goal 312 76 0.8;A 177 255 436 255;L 31 315 606 315",
      "core65-contrast-18-find": "stress 105 169 1.7;person 410 169 1.7;Q 253 47 393 157;speech 278 65 0.85;alert 191 90 0.9;D 224 218 405 218;L 45 314 599 314",
      "core65-contrast-19-feel": "meal 65 195 1.15;person 177 184 1.45;T 281 43 606 283;park 300 74 1.4;moon 506 60 0.85;walker 402 166 1.25;heart 518 193 0.8;L 38 315 271 315",
      "core65-contrast-21-in": "calendar 50 46 1.35;clock 184 55 1.1;D 163 185 163 224;F 44 226 277 340;doc 76 238 0.95;people 172 248 0.9;D 281 283 397 283;F 401 172 597 340;alert 463 201 1.2;question 504 111 0.75",
      "core65-contrast-23-off": "calendarToday 44 51 2.05;C 106 149 106 228;office 48 225 1.2;calendarTomorrow 267 51 2.05;A 229 139 264 139;C 351 149 351 222;office 287 223 1.15;ban 352 234 .72;D 408 236 460 236;people 460 227 1.38;speech 506 137 .85",
      "core65-contrast-27-across": "L 32 345 608 345;desk 222 195 2.0;person 50 224 1.35;C 133 278 242 263;scatter 230 178 .75;photo 334 179 1.02;H 333 186 425 258;A 240 222 300 209;alert 451 112 .75",
      "core65-contrast-33-so": "complex 43 90 1.55;stress 219 170 1.65;person 471 170 1.45;A 177 182 222 205;Q 334 42 489 160;question 370 62 0.9;D 338 242 465 242;L 29 317 605 317",
      "core65-contrast-37-whether": "charger 43 132 1.75;phone 220 99 2.15;C 191 253 202 253;C 202 253 202 305;C 202 305 317 305;C 317 305 317 281;D 365 180 399 180;D 399 180 441 111;D 399 180 441 278;F 442 32 608 174;F 442 209 608 351;batteryFull 466 64 1.12;check 551 109 .52;batteryEmpty 466 240 1.12;ban 551 287 .52;question 372 45 .65",
      "core65-contrast-39-could": "cloud 38 68 1.25;rain 205 61 1.4;A 152 123 201 123;D 311 152 382 152;T 385 44 612 327;train 403 123 1.45;delay 471 221 0.9;question 535 53 0.7;L 402 273 586 273",
      "core65-contrast-42-should": "home 475 153 1.45;truck 269 175 1.6;L 55 299 603 299;D 400 252 474 252;pin 504 63 0.9;T 52 48 221 200;question 106 99 0.85;D 221 167 269 204",
      "core65-contrast-43-must": "moon 56 62 1.25;person 140 174 1.55;computer 234 167 1.5;C 249 241 270 225;person 463 174 1.55;T 354 38 594 151;tired 410 45 0.95;question 516 57 0.55;L 29 314 609 314",
      "core65-contrast-45-still": "rain 45 46 1.8;rain 260 46 1.8;rain 457 46 1.8;walker 216 183 1.6;walker 350 183 1.6;A 474 260 589 260;L 32 320 610 320",
      "core65-be-01": "door 425 75 2.29;person 224 161 1.7;bag 339 222 1;clock7 49 72 1.55;check 118 229 0.9;L 28 305 610 305",
      "core65-know-01": "L 35 318 608 318;person 70 180 1.55;doc 164 203 .85;check 181 126 .75;person 452 180 1.55;QR 298 44 552 156;speech 379 63 1.0;C 157 233 174 229",
      "core65-mean-01": "F 26 37 294 355;F 346 37 614 355;person 42 226 1.1;person 182 226 1.1;Q 41 66 169 156;speech 63 76 .75;QR 135 105 275 188;speech 165 112 .75;alert 135 181 .6;L 42 323 281 323;A 297 197 342 197;person 360 226 1.1;person 501 226 1.1;Q 356 91 474 180;heart 380 107 .68;QR 462 54 598 144;speech 492 66 .78;L 358 323 600 323",
      "core65-see-01": "person 57 177 1.5;person 467 177 1.5;receipt 258 111 1.5;coin 340 204 0.75;C 179 240 274 197;C 400 204 473 229;check 506 70 0.9;L 32 311 606 311",
      "core65-look-01": "person 48 170 1.5;bag 151 195 1.1;desk 300 169 2.5;magnifier 391 113 1;Q 183 38 381 151;key 214 57 0.8;question 304 70 0.67;L 36 376 606 376",
      "core65-on-01": "calendarMon 38 54 2.65;C 72 176 72 270;A 227 180 358 180;table 385 166 2;people 385 90 1.4;H 374 83 566 265",
      "core65-over-01": "person 73 141 1.5;person 465 141 1.5;desk 184 191 2.23;doc 267 103 1.55;magnifier 337 103 0.95;C 175 203 266 188;C 488 203 385 188;L 29 375 611 375",
      "core65-for-01": "station 39 112 1.4;people 184 169 1.4;clockHour 282 47 1.65;L 168 318 493 318;C 168 306 168 329;C 493 306 493 329;A 168 318 492 318;bus 473 143 1.6",
      "core65-with-01": "L 35 341 605 341;person 64 193 1.6;person 442 193 1.6;table 185 177 2.0;meal 228 179 .8;meal 300 179 .8;C 161 253 228 237;C 477 253 372 237",
      "core65-from-01": "office 36 66 1.55;person 156 180 1.3;doc 157 69 0.8;mail 288 155 1.2;happy 473 180 1.4;A 239 204 287 204;A 397 204 468 204;L 30 310 611 310",
      "core65-by-01": "doc 51 84 1.4;mail 202 111 1.15;calendarFri 419 47 1.8;A 170 171 201 171;A 301 171 419 171;L 67 286 572 286;C 67 272 67 302;A 67 286 508 286;R 508 260 508 316;C 508 182 508 259;check 302 240 .65",
      "core65-while-01": "station 40 98 1.4;person 213 170 1.5;book 303 187 1.12;C 289 230 318 227;bus 486 156 1.45;L 155 315 513 315;C 155 301 155 328;C 513 301 513 328;C 201 335 418 335",
      "core65-since-01": "calendarMon 34 49 1.8;doc 184 137 1.1;person 339 160 1.35;doc 458 119 1.1;L 117 311 571 311;C 117 294 117 328;A 117 311 571 311;C 571 294 571 328;progress 517 214 0.85",
      "core65-until-01": "person 50 171 1.55;clockNoon 259 60 1.55;door 449 129 1.75;L 109 316 536 316;C 109 301 109 331;A 109 316 329 316;R 329 294 329 337;D 333 316 536 316;person 420 184 1.1",
      "core65-can-01": "meal 40 153 1.4;A 172 220 237 220;person 246 172 1.5;person 472 172 1.5;T 318 35 603 160;computer 338 54 1.05;alert 438 74 0.6;tools 501 65 0.9;L 33 312 609 312",
      "core65-just-01": "hotel 362 54 2;person 206 190 1.55;bag 156 234 0.85;phone 310 193 0.95;A 65 267 204 267;C 212 246 301 229;L 31 334 609 334;C 230 321 230 347;C 301 321 301 347;C 230 334 301 334",
      "core65-even-01": "F 42 54 278 322;F 362 54 598 322;doc 78 80 1.8;doc 398 80 1.8;check 184 222 0.8;star 499 220 0.85;L 95 268 95 239;L 130 268 130 239;L 415 268 415 239;L 450 268 450 222;L 485 268 485 204;A 281 180 359 180"
    }
    if id in layouts:
        def rel_arrow(x,y,u,v,dashed=False):
            a=atan2(v-y,u-x)
            if dashed:
                length=((u-x)**2+(v-y)**2)**.5
                for k in range(0,int(length),13):
                    z=min(length,k+7)
                    d.line((x+k*cos(a),y+k*sin(a),x+z*cos(a),y+z*sin(a)),fill=blue,width=4)
            else: d.line((x,y,u,v),fill=blue,width=4)
            d.polygon([(u,v),(u-13*cos(a-.48),v-13*sin(a-.48)),(u-13*cos(a+.48),v-13*sin(a+.48))],fill=blue)
        for command in layouts[id].split(";"):
            name,*raw=command.strip().split()
            nums=[float(x) for x in raw]
            if name in ("L","C","R","A","D","F","T","Q","QR","H"):
                x,y,u,v=nums
                if not all(0<=q<=limit for q,limit in zip(nums,(640,400,640,400))):raise ValueError("scene outside canvas "+id)
                if name in ("A","D"):rel_arrow(x,y,u,v,name=="D")
                elif name in ("L","C","R"):d.line((x,y,u,v),fill={"L":gray,"C":blue,"R":red}[name],width=4)
                elif name=="H":d.ellipse((x,y,u,v),outline=blue,width=3)
                else:
                    d.rounded_rectangle((x,y,u,v),radius=16,fill="white",outline=gray if name=="F" else blue,width=3)
                    if name=="T":
                        for dx,dy,r in ((-10,15,4),(-20,24,3)):d.ellipse((x+dx-r,v+dy-r,x+dx+r,v+dy+r),outline=blue,width=2)
                    if name=="Q":d.line((x+15,v,x+4,v+18,x+42,v),fill=blue,width=3)
                    if name=="QR":d.line((u-15,v,u-4,v+18,u-42,v),fill=blue,width=3)
            else:
                x,y,s=nums
                if x<0 or y<0 or x+90*s>640 or y+90*s>400:raise ValueError("icon outside canvas "+id+" "+name)
                draw_icon(name,x,y,s)
        path.parent.mkdir(parents=True,exist_ok=True);im.save(path,format="PNG",compress_level=9)
        return True
    # Final targeted repairs: only these three unapproved candidates.
    if id in ("give-05","put-01","core65-contrast-37-whether"):
        def ln(points,col=ink,w=5):d.line(points,fill=col,width=w,joint="curve")
        def rr(bounds,fill="white",outline=ink,w=4):d.rounded_rectangle(bounds,radius=9,fill=fill,outline=outline,width=w)
        def el(bounds,fill="white",outline=ink,w=4):d.ellipse(bounds,fill=fill,outline=outline,width=w)
        def ar(x,y,u,v,dashed=False):
            angle=atan2(v-y,u-x);dist=((u-x)**2+(v-y)**2)**.5
            if dashed:
                for step in range(0,max(0,int(dist)-12),17):
                    end=min(step+10,dist-12)
                    ln([(x+step*cos(angle),y+step*sin(angle)),(x+end*cos(angle),y+end*sin(angle))],blue,4)
            else:ln([(x,y),(u,v)],blue,4)
            d.polygon([(u,v),(u-13*cos(angle-.5),v-13*sin(angle-.5)),(u-13*cos(angle+.5),v-13*sin(angle+.5))],fill=blue)
        def car(x,y):
            # Compact passenger car: curved roof, front/rear wheels and driver.
            d.polygon([(x,y+48),(x+15,y+32),(x+39,y+7),(x+88,y+7),(x+114,y+35),(x+145,y+43),(x+149,y+70),(x,y+70)],fill=pale,outline=ink)
            ln([(x,y+48),(x+15,y+32),(x+39,y+7),(x+88,y+7),(x+114,y+35),(x+145,y+43),(x+149,y+70),(x,y+70),(x,y+48)],ink,4)
            d.polygon([(x+43,y+15),(x+65,y+15),(x+65,y+34),(x+27,y+34)],fill="white",outline=ink)
            d.polygon([(x+72,y+15),(x+84,y+15),(x+103,y+34),(x+72,y+34)],fill="white",outline=ink)
            el((x+82,y+19,x+92,y+29),pale,blue,2)
            for a in (x+30,x+117):el((a-13,y+56,a+13,y+82),ink,ink);el((a-6,y+63,a+6,y+75),pale,pale,1)
        if id=="give-05":
            car(31,169);draw_icon("alert",72,58,.75)
            draw_icon("supportpair",233,130,1.9)
            rr((453,66,621,316),"#F4F9FC",blue,2)
            car(462,170);draw_icon("question",504,86,.8)
            ar(188,218,226,218);ar(405,218,453,218,True)
            ln([(26,271),(433,271)],gray,3)
        elif id=="put-01":
            # Before: hand carries documents. After: same documents rest directly on desk surface.
            draw_icon("person",42,143,1.65)
            rr((159,142,235,214),pale)
            for y in (160,177,194):ln([(171,y),(222,y)],gray,2)
            ln([(133,192),(159,178)],ink,4)
            ar(251,179,358,179)
            d.polygon([(373,213),(539,213),(587,254),(421,254)],fill=pale,outline=ink)
            ln([(373,213),(539,213),(587,254),(421,254),(373,213)],ink,5)
            ln([(421,254),(421,336)],ink,6);ln([(580,254),(580,336)],ink,6)
            # Paper lies flat, shares the plane of the tabletop; no floating object.
            d.polygon([(421,218),(489,218),(522,246),(454,246)],fill="white",outline=ink)
            for y,x in ((224,432),(232,442),(240,452)):ln([(x,y),(x+57,y)],blue,2)
            ln([(28,336),(610,336)],gray,3)
        else:
            # One cable physically connects to phone. Two mutually exclusive outcomes are open.
            rr((39,139,111,224),pale);ln([(59,139),(59,113)],ink,5);ln([(91,139),(91,113)],ink,5)
            rr((215,84,307,278),pale);rr((224,97,298,252),"white",gray,2)
            el((255,260,267,272),pale,blue,2)
            ln([(111,180),(161,180),(161,291),(261,291),(261,278)],blue,5)
            rr((254,271,268,280),pale,blue,2)
            ar(316,180,378,180)
            ar(378,180,439,114,True);ar(378,180,439,246,True)
            for top,full in ((57,True),(207,False)):
                rr((445,top,614,top+114),"#F4F9FC",blue,2)
                rr((465,top+38,568,top+78),"white",ink,3);rr((568,top+48,580,top+68),pale,ink,3)
                if full:rr((473,top+45,560,top+71),pale,blue,2)
                else:rr((473,top+45,486,top+71),"#FFF1EE",red,2)
                draw_icon("question",581,top+6,.29)
        path.parent.mkdir(parents=True,exist_ok=True);im.save(path,format="PNG",compress_level=9)
        return True
    if id in BATCH_RELATIONAL_LAYOUTS:
        nodes,marks=BATCH_RELATIONAL_LAYOUTS[id].split("|")
        def arr(x,y,u,v,dashed=False):
            dist=((u-x)**2+(v-y)**2)**.5
            if not dist:return
            angle=atan2(v-y,u-x)
            if dashed:
                for step in range(0,int(dist)-10,18):
                    end=min(step+10,dist-10)
                    d.line((x+step*cos(angle),y+step*sin(angle),x+end*cos(angle),y+end*sin(angle)),fill=blue,width=4)
            else:d.line((x,y,u,v),fill=blue,width=4)
            d.polygon([(u,v),(u-13*cos(angle-.5),v-13*sin(angle-.5)),(u-13*cos(angle+.5),v-13*sin(angle+.5))],fill=blue)
        for mark in filter(None,marks.split(";")):
            mode,*values=mark.split(",");x,y,u,v=map(int,values)
            if mode=="t":
                d.rounded_rectangle((x,y,u,v),radius=18,fill="#F4F9FC",outline=blue,width=2)
                for j,r in ((0,3),(1,5),(2,7)):
                    cx=x-18+j*7;cy=(y+v)//2-8+j*7
                    d.ellipse((cx-r,cy-r,cx+r,cy+r),fill="white",outline=blue,width=2)
            elif mode=="a":arr(x,y,u,v)
            elif mode=="d":arr(x,y,u,v,True)
            elif mode=="e":
                d.line((x,y,u,v),fill=blue,width=5)
                for cx,cy in ((x,y),(u,v)):d.ellipse((cx-5,cy-5,cx+5,cy+5),fill="white",outline=blue,width=3)
            elif mode=="v":d.line((x,y,u,v),fill=red,width=4)
            elif mode=="l":d.line((x,y,u,v),fill=gray,width=3)
            else:raise ValueError("unknown relation "+mode)
        for spec in nodes.split(";"):
            name,cx,cy,scale=spec.split(",");cx,cy,scale=map(float,(cx,cy,scale))
            draw_icon(name,cx-45*scale,cy-45*scale,scale)
        path.parent.mkdir(parents=True,exist_ok=True);im.save(path,format="PNG",compress_level=9)
        return True
    a,b,c,mode=BATCH_RECIPES[id]
    for i,items in enumerate((a,b,c)):
        x=14+i*211
        # Different semantics receive different frames; each panel has a separate composition.
        outline=blue if (mode in ("thought","question","choice","condition") and i>0) else gray
        d.rounded_rectangle((x,65,x+190,321),radius=12,fill="white",outline=outline,width=3)
        icons=items.split(",")
        # Spread adjacent objects horizontally rather than stacking over each other.
        if len(icons)==1:placements=[(x+42,137,1.18)]
        elif len(icons)==2:placements=[(x+12,126,.88),(x+96,194,.88)]
        elif len(icons)==3:placements=[(x+9,100,.86),(x+103,100,.86),(x+58,213,.9)]
        else:raise ValueError("bad composition "+id)
        for name,(ix,iy,scale) in zip(icons,placements):draw_icon(name,ix,iy,scale)
    def arrow(x,y,u,v,color=blue):
        d.line((x,y,u,v),fill=color,width=4);a=atan2(v-y,u-x)
        d.polygon([(u,v),(u-11*cos(a-.5),v-11*sin(a-.5)),(u-11*cos(a+.5),v-11*sin(a+.5))],fill=color)
    if mode=="scene":
        d.line((109,343,531,343),fill=gray,width=3)
        for x in (109,320,531):d.ellipse((x-4,339,x+4,347),fill=blue)
    elif mode=="choice":
        arrow(109,345,320,345);arrow(109,345,531,345)
        draw_icon("question",293,5,.48)
    elif mode=="return":
        arrow(109,345,531,345);d.arc((109,6,531,61),180,360,fill=blue,width=4);arrow(130,33,109,33)
    elif mode=="contain":
        d.rounded_rectangle((25,74,405,312),radius=13,outline=blue,width=3)
        arrow(320,345,531,345)
    elif mode=="duration":
        d.line((109,346,531,346),fill=blue,width=5)
        for x in (109,531):d.ellipse((x-5,341,x+5,351),fill=blue)
    elif mode=="deadline":
        arrow(109,345,531,345);d.line((531,330,531,363),fill=red,width=4)
    else:
        arrow(109,345,320,345);arrow(320,345,531,345)
        if mode=="condition":d.polygon([(109,332),(122,345),(109,358),(96,345)],fill=pale,outline=blue)
        if mode=="question":draw_icon("question",296,3,.47)
        if mode=="thought":
            for x,y,r in ((220,45,3),(232,37,5),(248,27,8)):d.ellipse((x-r,y-r,x+r,y+r),outline=blue,width=2)
    path.parent.mkdir(parents=True,exist_ok=True);im.save(path,format="PNG",compress_level=9)
    return True

DIAGRAM_KEYS.update({"hold-01":"4da010a9eeccc3fda6a8d1c8a7fb7582ce164ac5c008e18771e38dbf9e4a2334","hold-02":"4e17f6b5fb90d0b7998f317396e0ef13a1d629fc61e4ab0688d85da43001bca0","hold-03":"ce15ef6bed5e75ddf330f50ab730c19c85c83402484cbf3952a5d5dd2196a77a","keep-01":"56dd93a3c324ec4576c670a76150e3282da329f1c2353a795f56898026e16755","keep-02":"59c1c452c48b5420377bbcd6e57d75a931c88fe20c5c5e0da091bb589824a8e0","keep-03":"1e512232609af9e2a3ad85a63595e5fb108d47ef4d710627a3c9cf7fd366dd39"})

def render_diagram(id, key, path):
    if DIAGRAM_KEYS.get(id)!=key: return False
    if id in BATCH_RECIPES: return render_batch_diagram(id,path)
    from PIL import Image, ImageDraw
    INK='#273746'; BLUE='#2679B5'; PALE='#EAF3FA'; GRAY='#AAB8C3'
    im = Image.new('RGB', (640,400), 'white'); d = ImageDraw.Draw(im)
    def line(points, color=INK, width=5): d.line(points, fill=color, width=width, joint='curve')
    def box(x,y,w,h,fill='white',outline=INK): d.rounded_rectangle((x,y,x+w,y+h), radius=10, fill=fill, outline=outline, width=4)
    def circle(x,y,r,fill='white',outline=INK): d.ellipse((x-r,y-r,x+r,y+r),fill=fill,outline=outline,width=4)
    def arrow(x,y,u,v):
        from math import atan2,cos,sin
        a=atan2(v-y,u-x); line([(x,y),(u,v)],BLUE,5)
        d.polygon([(u,v),(u-17*cos(a-.52),v-17*sin(a-.52)),(u-17*cos(a+.52),v-17*sin(a+.52))],fill=BLUE)
    def person(x,y,mood=0):
        circle(x,y-44,21); line([(x,y-22),(x,y+32),(x-25,y+67)]); line([(x,y+32),(x+25,y+67)]); line([(x-26,y+8),(x,y-5),(x+26,y+8)])
        if mood: d.arc((x-10,y-42,x+10,y-27),0 if mood>0 else 180,180 if mood>0 else 360,fill=INK,width=2)
    def envelope(x,y):
        box(x,y,72,46,PALE); line([(x+3,y+4),(x+36,y+28),(x+69,y+4)],BLUE,3)
    def building(x,y):
        box(x,y,100,112); box(x+40,y+76,21,36,PALE)
        for a in (x+15,x+58):
            for b in (y+16,y+44): box(a,b,24,17,PALE)
    def house(x,y):
        d.polygon([(x-10,y),(x+60,y-55),(x+130,y)],fill=PALE); line([(x-10,y),(x+60,y-55),(x+130,y)])
        box(x,y,120,100); box(x+45,y+48,30,52,PALE); box(x+12,y+15,22,22,PALE)
    def bubble(x,y,w=68):
        box(x,y,w,38,PALE,BLUE); line([(x+15,y+38),(x+9,y+49),(x+32,y+38)],BLUE,3)
        for j in range(3): d.ellipse((x+16+j*15,y+16,x+20+j*15,y+20),fill=BLUE)
    def radiator(x,y):
        box(x,y,94,63,PALE)
        for j in range(1,5): line([(x+18*j,y+8),(x+18*j,y+55)],BLUE,3)
        for j in range(3): line([(x+15+j*28,y-10),(x+9+j*28,y-24),(x+15+j*28,y-37)],BLUE,3)
    if id=='get-01':
        building(68,143); person(534,190); arrow(184,195,470,195); envelope(285,137)
    elif id=='get-02':
        building(53,151); person(267,202); arrow(305,235,451,235); house(474,154)
    elif id=='get-03':
        person(125,204); bubble(143,120); person(480,204); bubble(458,105); bubble(531,147,64); arrow(216,217,406,217)
        for j,h in enumerate((12,24,42)): box(270+36*j,322-h,25,h,PALE,BLUE)
    elif id=='get-04':
        person(85,210); person(310,210); bubble(110,115); arrow(139,207,247,207); arrow(354,207,457,207); radiator(475,177)
    elif id=='get-05':
        # Applicant hands an existing passport to a service clerk. Dashed arrow
        # points to the deadline calendar, not a completed new passport.
        person(104,215);person(362,215)
        box(252,256,179,44,PALE)
        box(172,151,68,88,PALE,INK)
        circle(206,184,19,'white',BLUE)
        line([(187,184),(225,184)],BLUE,2)
        d.arc((196,165,216,203),90,270,fill=BLUE,width=2)
        d.arc((196,165,216,203),270,90,fill=BLUE,width=2)
        line([(186,217),(226,217)],GRAY,3)
        line([(130,207),(172,198)],INK,4)
        arrow(245,195,322,195)
        line([(336,208),(322,195)],INK,4)
        for x in range(439,487,15): line([(x,201),(x+8,201)],GRAY,3)
        box(494,145,105,107,'white')
        line([(494,173),(599,173)],BLUE,4)
        for x in (515,545,575):
            for y in (190,211,232): circle(x,y,3,GRAY,GRAY)
        d.ellipse((562,219,588,245),outline=BLUE,width=4)
        circle(454,113,22,'white',GRAY)
        line([(454,113),(454,100)],GRAY,3);line([(454,113),(465,119)],GRAY,3)
    elif id=='get-06':
        person(110,220,-1); person(522,220,1); line([(190,278),(220,270),(260,249),(300,219),(340,197),(380,184),(430,179)],BLUE,5); arrow(414,180,449,174)
    elif id=="take-01":
        # The carried bottle stays with the same walker; arrow denotes movement.
        for x in (150,490):
            person(x,201)
            box(x+20,210,22,52,PALE,BLUE)
            box(x+26,201,10,10,PALE,BLUE)
            line([(x+16,210),(x+31,210)],INK,3)
        arrow(220,260,414,260)
        line([(55,310),(585,310)],GRAY,3)
    elif id=="take-02":
        # Bus is the transport, airport is a destination (terminal + aircraft),
        # not a second transport choice. The bus has a driver and passengers.
        line([(34,305),(606,305)],GRAY,3)
        box(42,146,322,135,PALE)
        for x in (59,135,211):
            box(x,160,66,54,'white')
            circle(x+33,177,9);line([(x+33,186),(x+33,202)],INK,3)
        box(286,160,61,54,'white')
        circle(313,177,9);line([(313,186),(313,202)],INK,3)
        line([(328,189),(337,197)],INK,3)
        box(284,222,63,50,'white',GRAY)
        circle(105,281,20,INK,INK);circle(310,281,20,INK,INK)
        circle(105,281,7,PALE,PALE);circle(310,281,7,PALE,PALE)
        arrow(377,249,428,249)
        box(443,209,153,96,'white')
        for x in (457,492,527): box(x,226,25,25,PALE,GRAY)
        box(560,265,24,40,PALE)
        line([(443,208),(596,208)],INK,5)
        # Aircraft parked beside the terminal: icon only, no flight trajectory.
        d.polygon([(443,147),(559,147),(579,154),(559,161),(527,161),(499,181),(485,181),(499,161),(456,161),(443,147)],fill=PALE,outline=INK)
        line([(455,147),(446,132),(456,132),(475,147)],INK,3)
        line([(476,186),(581,186)],GRAY,3)
    elif id=="take-03":
        # Duration, not a fabricated departure time. Clock highlights 2/3 of an hour.
        house(45,190);building(493,178)
        arrow(179,270,467,270)
        circle(320,140,65)
        for j in range(12):
            from math import sin,cos,pi
            angle=j*pi/6
            line([(320+56*sin(angle),140-56*cos(angle)),(320+64*sin(angle),140-64*cos(angle))],GRAY,3)
        d.arc((268,88,372,192),270,510,fill=BLUE,width=8)
        line([(320,140),(320,95)],INK,4);circle(320,140,5,BLUE,BLUE)
    elif id=="take-04":
        # Three clear beats: seated screen work, brief walk, work station remains.
        # Pause glyph is non-text and indicates temporary interruption.
        def desk(x,y):
            box(x+35,y-48,90,57,PALE)
            line([(x+80,y+9),(x+80,y+23)],INK,4)
            line([(x+4,y+27),(x+140,y+27)],INK,5)
            line([(x+13,y+27),(x+13,y+91)],INK,4)
            line([(x+132,y+27),(x+132,y+91)],INK,4)
        desk(71,210)
        circle(61,155,19)
        line([(61,174),(61,229),(99,229),(99,280)],INK,5)
        line([(61,194),(105,223)],INK,4)
        line([(43,231),(79,231),(79,294)],GRAY,4)
        arrow(218,221,281,221)
        circle(316,111,24,'white',BLUE)
        line([(308,100),(308,122)],BLUE,6);line([(324,100),(324,122)],BLUE,6)
        circle(337,170,20)
        line([(337,191),(337,244),(305,294)],INK,5)
        line([(337,244),(376,283)],INK,5)
        line([(312,225),(337,201),(369,221)],INK,4)
        arrow(381,221,444,221)
        desk(459,210)
        # Identical empty station, not a claim that work has resumed.
        line([(42,302),(598,302)],GRAY,3)
    elif id=="take-05":
        # Advice is a speech bubble with the proposed action inside it.
        # The recipient considers the same action; dotted thought contour,
        # no submission arrow, no completed application or checkmark.
        person(105,245);person(309,245)
        box(112,72,142,91,PALE,BLUE)
        line([(133,163),(124,176),(153,163)],BLUE,3)
        box(148,88,69,58,'white',INK)
        circle(162,101,5,PALE,GRAY)
        line([(174,102),(204,102)],GRAY,3)
        for y in (116,130): line([(159,y),(205,y)],GRAY,3)
        arrow(167,216,251,216)
        for x,y,r in ((335,177,5),(354,158,8),(378,144,11)): circle(x,y,r,'white',BLUE)
        d.ellipse((391,68,586,206),fill=PALE,outline=BLUE,width=4)
        box(431,95,111,75,'white',INK)
        circle(450,111,8,PALE,GRAY)
        for y in (111,128,145): line([(466,y),(525,y)],GRAY,3)
        line([(418,177),(554,177)],INK,4)
        line([(44,322),(596,322)],GRAY,3)
    elif id=="core65-in-01":
        # Floor plan: meeting table, seated participants, walls and entrance.
        d.rectangle((85,55,555,345),fill=PALE)
        line([(85,345),(85,55),(555,55),(555,345),(225,345)],INK,9)
        line([(85,345),(145,345)],INK,9)
        line([(145,345),(145,265)],INK,4);d.arc((65,265,225,425),270,360,fill=GRAY,width=3)
        box(205,150,230,95,'white',INK)
        for x,y in ((255,115),(385,115),(255,280),(385,280)):
            box(x-24,y-20,48,40,'white',GRAY);circle(x,y,15,PALE,INK)
        for x in (255,385): box(x-16,170,32,21,'white',GRAY)
    elif id=="core65-off-01":
        # lit lamp, switch, then unlit lamp
        for x in (140,500):
            line([(x,140),(x,180)])
            d.polygon([(x-42,180),(x+42,180),(x+62,230),(x-62,230)],fill=PALE if x==140 else 'white',outline=INK)
        for x in (110,140,170): line([(x,238),(x,268)],BLUE,3)
        box(290,172,60,88); line([(304,212),(335,232)],BLUE,6)
        arrow(210,198,278,198); arrow(362,198,430,198)
    elif id=="core65-up-01":
        # Same parcel moves from pickup counter into the person's hands.
        box(48,210,180,85,PALE);box(92,156,82,54,'white',INK)
        line([(133,156),(133,210)],BLUE,5);line([(92,173),(174,173)],BLUE,3)
        arrow(235,205,281,205)
        circle(330,137,21);line([(330,158),(330,225),(306,267)]);line([(330,225),(352,267)])
        line([(330,175),(362,195),(381,195)]);line([(330,188),(360,219),(381,219)])
        box(381,166,82,54,'white',INK);line([(422,166),(422,220)],BLUE,5);line([(381,183),(463,183)],BLUE,3)
        arrow(465,248,489,248);house(503,145)
    elif id=="core65-down-01":
        # Speed gauges compare motion, while the wet road stays the same.
        import math
        def gauge(x,angle):
            d.arc((x-56,66,x+56,178),180,360,fill=INK,width=5)
            for deg in (190,225,270,315,350):
                a=math.radians(deg);line([(x+45*math.cos(a),122+45*math.sin(a)),(x+53*math.cos(a),122+53*math.sin(a))],GRAY,3)
            a=math.radians(angle);line([(x,122),(x+43*math.cos(a),122+43*math.sin(a))],BLUE,5);circle(x,122,5,BLUE,BLUE)
        for x in (165,475):
            box(x-64,218,128,50,PALE);box(x-34,188,68,45,'white',INK)
            circle(x-39,271,15);circle(x+39,271,15)
        gauge(165,338);gauge(475,210)
        for y in (219,235,251): line([(43,y),(90,y)],BLUE,3)
        line([(388,244),(401,244)],BLUE,3);arrow(244,238,383,238)
        d.rectangle((38,291,602,328),fill=PALE);line([(38,291),(602,291)],GRAY,4)
        for x in (64,285,532): d.ellipse((x,305,x+62,318),outline=BLUE,width=2)
        for x in (58,245,395,580): line([(x,154),(x-10,176)],GRAY,3)
    elif id=="core65-across-01":
        box(40,126,155,132,PALE); line([(117,144),(117,190)],BLUE,10); line([(94,167),(140,167)],BLUE,10)
        box(86,212,62,46,'white')
        box(445,126,155,132,PALE); box(470,142,105,76,'white')
        box(482,150,35,28,PALE); box(528,150,35,28,PALE)
        circle(491,198,6,BLUE,BLUE); circle(554,198,6,BLUE,BLUE)
        for x in (490,555): line([(x,218),(x-9,245)],INK,3)
        line([(481,233),(564,233)],INK,3); line([(478,245),(567,245)],INK,3)
        box(245,50,150,300,'#eef1f3',GRAY)
        for y in range(65,340,42): line([(320,y),(320,y+22)],GRAY,4)
        line([(195,192),(445,192)],BLUE,3); circle(195,192,6,BLUE,BLUE); circle(445,192,6,BLUE,BLUE)
    elif id=="core65-to-01":
        # Both people reach toward the same receipt; arrow indicates recipient.
        person(145,205); person(495,205)
        line([(171,200),(235,185),(267,192)])
        line([(469,200),(405,185),(373,192)])
        box(267,160,106,66,PALE,BLUE)
        for y in (176,189,202): line([(281,y),(358,y)],GRAY,3)
        arrow(260,267,385,267)
    elif id=="core65-contrast-24-up":
        # Same printer at two points: paper supply visibly goes to zero.
        for x in (65,415):
            box(x,156,160,110,PALE); box(x+26,178,108,37,'white')
            line([(x+32,196),(x+128,196)],GRAY,3)
            circle(x+136,237,6,BLUE,BLUE)
            box(x+32,110,96,49,'white',GRAY)
        for y in (113,122,131,140): line([(101,y),(189,y)],INK,3)
        box(447,114,96,41,'white',GRAY)
        arrow(248,210,392,210)
    elif id=="core65-contrast-26-over":
        # Continuous bridge deck; feet touch the walking surface.
        d.rectangle((145,270,495,338),fill=PALE)
        for y in (288,308,328):
            for x in (155,245,335,425): line([(x,y),(x+40,y)],BLUE,2)
        box(24,215,121,123,'white',GRAY); box(495,215,121,123,'white',GRAY)
        line([(100,215),(540,215)],INK,10)
        line([(145,215),(145,270)],INK,5); line([(495,215),(495,270)],INK,5)
        person(310,148); arrow(352,177,454,177)
    elif id=="core65-contrast-30-to":
        # Grounded walking figure, briefcase and office entrance mark the destination.
        house(50,182);building(478,170)
        line([(35,282),(605,282)],GRAY,4)
        circle(300,148,21);line([(300,169),(300,225),(268,282)]);line([(300,225),(336,282)])
        line([(276,208),(300,186),(326,209)]);box(323,209,34,29,PALE,INK)
        line([(332,209),(332,203),(348,203),(348,209)],INK,3)
        arrow(360,243,469,243)
        # Low sun indicates morning without claiming an exact time.
        d.arc((92,67,148,123),180,360,fill=BLUE,width=4);line([(85,95),(155,95)],GRAY,3)
        for x,y,u,v in ((120,56,120,44),(88,70,78,60),(152,70,162,60)):line([(x,y),(u,v)],BLUE,3)
    elif id=="core65-contrast-32-by":
        box(130,130,370,135,PALE); box(154,148,82,70); box(251,148,82,70); box(348,148,82,70)
        circle(205,266,23); circle(432,266,23)
        for x in (195,292,389): circle(x,174,13,'white',INK); line([(x,188),(x,207)],INK,4)
        arrow(510,195,595,195)
    elif id=="core65-at-01":
        # Noon: clock at twelve with overhead sun, outside library.
        circle(320,95,57,'white',INK)
        for x,y,u,v in ((320,43,320,50),(320,140,320,147),(268,95,275,95),(365,95,372,95)):line([(x,y),(u,v)],GRAY,3)
        line([(320,95),(320,51)],BLUE,7);line([(320,95),(320,69)],INK,3);circle(320,95,5,BLUE,BLUE)
        circle(490,75,22,'#FFF3C6','#C18B25')
        from math import cos,sin,pi
        for j in range(8):
            a=j*pi/4;line([(490+29*cos(a),75+29*sin(a)),(490+40*cos(a),75+40*sin(a))],'#C18B25',3)
        d.polygon([(190,190),(320,155),(450,190)],fill=PALE,outline=INK);box(200,190,240,112,'white',INK)
        for x in (225,390):
            box(x,207,25,80,PALE,INK)
            for y in (229,255): line([(x+3,y),(x+22,y)],INK,2)
            for y in (212,238,264): line([(x+8,y),(x+8,y+14)],BLUE,3);line([(x+17,y),(x+17,y+14)],GRAY,3)
        box(291,226,58,76,PALE,INK)
        for x in (260,278,296,314,332,350,368): line([(x,193),(x,208)],GRAY,3)
        person(140,243);person(500,243);line([(106,310),(534,310)],GRAY,3)
    elif id=="core65-contrast-29-with":
        # Pen held at the writing point; signature is a non-letter stroke.
        box(135,64,330,267,'white',GRAY)
        for y in (108,139,170): line([(177,y),(419,y)],GRAY,3)
        line([(177,267),(420,267)],GRAY,3)
        line([(216,258),(233,241),(246,263),(271,240),(292,254)],INK,4)
        d.polygon([(292,254),(373,140),(391,153),(309,266)],fill=PALE,outline=INK)
        d.polygon([(292,254),(309,266),(287,275)],fill=BLUE,outline=INK)
        d.polygon([(375,155),(418,136),(460,175),(463,232),(423,251),(395,208),(368,196)],fill='white',outline=INK)
        line([(418,153),(440,180),(437,215)],INK,3)
    elif id=="core65-contrast-31-from":
        # Worker and laptop inside a house, with no destination arrow.
        d.polygon([(100,145),(320,50),(540,145)],fill=PALE,outline=INK)
        line([(100,145),(320,50),(540,145)],INK,6)
        box(116,145,408,190,'white',INK)
        box(151,176,66,61,PALE,GRAY);line([(184,176),(184,237)],GRAY,3);line([(151,206),(217,206)],GRAY,3)
        circle(285,200,20);line([(285,221),(285,266),(321,266),(321,303)]);line([(285,238),(332,252)])
        line([(256,268),(299,268),(299,303)],GRAY,4)
        box(336,202,99,58,PALE,INK);line([(329,265),(443,265)],INK,5)
        line([(315,270),(455,270)],INK,5);line([(325,270),(325,310)],INK,4);line([(445,270),(445,310)],INK,4)
    elif id=="core65-come-01":
        # A stationary speaker invites a colleague toward the laptop.
        line([(40,320),(600,320)],GRAY,3)
        circle(170,135,24,PALE,INK);line([(170,159),(170,245),(145,320)]);line([(170,245),(195,320)])
        line([(170,185),(218,170),(245,145)]);line([(245,145),(230,143)],INK,3)
        box(62,196,95,56,PALE);line([(52,258),(185,258)],INK,5);line([(80,258),(80,320)],INK,4);line([(146,258),(146,320)],INK,4)
        circle(490,135,24);line([(490,159),(490,245),(450,320)]);line([(490,245),(532,303)])
        line([(490,185),(460,214),(432,205)]);line([(490,185),(520,207),(528,228)])
        arrow(416,258,263,258)
    elif id=="core65-feel-01":
        # Cold posture and shivering; jacket remains within reach.
        circle(207,123,24,PALE,INK);line([(207,147),(207,234),(183,309)]);line([(207,234),(232,309)])
        line([(207,164),(166,194),(221,179)]);line([(207,168),(250,192),(192,178)])
        for x,y in ((137,153),(270,164),(149,238),(258,233)):
            line([(x,y),(x-8,y+9),(x+8,y+18),(x,y+27)],BLUE,4)
        line([(438,112),(438,310)],GRAY,4);line([(403,310),(474,310)],GRAY,4)
        d.polygon([(403,138),(420,122),(438,143),(456,122),(473,138),(510,203),(477,221),(464,193),(464,272),(412,272),(412,193),(399,221),(366,203)],fill=PALE,outline=INK)
        line([(438,145),(438,272)],BLUE,4);line([(417,236),(430,236)],INK,3);line([(446,236),(459,236)],INK,3)
        arrow(286,208,359,208)
    elif id=="core65-need-01":
        # Heavy box at staircase; the person requests assistance, not completed help.
        line([(35,330),(605,330)],GRAY,3)
        line([(400,330),(400,288),(440,288),(440,246),(480,246),(480,204),(520,204),(520,162),(560,162),(560,120),(605,120)],INK,6)
        circle(143,150,23);line([(143,173),(165,234),(137,330)]);line([(165,234),(198,330)])
        box(205,228,155,102,PALE);line([(282,228),(282,330)],BLUE,4);line([(205,250),(360,250)],BLUE,3)
        line([(151,190),(181,215),(205,239)]);line([(157,201),(182,242),(205,262)])
        for x,y in ((183,152),(191,169)):line([(x,y),(x+10,y-9)],BLUE,3)
        circle(105,70,22,'white',GRAY);line([(105,92),(105,106),(126,121)],GRAY,3)
        line([(96,65),(100,57),(112,57),(117,65),(111,73),(105,77)],BLUE,3);circle(105,84,2,BLUE,BLUE)
        # Question symbol is pictorial punctuation, not answer text.
    elif id=="core65-out-01":
        # Blue stock slot is empty; identical black jackets remain on adjacent rack.
        for x in (45,330):
            box(x,88,265,232,'white',GRAY);line([(x+22,135),(x+243,135)],INK,4)
            line([(x+18,290),(x+247,290)],GRAY,3)
        box(141,51,70,23,'#2679B5','#2679B5');box(426,51,70,23,'#273746','#273746')
        for x in (102,177,252,385,460,535):
            line([(x,135),(x,150),(x+8,155)],GRAY,3)
            line([(x+8,155),(x-28,177),(x+28,177),(x+8,155)],GRAY,3)
        for x in (385,460,535):
            d.polygon([(x-22,179),(x-13,165),(x,180),(x+13,165),(x+22,179),(x+35,217),(x+22,224),(x+18,210),(x+18,270),(x-18,270),(x-18,210),(x-22,224),(x-35,217)],fill=INK,outline=INK)
            line([(x,182),(x,269)],GRAY,2)
    elif id=="go-03":
        # Flight booking payment stops at an error; support is contacted, outcome unknown.
        box(34,111,192,148,PALE);box(48,126,164,113,'white',GRAY)
        d.polygon([(65,175),(185,161),(198,169),(185,179),(146,181),(119,204),(106,204),(117,182),(67,188)],fill=PALE,outline=INK)
        line([(146,168),(129,146),(138,146),(164,166)],INK,3)
        box(258,158,112,74,PALE);line([(260,178),(368,178)],INK,5);line([(275,211),(310,211)],GRAY,3)
        circle(313,113,19,'#FFF1EE','#B54C3D');line([(304,104),(322,122)],'#B54C3D',4);line([(322,104),(304,122)],'#B54C3D',4)
        arrow(230,197,250,197);arrow(379,197,417,197)
        person(510,199);d.arc((482,117,538,183),180,360,fill=BLUE,width=5)
        box(480,150,9,22,PALE,BLUE);box(531,150,9,22,PALE,BLUE);line([(535,173),(528,181),(514,181)],BLUE,3)
    elif id=="core65-contrast-02-make":
        # Same target file: a longer route and a shortcut route.
        for y in (120,270):
            box(40,y-34,70,68,PALE);box(520,y-34,80,68,'white',INK)
            line([(535,y-12),(583,y-12)],GRAY,3);line([(535,y+2),(583,y+2)],GRAY,3);line([(535,y+16),(567,y+16)],GRAY,3)
        for x,y in ((161,72),(281,165),(401,72)):
            box(x,y-25,75,50,PALE);line([(x+10,y-8),(x+36,y-8),(x+43,y-1),(x+65,y-1)],INK,3)
        arrow(112,114,156,82);arrow(239,84,279,152);arrow(359,152,399,82);arrow(478,84,517,114)
        arrow(115,270,515,270)
        circle(310,270,19,'white',BLUE);line([(301,270),(308,277),(320,261)],BLUE,4)
    elif id=="core65-contrast-03-do":
        # One colleague works, the other checks the resulting document.
        for x in (125,495):
            person(x,200);line([(x-60,269),(x+60,269)],INK,5)
        box(182,163,98,71,PALE);line([(175,241),(288,241)],INK,4)
        line([(151,202),(180,235),(218,240)],INK,3)
        box(340,150,93,112,'white',INK)
        for y in (170,193,216):line([(353,y),(385,y)],GRAY,3);line([(395,y),(401,y+6),(416,y-7)],BLUE,3)
        arrow(285,270,333,270);line([(470,204),(435,210)],INK,4)
    elif id=="have-04":
        # Meeting departure and obligation to collect child; no invented time.
        box(45,145,175,148,PALE);box(78,200,108,50,'white',GRAY)
        for x in (97,164):circle(x,180,14,'white',INK)
        circle(254,145,21);line([(254,167),(254,240),(225,313)]);line([(254,240),(282,313)])
        line([(254,185),(225,209),(208,209)]);line([(254,185),(281,204),(291,223)])
        box(288,70,115,79,'white',BLUE);line([(307,94),(344,94)],GRAY,3);line([(307,112),(344,112)],GRAY,3)
        line([(365,105),(372,113),(386,93)],BLUE,4)
        line([(345,149),(305,177),(320,149)],BLUE,3)
        arrow(300,260,415,260)
        d.polygon([(425,164),(508,124),(591,164)],fill=PALE,outline=INK);box(437,164,142,119,'white',INK)
        box(493,219,31,64,PALE);box(453,185,25,25,PALE);box(541,185,25,25,PALE)
        circle(598,239,12);line([(598,251),(598,280),(585,313)],INK,4);line([(598,280),(612,313)],INK,4)
        line([(588,267),(598,263),(608,269)],INK,3);line([(30,313),(620,313)],GRAY,3)
    elif id=="give-02":
        # Colleague offers interview advice; interview preparation, not interview success.
        person(116,207);person(511,207)
        box(173,71,295,119,PALE,BLUE);line([(180,190),(161,210),(218,190)],BLUE,3)
        box(204,92,85,74,'white',INK)
        for y in (107,128,149):line([(215,y),(253,y)],GRAY,3);line([(264,y),(270,y+5),(280,y-6)],BLUE,3)
        circle(351,111,12);circle(418,111,12);line([(351,124),(351,151)],INK,3);line([(418,124),(418,151)],INK,3);line([(335,151),(434,151)],INK,3)
        arrow(166,254,458,254)
    elif id=="set-03":
        # Alarm clock set to six; morning sun, no earlier time implied.
        circle(320,205,111,PALE,INK)
        from math import sin,cos,pi
        for j in range(12):
            a=j*pi/6;line([(320+91*sin(a),205-91*cos(a)),(320+102*sin(a),205-102*cos(a))],GRAY,4)
        line([(320,205),(320,109)],INK,5);line([(320,205),(320,268)],BLUE,8);circle(320,205,7,INK,INK)
        d.arc((207,72,265,126),180,360,fill=INK,width=5);d.arc((375,72,433,126),180,360,fill=INK,width=5)
        line([(244,294),(220,329)],INK,5);line([(396,294),(420,329)],INK,5)
        d.arc((510,101,566,157),180,360,fill='#C18B25',width=4);line([(494,129),(582,129)],GRAY,3)
        for x,y,u,v in ((538,87,538,74),(512,94,503,83),(564,94,573,83)):line([(x,y),(u,v)],'#C18B25',3)
        box(69,172,66,46,PALE);line([(85,195),(119,195)],BLUE,5);arrow(145,195,195,195)
    elif id=="put-05":
        # Same person before and after wearing the jacket, legs and arms remain visible.
        line([(55,310),(585,310)],GRAY,3)
        def standing(x):
            circle(x,132,22);line([(x,154),(x,232),(x-29,310)]);line([(x,232),(x+29,310)])
            line([(x,177),(x-45,217)]);line([(x,177),(x+45,217)])
        def jacket(x,y):
            d.polygon([(x-30,y),(x-15,y-9),(x,y+5),(x+15,y-9),(x+30,y),(x+57,y+46),(x+43,y+57),(x+28,y+34),(x+28,y+79),(x-28,y+79),(x-28,y+34),(x-43,y+57),(x-57,y+46)],fill=PALE,outline=INK)
            line([(x,y+5),(x,y+77)],BLUE,4)
        standing(128);jacket(270,146);arrow(340,219,408,219)
        standing(492);jacket(492,158)
    elif id=="core65-contrast-05-be":
        # Feet on shared floor; hand reaches spoon into cooking pot.
        line([(35,330),(605,330)],GRAY,3)
        circle(180,130,23);line([(180,153),(180,238),(149,330)]);line([(180,238),(209,330)])
        line([(180,172),(225,205),(273,184)]);line([(180,178),(146,217)])
        box(308,237,240,93,PALE);box(324,253,89,58,'white',GRAY);box(434,253,96,58,'white',GRAY)
        box(351,184,146,53,'white',INK);line([(342,184),(505,184)],INK,5);line([(497,203),(525,203)],INK,5)
        line([(273,184),(395,218)],BLUE,6)
        for x in (374,416,458):line([(x,172),(x-8,153),(x,134)],GRAY,3)
    elif id=="core65-contrast-11-try":
        # Reopen unresponsive app; no success checkmark or asserted result.
        for x in (62,454):
            box(x,65,124,270,PALE);box(x+12,91,100,208,'white',GRAY);circle(x+62,317,6)
        box(84,121,80,70,PALE);circle(124,155,18,'white',GRAY)
        line([(124,142),(124,156)],INK,4);circle(124,165,3,INK,INK)
        box(280,121,80,70,PALE);line([(280,121),(360,121)],GRAY,3)
        d.arc((271,206,369,304),40,330,fill=BLUE,width=6)
        d.polygon([(368,253),(349,237),(347,262)],fill=BLUE)
        arrow(194,211,264,211);arrow(376,211,446,211)
        box(476,121,80,70,PALE);circle(516,155,13,'white',GRAY)
        for i in range(3):circle(497+i*19,222,3,GRAY,GRAY)
    elif id=="core65-contrast-16-see":
        # Bird outside the window; gaze from inside to outside.
        person(135,207);box(259,75,318,232,PALE);line([(418,75),(418,307)],GRAY,5);line([(259,191),(577,191)],GRAY,5)
        line([(260,287),(576,287)],GRAY,3)
        d.ellipse((452,128,505,163),fill='white',outline=INK,width=4);circle(503,135,12,'white',INK)
        d.polygon([(515,132),(532,138),(515,142)],fill=BLUE);d.polygon([(454,145),(438,127),(442,155)],fill=PALE,outline=INK)
        d.arc((465,133,493,155),10,170,fill=INK,width=3);circle(506,132,2,INK,INK)
        line([(170,165),(233,151)],BLUE,3);line([(233,151),(251,148)],BLUE,3)
        d.arc((280,102,326,148),180,360,fill='#C18B25',width=3);line([(275,125),(331,125)],GRAY,3)
    elif id=="core65-contrast-09-let":
        # Friends at exit, shared departure proposed; film is the destination.
        box(425,73,158,116,PALE);box(444,90,120,78,'white',GRAY)
        d.polygon([(487,108),(487,150),(530,129)],fill=BLUE)
        box(301,157,69,154,'white',INK);circle(353,236,4,BLUE,BLUE)
        person(112,230);person(239,230)
        line([(138,225),(173,190),(190,190)],INK,4)
        bubble(105,81);arrow(179,258,290,258);arrow(381,258,473,258)
        line([(46,311),(603,311)],GRAY,3)
    elif id=="core65-happen-01":
        # Unknown source of outside noise; question addressed to another person.
        box(44,84,170,174,PALE);line([(129,84),(129,258)],GRAY,4);line([(44,171),(214,171)],GRAY,4)
        for x in (78,104,132):d.arc((x-20,112,x+20,152),285,75,fill=BLUE,width=4)
        person(297,235);person(526,235)
        box(337,83,131,72,'white',BLUE);line([(355,155),(330,179),(384,155)],BLUE,3)
        d.arc((385,96,421,132),180,480,fill=BLUE,width=4);line([(403,129),(403,136)],BLUE,3);circle(403,145,3,BLUE,BLUE)
        line([(240,310),(588,310)],GRAY,3)
    elif id=="core65-contrast-12-know":
        # Question about practical skill, no claim that listener knows.
        person(115,236);person(519,236)
        box(188,58,263,150,PALE,BLUE);line([(199,208),(163,229),(246,208)],BLUE,3)
        circle(265,134,48,'white',INK);circle(265,134,39,'white',GRAY);circle(265,134,5,INK,INK)
        for j in range(8):
            from math import sin,cos,pi
            a=j*pi/4;line([(265,134),(265+37*cos(a),134+37*sin(a))],GRAY,2)
        d.polygon([(330,163),(371,122),(365,111),(387,94),(392,113),(380,133),(342,176)],fill='white',outline=INK)
        d.arc((399,81,429,111),180,480,fill=BLUE,width=4);line([(414,108),(414,119)],BLUE,3);circle(414,128,3,BLUE,BLUE)
        line([(48,311),(589,311)],GRAY,3)
    elif id=="core65-find-01":
        # Traveler inspects departure board; no invented departure time.
        box(310,64,275,222,PALE);box(327,81,241,44,'white',GRAY)
        box(342,90,44,23,PALE,INK);circle(352,111,3);circle(375,111,3)
        for y in (149,193,237):
            line([(327,y+27),(568,y+27)],GRAY,2);line([(346,y),(423,y)],GRAY,4);line([(346,y+10),(400,y+10)],GRAY,3)
            box(463,y-4,85,24,'white',GRAY)
        person(128,233);line([(154,230),(211,184),(250,178)],INK,4)
        circle(266,164,32,'white',BLUE);line([(289,187),(319,216)],BLUE,6)
        line([(246,164),(255,174),(282,150)],GRAY,3)
        arrow(208,258,302,258);line([(65,307),(583,307)],GRAY,3)
    elif id=="core65-tell-01":
        # Reception desk and instruction toward an outside waiting bench.
        line([(30,319),(608,319)],GRAY,3)
        person(112,223);box(49,221,162,98,PALE,INK)
        box(126,184,68,36,'white',GRAY)
        circle(282,151,21);line([(282,173),(282,244),(255,319)]);line([(282,244),(309,319)])
        line([(112,197),(169,176),(226,176)],INK,4);arrow(226,176,251,176)
        line([(368,64),(368,181)],INK,7);line([(368,270),(368,319)],INK,7)
        arrow(318,230,428,230)
        box(444,232,140,19,PALE);line([(460,251),(460,319)],INK,4);line([(568,251),(568,319)],INK,4)
        line([(450,209),(578,209)],GRAY,5);line([(450,209),(450,232)],GRAY,3);line([(578,209),(578,232)],GRAY,3)
    elif id=="core65-ask-01":
        # A file cannot open; user requests help from coworker, no resolution asserted.
        person(128,237);person(510,237)
        box(200,150,116,80,PALE);line([(193,237),(323,237)],INK,5)
        box(220,166,74,47,'white',GRAY);line([(233,178),(268,178)],GRAY,3)
        line([(252,184),(270,202)],'#B54C3D',4);line([(270,184),(252,202)],'#B54C3D',4)
        box(61,46,126,72,'white',BLUE);line([(112,118),(128,159),(140,118)],BLUE,3)
        d.arc((107,58,141,92),180,480,fill=BLUE,width=4);line([(124,89),(124,96)],BLUE,3);circle(124,106,3,BLUE,BLUE)
        arrow(340,232,462,232);line([(55,304),(585,304)],GRAY,3)
    elif id=="core65-contrast-28-for":
        # Purchase and intended recipient, not merely movement of a sandwich.
        person(104,179);box(35,226,158,91,PALE)
        box(135,171,53,31,'white',GRAY);line([(143,185),(179,185)],GRAY,3)
        circle(234,195,12,PALE,BLUE);line([(234,184),(234,206)],BLUE,2)
        arrow(217,195,191,195)
        person(322,250);person(540,250)
        d.polygon([(365,181),(402,144),(439,181)],fill='#F7E7C5',outline=INK)
        line([(365,182),(439,182)],'#4C8D6B',5);line([(367,192),(437,192)],INK,4)
        line([(348,246),(364,192)],INK,4);arrow(444,202,497,202)
        line([(33,317),(602,317)],GRAY,3)
    elif id=="core65-like-01":
        # Enjoyed riverside walk after work; smiling face and relaxed posture.
        box(38,115,105,92,PALE);box(57,132,27,22,'white',GRAY);box(97,132,27,22,'white',GRAY);box(81,172,25,35,'white',GRAY)
        arrow(160,220,220,220)
        circle(321,146,23,'white',INK);d.arc((309,139,333,157),0,180,fill=INK,width=3)
        circle(313,139,2,INK,INK);circle(329,139,2,INK,INK)
        line([(321,169),(321,230),(288,289)]);line([(321,230),(354,276)])
        line([(321,184),(292,211),(270,200)]);line([(321,184),(352,208),(371,194)])
        line([(42,289),(598,289)],GRAY,3)
        d.rectangle((42,307,598,348),fill=PALE)
        for x in (60,185,310,435):d.arc((x,311,x+90,333),0,180,fill=BLUE,width=3)
        d.arc((488,84,544,140),180,360,fill='#C18B25',width=4);line([(478,112),(554,112)],GRAY,3)
    elif id=="core65-contrast-17-look":
        # Observable tired appearance, with a question about sleep rather than a cause.
        circle(200,127,28,'white',INK)
        line([(182,125),(194,125)],GRAY,3);line([(207,125),(219,125)],GRAY,3)
        d.arc((189,137,211,150),180,360,fill=INK,width=3)
        line([(200,155),(184,235),(159,312)]);line([(184,235),(220,312)])
        line([(194,175),(166,198),(161,233)]);line([(194,175),(222,203),(223,233)])
        person(500,245)
        box(286,66,166,108,'white',BLUE);line([(420,174),(477,199),(439,174)],BLUE,3)
        box(303,120,67,30,PALE);box(307,112,27,19,'white',GRAY);line([(306,112),(306,156)],INK,3);line([(370,120),(370,156)],INK,3)
        d.arc((387,83,421,117),180,480,fill=BLUE,width=4);line([(404,114),(404,124)],BLUE,3);circle(404,134,3,BLUE,BLUE)
        line([(80,312),(575,312)],GRAY,3)
    elif id=="core65-if-01":
        # Condition leads to staying home. No alternative outcome asserted.
        box(56,92,218,221,'white',GRAY);box(76,112,178,95,PALE,GRAY)
        d.ellipse((105,130,171,173),fill='white',outline=INK,width=3);d.ellipse((146,125,215,173),fill='white',outline=INK,width=3)
        for x in (116,150,184,215):line([(x,184),(x-10,205)],BLUE,4)
        d.polygon([(150,227),(165,212),(180,227),(165,242)],fill=PALE,outline=BLUE)
        arrow(274,207,365,207)
        d.polygon([(375,154),(478,85),(581,154)],fill=PALE,outline=INK);box(389,154,178,160,'white',INK)
        circle(478,199,19);line([(478,219),(478,253),(456,290)]);line([(478,253),(500,290)])
        line([(454,235),(478,225),(502,235)]);line([(410,290),(546,290)],GRAY,3)
    elif id=="core65-want-01":
        # Current intention to leave before anticipated congestion, not a completed departure.
        person(116,233);box(151,246,61,52,PALE);line([(167,246),(167,235),(196,235),(196,246)],INK,3)
        box(55,60,240,102,'white',BLUE);line([(106,162),(117,166),(138,162)],BLUE,3)
        for x in (78,143,208):
            box(x,96,43,26,PALE);circle(x+9,123,5);circle(x+34,123,5)
        line([(70,137),(276,137)],GRAY,3)
        box(389,116,113,184,PALE);box(405,132,80,168,'white',INK);circle(470,222,4,BLUE,BLUE)
        arrow(235,267,376,267);line([(42,300),(591,300)],GRAY,3)
    elif id=="core65-say-01":
        # The speech content is a shop closing at six; no time of day asserted.
        person(121,241);person(526,241)
        box(185,52,270,148,'white',BLUE);line([(206,200),(159,221),(248,200)],BLUE,3)
        box(208,104,104,74,PALE);box(246,132,28,46,'white',INK)
        line([(204,104),(218,81),(302,81),(316,104)],INK,4)
        for x in (218,240,262,284,306):line([(x,84),(x-6,103)],GRAY,3)
        circle(382,119,39,'white',INK);line([(382,119),(382,85)],INK,4);line([(382,119),(382,141)],BLUE,6);circle(382,119,4,BLUE,BLUE)
        box(249,151,16,14,PALE,INK);d.arc((252,141,263,154),180,360,fill=INK,width=3)
        line([(60,308),(587,308)],GRAY,3)
    elif id=="core65-talk-01":
        # Lunch precedes a proposed conversation; a question does not imply agreement.
        box(35,129,155,132,PALE);circle(111,195,37,'white',INK);circle(111,195,24,'white',GRAY)
        line([(58,158),(58,232)],INK,4);line([(165,158),(165,232)],INK,4)
        arrow(203,195,267,195)
        person(330,249);person(541,249)
        box(347,75,157,82,'white',BLUE);line([(362,157),(340,178),(393,157)],BLUE,3)
        d.arc((408,88,442,122),180,480,fill=BLUE,width=4);line([(425,119),(425,130)],BLUE,3);circle(425,140,3,BLUE,BLUE)
        line([(275,316),(599,316)],GRAY,3)
    elif id=="core65-call-01":
        # Meeting and incoming call; later return call is intended, not completed.
        box(37,110,204,157,PALE);box(77,168,123,61,'white',GRAY)
        for x in (104,169):circle(x,141,14,'white',INK)
        box(214,187,40,65,'white',INK);box(221,196,26,43,PALE,GRAY)
        for x in (202,265):d.arc((x-9,196,x+9,232),270,90,fill=BLUE,width=3)
        arrow(268,267,363,267)
        circle(320,134,47,'white',INK)
        for j in range(12):
            from math import sin,cos,pi
            a=j*pi/6;line([(320+37*sin(a),134-37*cos(a)),(320+43*sin(a),134-43*cos(a))],GRAY,3)
        d.arc((283,97,357,171),270,330,fill=BLUE,width=6)
        box(386,84,204,235,'white',BLUE);line([(400,84),(378,67),(438,84)],BLUE,3)
        person(453,231);box(479,170,38,61,PALE,INK);line([(477,211),(460,202)],INK,4)
        d.arc((527,155,571,199),100,280,fill=BLUE,width=4);arrow(557,196,542,205)
    elif id=="core65-but-01":
        # Desired ticket contrasted with unaffordable cost; no numerical price implied.
        person(119,243);box(50,47,149,79,'white',BLUE);line([(100,126),(119,174),(143,126)],BLUE,3)
        box(76,68,98,38,PALE,INK);line([(99,68),(99,106)],GRAY,3)
        arrow(164,248,267,248)
        circle(320,248,25,'#FFF1EE','#B54C3D');line([(306,234),(334,262)],'#B54C3D',5)
        box(390,97,193,205,PALE);box(410,120,151,49,'white',INK);line([(437,120),(437,169)],GRAY,3)
        for x in (434,468,502,536):
            circle(x,205,12,PALE,BLUE);line([(x,198),(x,212)],BLUE,2)
        box(435,251,99,35,'white',INK);circle(450,268,9,PALE,BLUE)
        line([(450,262),(450,274)],BLUE,2);line([(421,237),(551,237)],GRAY,3)
        line([(37,310),(603,310)],GRAY,3)
    elif id=="core65-so-01":
        # Closed restaurant leads to customers leaving, without suggesting a new destination.
        box(43,104,234,186,PALE);line([(37,104),(57,70),(263,70),(283,104)],INK,4)
        box(74,133,76,75,'white',GRAY);circle(112,170,24,'white',INK)
        line([(84,144),(84,193)],GRAY,3);line([(139,144),(139,193)],GRAY,3)
        box(174,146,70,144,'white',INK);line([(181,152),(237,284)],GRAY,3);line([(237,152),(181,284)],GRAY,3)
        box(194,211,30,26,PALE,INK);d.arc((199,194,219,218),180,360,fill=INK,width=4)
        arrow(291,260,390,260);person(451,223);person(552,223)
        line([(31,290),(607,290)],GRAY,3)
    elif id=="core65-contrast-34-while":
        # Opposing groups respond to the same plan, rather than different proposals.
        box(258,120,124,143,PALE);box(273,136,94,109,'white',GRAY)
        for y in (156,180,204,228):line([(285,y),(350,y)],GRAY,3)
        for x in (88,180,460,552):person(x,242)
        circle(134,98,30,'white','#4C8D6B');line([(119,98),(129,109),(150,85)],'#4C8D6B',6)
        circle(506,98,30,'white','#B54C3D');line([(493,85),(519,111)],'#B54C3D',6);line([(519,85),(493,111)],'#B54C3D',6)
        line([(228,195),(258,195)],BLUE,3);line([(382,195),(412,195)],BLUE,3)
        line([(32,309),(608,309)],GRAY,3)
    elif id=="core65-contrast-36-until":
        # Stay indoors throughout rain; stopping rain is the endpoint, no departure asserted.
        for x in (45,365):
            d.polygon([(x,160),(x+115,95),(x+230,160)],fill=PALE,outline=INK);box(x+12,160,206,142,'white',INK)
            person(x+76,220);person(x+154,220);line([(x+30,287),(x+200,287)],GRAY,3)
        for x in (44,92,140,188,236):line([(x,65),(x-9,88)],BLUE,4)
        # Clear precipitation, not an assertion of sunshine.
        for x in (47,262):line([(x,181),(x-8,202)],BLUE,3)
        line([(160,330),(480,330)],BLUE,5);circle(160,330,5,BLUE,BLUE);circle(480,330,7,'white',BLUE)
        line([(480,308),(480,350)],GRAY,3)
    elif id=="core65-think-01":
        # Consider the offer; acceptance and refusal are still alternatives.
        person(120,246);box(160,189,112,76,PALE)
        for y in (208,227,246):line([(174,y),(256,y)],GRAY,3)
        box(310,65,275,215,'white',BLUE);circle(285,192,9,'white',BLUE);circle(270,181,5,'white',BLUE)
        box(333,141,67,77,PALE);line([(345,159),(388,159)],GRAY,3);line([(345,180),(388,180)],GRAY,3)
        arrow(404,167,468,127);arrow(404,192,468,230)
        circle(514,115,23,'white','#4C8D6B');line([(502,115),(511,124),(527,103)],'#4C8D6B',4)
        circle(514,238,23,'white','#B54C3D');line([(503,227),(525,249)],'#B54C3D',4);line([(525,227),(503,249)],'#B54C3D',4)
        line([(50,313),(590,313)],GRAY,3)
    elif id=="core65-contrast-14-mean":
        # Job entails weekend work; seven-day week with final two days grouped.
        box(49,112,172,182,PALE);box(77,145,115,58,'white',INK);line([(107,145),(107,132),(162,132),(162,145)],INK,4)
        for y in (225,248,271):line([(72,y),(197,y)],GRAY,3)
        arrow(238,203,298,203)
        box(312,114,286,181,'white',INK);line([(312,151),(598,151)],GRAY,3)
        for j in range(7):
            x=324+38*j;box(x,167,33,83,PALE if j>=5 else 'white',BLUE if j>=5 else GRAY)
            if j>=5:
                box(x+5,192,23,18,'white',BLUE);line([(x+12,192),(x+12,187),(x+21,187),(x+21,192)],BLUE,2)
        line([(516,266),(516,280),(592,280),(592,266)],BLUE,4)
    elif id=="core65-believe-01":
        # The other person reports an unspecified event; the listener trusts the account despite not seeing it.
        person(110,247);person(520,247)
        box(150,78,193,118,'white',BLUE);line([(172,196),(138,215),(204,196)],BLUE,3)
        circle(204,119,15);line([(204,134),(204,169),(190,184)],INK,3);line([(204,169),(218,184)],INK,3)
        box(246,111,72,54,PALE,GRAY)
        for y in (124,139,151):line([(255,y),(308,y)],GRAY,3)
        arrow(170,273,465,273)
        box(405,48,178,111,'white',GRAY);circle(505,175,8,'white',GRAY);circle(514,191,4,'white',GRAY)
        d.ellipse((429,80,493,119),fill='white',outline=INK,width=3);circle(461,99,9,PALE,INK)
        line([(426,71),(496,129)],'#B54C3D',5)
        circle(549,100,20,'white','#4C8D6B');line([(538,100),(546,108),(560,89)],'#4C8D6B',4)
        circle(399,273,22,'white','#4C8D6B');line([(387,273),(396,282),(412,261)],'#4C8D6B',5)
        line([(45,314),(595,314)],GRAY,3)
    elif id=="core65-contrast-22-on":
        # Nurse assigned to a hospital workstation during night duty.
        box(38,91,133,224,PALE);box(58,111,93,86,'white',INK)
        line([(104,131),(104,176)],BLUE,9);line([(82,154),(126,154)],BLUE,9)
        box(80,239,51,76,'white',INK)
        circle(282,131,23);line([(282,154),(282,235),(256,315)]);line([(282,235),(308,315)])
        box(259,165,46,59,PALE,INK);line([(282,171),(282,187)],BLUE,5);line([(274,179),(290,179)],BLUE,5)
        line([(305,184),(344,216),(377,216)],INK,4)
        box(366,229,204,86,PALE);box(402,166,103,59,'white',INK);line([(453,225),(453,229)],INK,4)
        d.ellipse((515,55,569,109),fill=BLUE);d.ellipse((534,46,579,97),fill='white')
        for x,y in ((492,67),(585,89),(575,52)):circle(x,y,2,BLUE,BLUE)
        line([(30,315),(610,315)],GRAY,3)
    elif id=="core65-contrast-35-since":
        # Sufficient available time motivates choosing a walk over a taxi, without a fixed clock time.
        box(43,55,203,266,'white',GRAY)
        circle(144,134,56,'white',INK);d.arc((97,87,191,181),-90,195,fill=BLUE,width=9)
        line([(144,134),(144,98)],BLUE,4);circle(144,134,5,BLUE,BLUE)
        box(65,218,159,23,'white',GRAY);d.rounded_rectangle((68,221,214,238),radius=5,fill=BLUE)
        box(65,266,102,19,PALE,BLUE);line([(168,263),(168,291)],BLUE,3)
        arrow(255,186,319,186)
        box(333,48,265,140,PALE,BLUE)
        person(376,112);person(455,112)
        circle(558,116,23,'white','#4C8D6B');line([(546,116),(555,125),(571,104)],'#4C8D6B',4)
        box(333,202,265,119,'white',GRAY);box(370,247,111,39,PALE,GRAY);box(395,226,62,24,'white',GRAY)
        box(414,215,24,11,'white',GRAY);circle(391,288,10,'white',GRAY);circle(460,288,10,'white',GRAY)
        circle(558,258,23,'white',GRAY);line([(544,244),(572,272)],GRAY,4)
    elif id=="core65-whether-01":
        # Both alternatives remain in thought, not an actual decision.
        person(113,245);box(207,50,383,275,'white',BLUE);circle(185,166,8,'white',BLUE);circle(168,181,5,'white',BLUE)
        line([(398,64),(398,309)],GRAY,3)
        for x in (266,334):person(x,232)
        for x,y in ((255,98),(304,80),(348,102)):
            d.ellipse((x-12,y-16,x+12,y+16),fill=PALE,outline=BLUE,width=3);line([(x,y+16),(x,y+35)],GRAY,2)
        house(441,174);person(499,232)
        circle(398,99,21,'white',BLUE);d.arc((387,84,409,106),180,480,fill=BLUE,width=3);line([(398,104),(398,112)],BLUE,3);circle(398,118,2,BLUE,BLUE)
    elif id=="core65-contrast-38-can":
        # Request to depart before the usual endpoint; permission remains unanswered.
        person(105,249);person(531,249);box(474,261,123,55,PALE)
        box(164,50,295,168,'white',BLUE);line([(182,218),(139,238),(215,218)],BLUE,3)
        box(190,69,67,100,PALE);circle(244,123,3,BLUE,BLUE)
        arrow(264,118,298,118)
        circle(333,112,21,'white',BLUE);d.arc((322,96,344,119),180,480,fill=BLUE,width=3);line([(333,117),(333,123)],BLUE,3);circle(333,132,2,BLUE,BLUE)
        # Blue exit point comes before the neutral normal end marker.
        line([(192,190),(432,190)],GRAY,4);circle(300,190,7,BLUE,BLUE);circle(422,190,7,'white',GRAY)
        line([(300,177),(300,163)],BLUE,3);arrow(300,163,277,150)
        line([(40,316),(606,316)],GRAY,3)
    elif id=="core65-could-01":
        # Request to another person for assistance; table has not moved yet.
        person(125,243);person(520,243)
        box(222,220,196,23,PALE);line([(240,243),(240,310)],INK,5);line([(400,243),(400,310)],INK,5)
        line([(151,244),(197,228),(222,228)],INK,4)
        box(180,63,275,116,'white',BLUE);line([(196,179),(151,202),(225,179)],BLUE,3)
        line([(218,142),(414,142)],INK,5);line([(238,142),(238,162)],INK,3);line([(394,142),(394,162)],INK,3)
        arrow(280,117,347,117);d.arc((380,79,410,109),180,480,fill=BLUE,width=3);line([(395,107),(395,115)],BLUE,3);circle(395,124,3,BLUE,BLUE)
        line([(43,310),(595,310)],GRAY,3)
    elif id=="core65-contrast-40-will":
        # Speaker volunteers; the promised carrying action is not yet performed.
        person(111,238);person(507,238)
        for x in (429,552):box(x,230,38,58,PALE);line([(x+10,230),(x+10,220),(x+27,220),(x+27,230)],INK,3)
        box(171,51,275,139,'white',BLUE);line([(191,190),(141,215),(227,190)],BLUE,3)
        for x in (236,374):
            circle(x,92,12);line([(x,104),(x,143),(x-13,168)],INK,3);line([(x,143),(x+13,168)],INK,3)
        for x in (252,336):box(x,124,24,33,PALE);line([(x+6,124),(x+6,118),(x+18,118),(x+18,124)],INK,2)
        line([(236,116),(252,126)],INK,3);line([(374,116),(360,126)],INK,3);line([(47,305),(593,305)],GRAY,3)
    elif id=="core65-contrast-41-would":
        # Current small display vs contemplated larger display, not a completed purchase.
        person(93,244);box(139,157,112,92,PALE);box(151,168,88,68,'white',GRAY)
        for y in (181,191,201,211,221):line([(161,y),(229,y)],GRAY,2)
        line([(195,249),(195,267)],INK,4);line([(164,267),(226,267)],INK,4)
        box(310,55,279,262,'white',BLUE);circle(290,183,8,'white',BLUE);circle(275,195,4,'white',BLUE)
        box(332,90,235,155,PALE);box(344,102,211,131,'white',GRAY)
        for y in (124,147,170,193,216):line([(365,y),(534,y)],INK,4)
        line([(449,245),(449,273)],INK,5);line([(414,273),(484,273)],INK,5)
        line([(30,311),(282,311)],GRAY,3)
    elif id=="core65-should-01":
        # Advice to verify address before departure; no actual check asserted.
        person(108,244);person(522,244)
        box(173,62,285,158,'white',BLUE);line([(193,220),(141,230),(231,220)],BLUE,3)
        box(195,91,100,93,PALE);line([(208,102),(281,173)],GRAY,3);line([(281,102),(208,173)],GRAY,3)
        circle(245,130,12,'white',BLUE);d.polygon([(235,138),(255,138),(245,156)],fill=BLUE)
        box(332,104,91,68,'white',INK);line([(347,120),(406,120)],GRAY,3);line([(347,140),(399,140)],GRAY,3)
        line([(307,122),(322,122)],BLUE,3);line([(307,151),(322,151)],BLUE,3)
        box(542,254,36,55,PALE);line([(551,254),(551,245),(568,245),(568,254)],INK,3)
        line([(40,311),(607,311)],GRAY,3)
    elif id=="core65-must-01":
        # Imminent departure constrains action; train has not been missed.
        person(85,232);person(185,232);box(105,255,32,44,PALE);box(205,255,32,44,PALE)
        circle(320,113,56,'white',INK);circle(320,113,4,BLUE,BLUE)
        d.arc((273,66,367,160),270,330,fill='#B54C3D',width=6);line([(320,54),(320,48)],'#B54C3D',4);line([(359,68),(368,58)],'#B54C3D',4)
        arrow(238,253,408,253)
        box(425,142,167,116,PALE);box(440,160,61,48,'white',INK);box(516,160,61,48,'white',INK)
        circle(454,243,8,BLUE,BLUE);circle(562,243,8,BLUE,BLUE)
        line([(443,258),(431,295)],INK,4);line([(573,258),(585,295)],INK,4);line([(429,280),(587,280)],GRAY,3);line([(425,295),(590,295)],GRAY,3)
        line([(32,299),(610,299)],GRAY,3)
    elif id=="core65-contrast-44-just":
        # Only one copy is selected; remaining copies are unneeded.
        for x,y in ((52,123),(66,108),(80,93)):
            box(x,y,129,166,'white',GRAY)
            for z in (y+34,y+61,y+88):line([(x+18,z),(x+110,z)],GRAY,3)
        arrow(223,188,326,188)
        box(342,90,150,200,PALE,BLUE)
        for y in (123,152,181,210,239):line([(361,y),(473,y)],GRAY,3)
        circle(548,190,28,'white',BLUE);line([(534,191),(545,203),(563,176)],BLUE,5)
    elif id=="core65-still-01":
        # Earlier sent message, then two checks of an empty incoming tray.
        box(55,53,82,49,PALE);line([(58,57),(96,79),(134,57)],BLUE,3);arrow(145,78,215,78)
        for x in (49,383):
            box(x,135,208,142,PALE);box(x+13,147,182,117,'white',GRAY)
            # Empty inbox: open tray, no envelope or unread item inside.
            d.polygon([(x+45,187),(x+65,161),(x+143,161),(x+163,187),(x+163,236),(x+45,236)],fill='white',outline=INK)
            line([(x+45,187),(x+85,187),(x+91,199),(x+117,199),(x+123,187),(x+163,187)],INK,4)
            line([(x+63,222),(x+145,222)],GRAY,3)
        circle(320,112,36,'white',INK);line([(320,112),(320,86)],INK,3);line([(320,112),(341,124)],BLUE,4)
        arrow(269,207,369,207);line([(153,309),(487,309)],BLUE,4);circle(153,309,5,BLUE,BLUE);circle(487,309,5,BLUE,BLUE)
    elif id=="core65-contrast-46-even":
        # Both weather possibilities lead to the same intended run.
        box(38,53,564,294,'white',BLUE);line([(320,64),(320,335)],GRAY,3)
        for x in (170,470):
            circle(x,166,20);line([(x,187),(x-15,232),(x-55,291)]);line([(x-15,232),(x+31,255),(x+52,287)])
            line([(x-5,199),(x+28,211),(x+49,187)]);line([(x-5,199),(x-39,205),(x-53,185)])
            line([(x-95,300),(x+95,300)],GRAY,3);arrow(x+62,243,x+110,243)
        circle(170,103,23,'#FFF3C6','#C18B25');line([(170,70),(170,63)],'#C18B25',3);line([(137,103),(130,103)],'#C18B25',3);line([(203,103),(210,103)],'#C18B25',3)
        d.ellipse((431,80,478,114),fill=PALE,outline=INK,width=3);d.ellipse((464,74,508,114),fill=PALE,outline=INK,width=3)
        for x in (440,465,490,515):line([(x,120),(x-8,140)],BLUE,3)
    elif id=="hold-01":
        # Joined hands are the semantic focus; not an object transfer.
        for x in range(65,590,82):
            d.rectangle((x,310,x+45,334),fill=PALE,outline=GRAY,width=2)
        circle(219,116,24);line([(219,141),(219,219),(190,285)]);line([(219,219),(252,283)])
        circle(374,168,18);line([(374,188),(374,238),(351,286)]);line([(374,238),(402,286)])
        line([(219,154),(268,191),(298,203)],INK,5);line([(374,197),(339,213),(298,203)],INK,5)
        circle(298,203,8,BLUE,BLUE)
        line([(219,155),(185,190)],INK,4);line([(374,198),(402,218)],INK,4)
    elif id=="hold-02":
        # Visible contained water; the bottle remains upright.
        box(228,86,184,246,'white',INK);box(277,52,86,38,PALE,INK)
        d.rounded_rectangle((238,164,402,322),radius=7,fill=PALE)
        line([(238,164),(278,160),(320,168),(362,160),(402,164)],BLUE,4)
        line([(228,99),(228,320)],INK,4);line([(412,99),(412,320)],INK,4)
        line([(450,310),(490,285),(530,305),(585,272)],GRAY,3)
        d.arc((485,237,550,298),185,355,fill=GRAY,width=3)
    elif id=="hold-03":
        # A meeting in progress; no outcome or agreement implied.
        d.ellipse((115,193,525,310),fill=PALE,outline=INK,width=4)
        for x,y in ((146,158),(320,102),(494,158)):
            circle(x,y,23);line([(x,y+24),(x,y+62)],INK,5)
        line([(146,183),(203,220)],INK,4);line([(494,183),(438,220)],INK,4)
        line([(320,127),(351,165),(383,145)],INK,4)
        bubble(213,38,80);bubble(370,56,80)
        box(281,233,78,38,'white',GRAY)
    elif id=="keep-01":
        # Retain a receipt inside a drawer; no return transaction.
        def receipt(x,y):
            pts=[(x,y),(x+80,y),(x+80,y+98),(x+60,y+90),(x+40,y+98),(x+20,y+90),(x,y+98),(x,y)]
            d.polygon(pts,fill='white',outline=INK,width=4)
            for z in (20,38,56):line([(x+13,y+z),(x+67,y+z)],GRAY,3)
        receipt(87,135);arrow(190,183,301,183)
        box(336,119,229,168,PALE);box(352,135,197,136,'white',GRAY)
        receipt(407,147);line([(352,271),(549,271)],INK,4)
        box(416,281,70,16,'white',INK)
    elif id=="keep-02":
        # Same walker in rain at successive positions, not arrival.
        for x in (138,361):
            circle(x,136,21);line([(x,158),(x-15,207),(x-42,267)])
            line([(x-15,207),(x+25,232),(x+43,267)])
            line([(x-6,171),(x+35,195)],INK,4)
            box(x-43,163,26,50,PALE,INK)
        for x in range(55,590,52):line([(x,59),(x-13,90)],GRAY,3)
        arrow(207,248,284,248);arrow(418,248,474,248)
        box(504,119,88,125,'white',GRAY);line([(510,151),(585,151)],GRAY,3)
        box(530,174,33,70,PALE,GRAY)
        line([(45,282),(598,282)],GRAY,3)
    elif id=="keep-03":
        # Closed door continuously separates outside noise from sleeping child.
        box(235,70,124,262,PALE,INK);box(249,84,96,248,'white',INK)
        circle(326,214,6,BLUE,BLUE)
        for y in (127,185,243):line([(79,y-11),(105,y+4),(92,y+15),(137,y+25)],BLUE,4)
        box(397,231,191,56,PALE,INK);line([(408,287),(408,310)],INK,4);line([(577,287),(577,310)],INK,4)
        circle(430,223,21);box(450,207,121,47,PALE,INK);d.arc((420,218,431,226),0,180,fill=INK,width=2)
        line([(391,192),(391,287)],INK,4)
    else:
        return False
    path.parent.mkdir(parents=True,exist_ok=True); im.save(path,format='PNG',compress_level=9)
    return True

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
    # Only free audio commits can be replayed. A paid image reservation must
    # never be silently replayed or retried after an uncertain remote write.
    replayable=message.startswith("audio: add verified ") and all(
        x.parent==OUT/"audio" and x.suffix in {".mp3",".json"} for x in paths)
    push_resource_commit(replayable=replayable)

def push_resource_commit(replayable=False,attempts=3):
    def git(*args,check=True):
        return subprocess.run(["git",*args],cwd=ROOT,check=check)
    def rev(ref):
        return subprocess.check_output(["git","rev-parse",ref],cwd=ROOT,text=True).strip()
    for i in range(attempts if replayable else 1):
        result=git("push","origin","HEAD:main",check=False)
        if result.returncode==0: return
        if not replayable: result.check_returncode()
        parent=rev("HEAD^")
        git("fetch","--no-tags","origin","main")
        remote=rev("FETCH_HEAD")
        if remote==rev("HEAD"): return # push succeeded despite a lost acknowledgement
        if remote==parent or i+1>=attempts: result.check_returncode()
        # Replay precisely the one local resource commit on the fetched tip.
        # Do not auto-resolve content conflicts and never force push.
        replay=git("rebase","--onto",remote,parent,check=False)
        if replay.returncode:
            git("rebase","--abort",check=False)
            replay.check_returncode()

def image_production_order(d, ready_ids, reviewable_ids, eligible_ids):
    """One fresh scene per uncovered core word first; then additional senses."""
    core=[x["word"] for x in d["index"]]
    known={a["word"] for a in d["assets"] if a["id"] in ready_ids or a["id"] in reviewable_ids}
    pool=[a for a in d["assets"] if a["id"] in eligible_ids]
    first=[]
    for word in core:
        if word in known: continue
        choices=[a for a in pool if a["word"]==word]
        if choices:
            # Shorter complete examples are a deterministic entry point, not an approval.
            first.append(min(choices,key=lambda a:(len(a["sentence"].split()),a["id"])))
    used={a["id"] for a in first}
    rank={word:i for i,word in enumerate(core)}
    return first+sorted((a for a in pool if a["id"] not in used),key=lambda a:(rank.get(a["word"],len(core)),len(a["sentence"].split()),a["id"]))

def approval_records(d, root=None):
    """Merge individual and batch approvals; reject conflicts instead of overriding."""
    root=C if root is None else root
    known={a["id"]:a for a in d["assets"]}
    records={}
    def add(ap,origin):
        if not isinstance(ap,dict): raise ValueError("invalid approval record "+origin)
        id=ap.get("id")
        if not safeid(id) or id not in known or known[id].get("cue_image"):
            raise ValueError("invalid approval target "+str(id))
        if id in records: raise ValueError("duplicate approval "+id)
        if ap.get("approved") is not True or ap.get("image_key")!=image_key(known[id]):
            raise ValueError("invalid approval identity "+id)
        if not isinstance(ap.get("sha256"),str) or not re.fullmatch(r"[0-9a-f]{64}",ap["sha256"]):
            raise ValueError("invalid approval digest "+id)
        if ap.get("source") not in ("candidate","import"): raise ValueError("invalid approval source "+id)
        records[id]=ap
    for f in sorted((root/"approvals").glob("*.json")):
        ap=read(f)
        if not isinstance(ap,dict) or ap.get("id")!=f.stem: raise ValueError("approval filename mismatch "+f.name)
        add(ap,f.name)
    for f in sorted((root/"approval-batches").glob("*.json")):
        batch=read(f)
        if not isinstance(batch,dict) or batch.get("schema")!=1 or not isinstance(batch.get("approvals"),list) or not batch["approvals"]:
            raise ValueError("invalid approval batch "+f.name)
        for ap in batch["approvals"]: add(ap,f.name)
    return records

def build(dest):
    d=library()
    approvals=approval_records(d)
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
        candidate=folder/(ik+".png"); candidate_url=None; candidate_sha=None
        if candidate.exists() and st.get("status")=="candidate" and st.get("image_sha256")==sha(candidate.read_bytes()):
            image_bytes(candidate);rel="media/candidates/"+ik+".png";(dest/"media/candidates").mkdir(exist_ok=True);shutil.copyfile(candidate,dest/rel);candidate_url=rel;candidate_sha=st["image_sha256"]
        # Free locally authored diagram is an alternative candidate, never an approval.
        diagram=None
        if not a.get("cue_image") and DIAGRAM_KEYS.get(id)==ik:
            rel="media/candidates/"+ik+"-diagram.png"
            diagram=dest/rel
            if not render_diagram(id,ik,diagram): raise ValueError("diagram identity mismatch")
            image_bytes(diagram)
            if not candidate_url:
                candidate=diagram;candidate_url=rel;candidate_sha=sha(diagram.read_bytes())
        if id in approvals:
            # Approval binds the specific content ID, semantic prompt and exact bytes.
            ap=approvals[id]
            if ap.get("id")!=id or ap.get("image_key")!=ik or ap.get("approved") is not True: raise ValueError("invalid approval: "+id)
            if ap.get("source")=="candidate":
                if diagram is not None and ap.get("sha256")==sha(diagram.read_bytes()): src=diagram
                elif candidate_url: src=candidate
                else: raise ValueError("missing candidate "+id)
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
            image_pending.append({"id":id,"filename":id+".png","image_key":ik,"prompt":image_prompt(a),"sentence":a["sentence"],"status":"candidate" if candidate_url else st.get("status","missing"),"candidate":candidate_url,"sha256":candidate_sha,"paid_status":st.get("status")})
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
        playable={role:any(id+"|"+role+"|"+v in audio for v in VOICES) for role in ROLES}
        rows.append({"id":id,"word":a["word"],"sentence":a["sentence"],"image":bool(a.get("cue_image")),"audio":have,"playable":playable})
    # Reviewable diagrams (including free alternatives) do not need another generation request.
    ready_ids={r["id"] for r in rows if r["image"]}
    reviewable_ids={t["id"] for t in image_pending if t["candidate"]}
    eligible_ids={t["id"] for t in image_pending if t["status"]=="missing"}
    missing_order=image_production_order(d,ready_ids,reviewable_ids,eligible_ids)
    rank={a["id"]:i for i,a in enumerate(missing_order)}
    image_pending.sort(key=lambda t:rank.get(t["id"],len(rank)))
    # Story audio is separate from the 163-scene resource metrics.
    story_audio={}
    passages=story_passages()
    for word,passage in passages.items():
        for v in VOICES:
            key=audio_key(passage,v);p=OUT/"audio"/(key+".mp3")
            if checked_audio(p,p.with_suffix(".json"),key):
                rel="media/audio/"+key+".mp3";(dest/"media/audio").mkdir(exist_ok=True)
                if key not in seen_audio: shutil.copyfile(p,dest/rel);seen_audio.add(key)
                story_audio[word+"|"+v]=rel
    (dest/"story-audio-index.js").write_text("window.WW_STORY_AUDIO="+json.dumps(story_audio,separators=(",",":"))+";\n",encoding="utf-8")
    story_rows=[{"word":word,"audio":{v:word+"|"+v in story_audio for v in VOICES}} for word in passages]
    story_status={"passages":len(passages),"playable":sum(any(r["audio"].values()) for r in story_rows),"audio_ready":len(story_audio),"audio_capacity":len(passages)*len(VOICES),"rows":story_rows}
    # Data is a separate versioned artifact, not duplicated inside the workspace source.
    (dest/"library.js").write_text("const WW4_DATA="+json.dumps(d,ensure_ascii=True,separators=(",",":"))+";\n",encoding="utf-8")
    (dest/"audio-index.js").write_text("window.WW_AUDIO="+json.dumps(audio,separators=(",",":"))+";\n",encoding="utf-8")
    readiness={"listen":sum(r["playable"]["sentence"] for r in rows),"all_roles":sum(all(r["playable"].values()) for r in rows),"illustrated_all_roles":sum(r["image"] and all(r["playable"].values()) for r in rows)}
    write(dest/"resource-index.json",{"schema":1,"courses":len(rows),"images_ready":sum(r["image"] for r in rows),"audio_ready":len(audio),"audio_capacity":len(rows)*3*len(VOICES),"voices":VOICES,"rows":rows,"image_tasks":image_pending,"readiness":readiness,"story_audio":story_status})
    # Fail before publishing a site with missing images or audio.
    for path in list(d["pictures"].values())+list(audio.values())+list(story_audio.values()):
        if not (dest/path).is_file(): raise ValueError("unresolved resource: "+path)
    if sum(x.stat().st_size for x in dest.rglob("*") if x.is_file())>850_000_000: raise ValueError("site exceeds safety threshold; move media to external storage")
    print("BUILD",len(rows),"courses",len(d["pictures"]),"picture files",len(audio),"audio entries")
async def generate_audio(d,voice,limit,stories_only=False):
    if voice not in VOICES or not 0<=limit<=60: raise ValueError("invalid voice/limit")
    if stories_only and (voice!=VOICES[0] or limit>len(story_passages())): raise ValueError("story bootstrap requires baseline voice and at most nine passages")
    if not limit: return
    import edge_tts
    # Reuse the pinned Edge-TTS-Studio production audio inspection implementation.
    sys.path.insert(0,str(ROOT/"_edge"/"scripts"))
    from synthesize import inspect_audio
    live=await asyncio.wait_for(edge_tts.list_voices(),timeout=30)
    if voice not in {x.get("ShortName") for x in live}: raise ValueError("voice not available")
    n=0;folder=OUT/"audio";folder.mkdir(parents=True,exist_ok=True)
    for _id,_role,t in audio_tasks(d,stories_only=stories_only):
        k=audio_key(t,voice);p=folder/(k+".mp3");m=p.with_suffix(".json")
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
    # Prefer a first scene for every uncovered core word, not more senses of get/take.
    approvals=approval_records(d)
    ready_ids={a["id"] for a in d["assets"] if a.get("cue_image") or a["id"] in approvals}
    reviewable_ids=set()
    eligible_ids=set()
    for a in d["assets"]:
        id=a["id"]
        if id in ready_ids: continue
        ik=image_key(a); j=folder/(ik+".json"); p=folder/(ik+".png")
        if DIAGRAM_KEYS.get(id)==ik:
            reviewable_ids.add(id)
            continue # Existing free diagram is already reviewable; no paid duplicate.
        if j.exists():
            st=read(j)
            if st.get("status")=="candidate" and p.is_file() and st.get("image_sha256")==sha(p.read_bytes()):
                reviewable_ids.add(id)
            continue # Never repeat any previous paid reservation.
        eligible_ids.add(id)
    for a in image_production_order(d,ready_ids,reviewable_ids,eligible_ids):
        if n>=limit: return
        if a.get("cue_image") or a["id"] in approvals: continue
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
    p=argparse.ArgumentParser();p.add_argument("mode",choices=["build","audio","images"]);p.add_argument("--voice",default=VOICES[0]);p.add_argument("--limit",type=int,default=0);p.add_argument("--dest",default="dist");p.add_argument("--stories-only",action="store_true");a=p.parse_args()
    if a.stories_only and a.mode!="audio": p.error("--stories-only is for audio only")
    if a.mode=="build":
        dest=(ROOT/a.dest).resolve()
        if dest!=ROOT/"dist": raise ValueError("build only writes dist")
        build(dest)
    elif a.mode=="audio": asyncio.run(generate_audio(library(),a.voice,a.limit,stories_only=a.stories_only))
    else: generate_images(library(),a.limit)
if __name__=="__main__": main()
