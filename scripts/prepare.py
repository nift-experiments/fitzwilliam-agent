#!/usr/bin/env python3
"""Agent-maintained Fitzwilliam migration: compact contexts, one generic template, array search records."""
from __future__ import annotations
import argparse, html, json, os, re, shutil, time
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; DATA=Path(os.environ.get("FITZ_DATA_DIR",ROOT/".data")); RAW=DATA/"raw-data"/"json"
GEN=ROOT/"generated"; CTX=GEN/"data/routes"; SEARCH=GEN/"search"; CONTENT=ROOT/"content"; INV=ROOT/"investigation"
FAMILIES=["objects","agents","exhibitions","publications","terminology","images","iiif"]
NOTICE="Unofficial Nift Labs migration experiment. Not affiliated with or endorsed by the Fitzwilliam Museum. Metadata: Fitzwilliam Museum public dataset (CC0); no image binaries redistributed."
TAG_RE=re.compile(r"</?(?:p|br|div|span|a|b|i|em|strong|ul|ol|li|h[1-6]|img|sub|sup|table|tr|td|th|blockquote|small|big|font|hr|style|script)(?:\s[^>]*)?/?>", re.I); WS_RE=re.compile(r"\s+")
def dget(x,k):
    if not isinstance(x,dict): return {}
    v=x.get(k,{})
    return v if isinstance(v,dict) else {}
def clean(v):
    if v is None: return ""
    if isinstance(v,list): return "; ".join(x for x in (clean(y) for y in v) if x)
    if isinstance(v,dict):
        for k in ("value","summary_title","name","title","text","location"):
            if k in v: return clean(v[k])
        return ""
    return WS_RE.sub(" ",html.unescape(TAG_RE.sub(" ",str(v)))).strip()
def first(v): return v[0] if isinstance(v,list) and v else v
def vals(v): return [] if v is None else (v if isinstance(v,list) else [v])
def find_values(obj,keys):
    out=[]
    def walk(x):
        if isinstance(x,dict):
            for k,v in x.items():
                if k in keys and v not in (None,"",[],{}): out.append(v)
                walk(v)
        elif isinstance(x,list):
            for v in x: walk(v)
    walk(obj); return out
def write_json(p,d):
    p.parent.mkdir(parents=True,exist_ok=True); raw=json.dumps(d,ensure_ascii=False,separators=(',',':')).encode()
    if p.exists() and p.read_bytes()==raw: return
    t=p.with_name(f".tmp_{os.getpid()}"); t.write_bytes(raw); t.replace(p)
def write_text(p,s):
    p.parent.mkdir(parents=True,exist_ok=True); raw=s.encode()
    if p.exists() and p.read_bytes()==raw: return
    t=p.with_name(f".tmp_{os.getpid()}"); t.write_bytes(raw); t.replace(p)
def load(p): return json.loads(p.read_text(encoding='utf-8')).get('data',{})
def refs(obj,kind):
    out=[]; seen=set(); markers=(f"/{kind}/",f"/id/{kind}/",f"/{kind}s/",f"/api/v1/{kind}s/",f"/terminology/{kind}-")
    def walk(x):
        if isinstance(x,dict):
            uris=[clean(v) for k in ("apiURI","URI","uri","location") for v in vals(x.get(k))]
            if any(m in u for u in uris for m in markers):
                rid=""
                for k in ("id","term","agent","exhibition","publication","media","object"):
                    if x.get(k): rid=clean(first(x[k])); break
                if not rid:
                    for u in uris:
                        m=re.search(rf"/{kind}/([^/?#]+)",u)
                        if m: rid=m.group(1); break
                title=clean(x.get("summary_title") or x.get("name") or x.get("title"))
                if rid and (rid,title) not in seen: seen.add((rid,title)); out.append({"id":rid,"title":title or rid,"role":clean(x.get("role")) if x.get("role") else ""})
            for v in x.values(): walk(v)
        elif isinstance(x,list):
            for v in x: walk(v)
    walk(obj); return out
def add(routes,tracked,name,title,template,family,url,ctx,search_line=None,srch=None):
    write_json(CTX/(name+".json"),ctx); write_text(CONTENT/(name+".html"),"")
    routes.append({"name":name,"url":url,"family":family,"template":template,"source_id":ctx.get("i")})
    tracked.append({"name":name,"title":title,"template":template})
    if search_line is not None and srch:
        p=SEARCH/f"{srch}.jsonl"; p.parent.mkdir(parents=True,exist_ok=True)
        with p.open('a',encoding='utf-8') as f: f.write(json.dumps(search_line,ensure_ascii=False,separators=(',',':'))+'\n')
def obj(d,pri):
    title=clean(first(find_values(d,{"title"})) or d.get("summary_title")) or f"Object {pri}"
    access=""
    for ident in vals(d.get("identifier")):
        if isinstance(ident,dict):
            if ident.get("accession_number"): access=clean(first(ident["accession_number"])); break
            if "accession" in clean(ident.get("type")).lower() and ident.get("value"): access=clean(ident.get("value")); break
    dept=clean(first(d.get("department") or [])) if d.get("department") else ""
    if not dept and d.get("department"): dept=clean(d.get("department"))
    otype=""
    for x in vals(d.get("summary") or d.get("name")):
        if isinstance(x,dict) and x.get("summary_title"): otype=clean(first(x["summary_title"])); break
    makers=[m for m in refs(dget(dget(dget(d,"lifecycle"),"creation"),"maker"),"agent")]
    maker_display=", ".join(m["title"] for m in makers if m["title"])[:500]
    date=""
    for x in vals(dget(dget(dget(d,"lifecycle"),"creation"),"date")):
        if isinstance(x,dict): date=clean(x.get("value") or x.get("earliest") or x.get("latest"))
        if date: break
    if not date:
        for x in find_values(d,{"date"}):
            date=clean(x)
            if date: break
    desc=[clean(x.get("value") if isinstance(x,dict) else x) for x in vals(d.get("description"))]; desc=[x for x in desc if x]
    notes=[f"{clean(x.get('type'))}: {clean(x.get('value'))}" for x in vals(d.get("note")) if isinstance(x,dict)]
    materials=[]; techniques=[]; measurements=[]; comps=[]
    for comp in vals(d.get("component")):
        if isinstance(comp,dict):
            mats=[clean(m.get("summary_title")) for m in vals(comp.get("materials")) if isinstance(m,dict)]
            if comp.get("name") or mats: comps.append(clean(comp.get("name"))+": "+", ".join(mats))
            materials += [m for m in mats if m]
    for x in vals(d.get("techniques")):
        if isinstance(x,dict) and x.get("summary_title"): techniques.append(clean(x["summary_title"]))
    mr=d.get("measurements"); dims=[]
    if isinstance(mr,dict): dims=vals(mr.get("dimensions"))
    elif isinstance(mr,list):
        for x in mr:
            if isinstance(x,dict) and x.get("dimensions"): dims+=vals(x.get("dimensions"))
            elif isinstance(x,dict): dims.append(x)
    for dim in dims:
        if isinstance(dim,dict): measurements.append(f"{clean(dim.get('dimension') or dim.get('type'))}: {clean(dim.get('value'))} {clean(dim.get('units'))}".strip())
    x=[("Accession number",access),("Object type",otype),("Department",dept),("Date",date),("Makers",maker_display),("Materials",", ".join(materials)),("Techniques",", ".join(techniques)),("Components","; ".join(comps)),("Measurements","; ".join(measurements)),("Image assets referenced",str(len(vals(d.get("multimedia"))))),("Source record",clean(first(d.get("URI"))))]
    ctx={"f":"object","i":str(pri),"t":title,"u":f"/id/object/{pri}","m":(desc[0][:240] if desc else f"Fitzwilliam Museum object {access or pri}: {title}"),"desc":desc,"notes":notes,"x":[[a,b] for a,b in x if b],"notice":NOTICE,"lic":"Metadata CC0; image binaries not redistributed."}
    return ctx,[title,f"/id/object/{pri}",str(pri),access,dept]
def agent(d,id):
    title=clean(d.get("summary_title") or first(find_values(d,{"name"})) or d.get("name")) or id
    names=[clean(x.get("value")) for x in vals(d.get("name")) if isinstance(x,dict) and x.get("value")]
    desc=[clean(x.get("value") if isinstance(x,dict) else x) for x in vals(d.get("description") or d.get("biography"))]; desc=[x for x in desc if x]
    ctx={"f":"agent","i":id,"t":title,"u":f"/id/agent/{id}","m":(desc[0][:240] if desc else f"Fitzwilliam Museum agent record: {title}"),"desc":desc,"notes":[],"x":[[a,b] for a,b in [("Names","; ".join(names)),("Identifier",id),("Source record",clean(first(d.get("URI"))))] if b],"notice":NOTICE,"lic":"Metadata CC0."}
    return ctx,[title,f"/id/agent/{id}",id,"",""]
def exhibition(d,id):
    title=clean(d.get("summary_title") or first(find_values(d,{"title"}))) or id
    venues=[]
    for v in vals(d.get("venues")):
        if isinstance(v,dict):
            dates=[]
            for dd in vals(dget(v,"dates").get("date")):
                if isinstance(dd,dict): dates.append(clean(dd.get("from",{}).get("value") or dd.get("earliest") or dd.get("value")))
            venues.append(clean(v.get("summary_title"))+(" ("+", ".join(x for x in dates if x)+")" if any(dates) else ""))
    desc=[clean(x.get("value") if isinstance(x,dict) else x) for x in vals(d.get("description"))]; desc=[x for x in desc if x]
    ctx={"f":"exhibition","i":id,"t":title,"u":f"/id/exhibition/{id}","m":(desc[0][:240] if desc else f"Fitzwilliam Museum exhibition: {title}"),"desc":desc,"notes":[],"x":[[a,b] for a,b in [("Venues","; ".join(venues)),("Identifier",id),("Source record",clean(first(d.get("URI"))))] if b],"notice":NOTICE,"lic":"Metadata CC0."}
    return ctx,[title,f"/id/exhibition/{id}",id,"",""]
def publication(d,id):
    title=clean(d.get("summary_title") or first(find_values(d,{"title"}))) or id
    dates=[]; places=[]
    for p in vals(dget(dget(d,"lifecycle"),"publication")):
        if isinstance(p,dict):
            for dd in vals(p.get("date")):
                if isinstance(dd,dict): dates.append(clean(dd.get("value") or dd.get("earliest") or dd.get("latest")))
            for pl in vals(p.get("place")):
                if isinstance(pl,dict): places.append(clean(pl.get("summary_title") or pl.get("name")))
    desc=[clean(x.get("value") if isinstance(x,dict) else x) for x in vals(d.get("description"))]; desc=[x for x in desc if x]
    ctx={"f":"publication","i":id,"t":title,"u":f"/id/publication/{id}","m":(desc[0][:240] if desc else f"Fitzwilliam Museum publication: {title}"),"desc":desc,"notes":[],"x":[[a,b] for a,b in [("Dates",", ".join(x for x in dates if x)),("Places",", ".join(x for x in places if x)),("Identifier",id),("Source record",clean(first(d.get("URI"))))] if b],"notice":NOTICE,"lic":"Metadata CC0."}
    return ctx,[title,f"/id/publication/{id}",id,"",""]
def terminology(d,id):
    title=clean(d.get("summary_title") or first(find_values(d,{"name"}))) or id
    desc=[clean(x.get("value") if isinstance(x,dict) else x) for x in vals(d.get("description") or d.get("note"))]; desc=[x for x in desc if x]
    related=[]
    for k in ("parent","equivalent","related"):
        for x in vals(d.get(k)):
            if isinstance(x,dict) and (x.get("summary_title") or x.get("name")): related.append(clean(x.get("summary_title") or x.get("name")))
    ctx={"f":"terminology","i":id,"t":title,"u":f"/id/terminology/{id}","m":(desc[0][:240] if desc else f"Fitzwilliam Museum terminology record: {title}"),"desc":desc,"notes":[],"x":[[a,b] for a,b in [("Related terms","; ".join(related)),("Identifier",id),("Source record",clean(first(d.get("URI"))))] if b],"notice":NOTICE,"lic":"Metadata CC0."}
    return ctx,[title,f"/id/terminology/{id}",id,"",""]
def image(d,id):
    obj=d.get("objects") if isinstance(d.get("objects"),dict) else {}
    title=clean(obj.get("summary_title") or first(find_values(d,{"summary_title"}))) or id
    obj_id=clean(first(obj.get("id"))) if obj else ""
    imgs=d.get("images") if isinstance(d.get("images"),dict) else {}; meta=[]
    for k in ("preview","original","large"):
        v=imgs.get(k)
        if isinstance(v,dict):
            dims={clean(dd.get("dimension")):clean(dd.get("value")) for dd in vals(dget(v,"measurements").get("dimensions")) if isinstance(dd,dict)}
            meta.append(f"{k}: {clean(first(v.get('format')))} {dims.get('width','?')}x{dims.get('height','?')}")
    ctx={"f":"image","i":id,"t":title,"u":f"/id/image/{id}","m":f"Fitzwilliam Museum image metadata record {id} for {title}. Image binary not redistributed.","desc":[],"notes":[],"x":[[a,b] for a,b in [("Related object identifier",obj_id),("Image metadata","; ".join(meta)),("Source record",clean(first(d.get("uri"))))] if b],"notice":NOTICE,"lic":"Image metadata CC0; image binaries are not redistributed; remote images are not requested."}
    return ctx,[title,f"/id/image/{id}",id,"",""]
def iiif(d,id):
    obj=d.get("objects") if isinstance(d.get("objects"),dict) else {}
    title=clean(obj.get("summary_title") or first(find_values(d,{"summary_title"}))) or id
    obj_id=clean(first(obj.get("id"))) if obj else ""
    ctx={"f":"iiif","i":id,"t":title,"u":f"/id/image/iiif/{id}","m":f"Fitzwilliam Museum IIIF metadata record {id} for {title}. No image binary or remote viewer embedded.","desc":[],"notes":[],"x":[[a,b] for a,b in [("Related object identifier",obj_id),("Manifest reference",clean(first(d.get("manifestURI")))),("Metadata reference",clean(first(d.get("iiifMetadata")))),("Source record",clean(first(d.get("apiURI"))))] if b],"notice":NOTICE,"lic":"IIIF metadata CC0; image binaries not redistributed; manifest links informational only."}
    return ctx,[title,f"/id/image/iiif/{id}",id,"",""]
def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--force',action='store_true'); ap.add_argument('--families',nargs='*',default=FAMILIES); ap.add_argument('--limit-per-family',type=int,default=0); ap.add_argument('--limit-objects',type=int,default=0); a=ap.parse_args()
    t0=time.perf_counter(); GEN.mkdir(exist_ok=True)
    if a.force:
        for p in (GEN,CONTENT):
            if p.exists(): shutil.rmtree(p)
    CTX.mkdir(parents=True,exist_ok=True); SEARCH.mkdir(parents=True,exist_ok=True); CONTENT.mkdir(parents=True,exist_ok=True)
    routes=[]; tracked=[]; counts=Counter(); departments=Counter()
    funcs={'objects':obj,'agents':agent,'exhibitions':exhibition,'publications':publication,'terminology':terminology,'images':image,'iiif':iiif}
    for fam in a.families:
        d=RAW/f"{fam}-json"
        if not d.exists(): continue
        files=sorted(d.glob('*.json')); lim=a.limit_objects if fam=='objects' and a.limit_objects else (a.limit_per_family or 0)
        if lim: files=files[:lim]
        for p in files:
            try: data=load(p)
            except Exception: continue
            stem=p.stem; rid=stem.replace('object-','') if fam=='objects' else stem
            ctx,srch=funcs[fam](data,rid)
            if fam=='objects':
                dept=next((b for a_,b in ctx['x'] if a_=='Department'),'')
                if dept: departments[dept]+=1
            name={'objects':f'id/object/{rid}','agents':f'id/agent/{rid}','exhibitions':f'id/exhibition/{rid}','publications':f'id/publication/{rid}','terminology':f'id/terminology/{rid}','images':f'id/image/{rid}','iiif':f'id/image/iiif/{rid}'}[fam]
            sf={'objects':'objects','agents':'agents','exhibitions':'exhibitions','publications':'publications','terminology':'terminology'}.get(fam)
            add(routes,tracked,name,ctx['t'],'templates/page.html',fam,ctx['u'],ctx,srch if sf else None,sf); counts[fam]+=1
    total=len(routes); dept_list=[{"name":d,"url":f"/id/departments/{i}"} for i,d in enumerate(sorted(departments),1)]
    pages=[("index","Fitzwilliam Museum collection explorer","templates/index.html","/",None),("search","Search the collection","templates/search.html","/search",None),("api","Data and attribution notes","templates/api.html","/api",None),("id/agent/index","Agents","templates/listing.html","/id/agent/","/search-data/agents.json"),("id/exhibition/index","Exhibitions","templates/listing.html","/id/exhibition/","/search-data/exhibitions.json"),("id/publication/index","Publications","templates/listing.html","/id/publication/","/search-data/publications.json"),("id/terminology/index","Terminology","templates/listing.html","/id/terminology/","/search-data/terminology.json"),("id/places/index","Places","templates/scope.html","/id/places/",None),("id/periods/index","Periods","templates/scope.html","/id/periods/",None),("id/departments","Departments","templates/departments.html","/id/departments",None)]
    for name,title,template,url,sf in pages:
        ctx={"f":"index","name":name,"u":url,"t":title,"m":f"Fitzwilliam Museum collection explorer — {title}","counts":dict(counts),"department_count":len(dept_list),"departments":dept_list,"total":total,"search_file":sf,"notice":NOTICE}
        for k,v in counts.items(): ctx["c_"+k]=v
        add(routes,tracked,name,title,template,"index",url,ctx)
    for i,dept in enumerate(dept_list,1):
        name=f"id/departments/{i}"; ctx={"f":"department","name":name,"u":f"/{name}","t":dept["name"],"m":f"Fitzwilliam Museum collection department: {dept['name']}","dept":dept["name"],"notice":NOTICE}
        add(routes,tracked,name,dept["name"],"templates/department.html","department",ctx["u"],ctx)
    with (GEN/'routes.jsonl').open('w',encoding='utf-8') as f:
        for r in routes: f.write(json.dumps(r,ensure_ascii=False,separators=(',',':'))+'\n')
    (ROOT/'.nift').mkdir(exist_ok=True); (ROOT/'.nift/tracked.json').write_text(json.dumps({"tracked":tracked},ensure_ascii=False,separators=(',',':'))+"\n")
    INV.mkdir(exist_ok=True); (INV/'route-inventory-summary.json').write_text(json.dumps({"dataset_commit":"067324b0bf1ae73b130a47ddfbd3a314b4ba7ccc","families":dict(counts),"canonical_routes":len(routes),"departments":[x["name"] for x in dept_list],"source":"FitzwilliamMuseum/fitz-collection-raw-data CC0 metadata","representation":"compact agent contexts; one generic template; array search index"},indent=2)+"\n")
    rep={"seconds":round(time.perf_counter()-t0,3),"routes":len(routes),"families":dict(counts),"content_files":len(tracked),"search_source_bytes":sum(p.stat().st_size for p in SEARCH.glob('*.jsonl'))}; (GEN/'prepare-report.json').write_text(json.dumps(rep,indent=2)+"\n"); print(json.dumps(rep,indent=2))
if __name__=='__main__': main()
