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

def render_diagram(id, key, path):
    if DIAGRAM_KEYS.get(id)!=key: return False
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
        approval=C/"approvals"/(id+".json")
        if approval.exists():
            # Approval binds the specific content ID, semantic prompt and exact bytes.
            ap=read(approval)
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
    ready_ids={a["id"] for a in d["assets"] if a.get("cue_image") or (C/"approvals"/(a["id"]+".json")).exists()}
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
    p=argparse.ArgumentParser();p.add_argument("mode",choices=["build","audio","images"]);p.add_argument("--voice",default=VOICES[0]);p.add_argument("--limit",type=int,default=0);p.add_argument("--dest",default="dist");p.add_argument("--stories-only",action="store_true");a=p.parse_args()
    if a.stories_only and a.mode!="audio": p.error("--stories-only is for audio only")
    if a.mode=="build":
        dest=(ROOT/a.dest).resolve()
        if dest!=ROOT/"dist": raise ValueError("build only writes dist")
        build(dest)
    elif a.mode=="audio": asyncio.run(generate_audio(library(),a.voice,a.limit,stories_only=a.stories_only))
    else: generate_images(library(),a.limit)
if __name__=="__main__": main()
