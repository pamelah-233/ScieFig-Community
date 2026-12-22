# 1.3.0 PyQt6 compatibility and Figure editing
# Figure layout in physical units. Plans never mutate source panels.
from dataclasses import dataclass
from math import isfinite, ceil
from copy import deepcopy
from functools import lru_cache
import xml.etree.ElementTree as ET
import re
from core.composer_arrangement import layout_area, aspect


@lru_cache(maxsize=128)
def svg_metrics(source,modified):
    from core.composer_publication import _svg_text
    try:
        root=ET.parse(source).getroot()
        box=root.get('viewBox','').replace(',',' ').split()
        if len(box)==4:
            w,h=map(float,box[2:])
        else:
            w,h=[float(re.match(r'[0-9.]+',root.get(k,'')).group()) for k in ('width','height')]
        if not isfinite(w+h) or min(w,h)<=0:
            return None,None
        entries=_svg_text(root,1,h/w)
        return w/h,min((p[0] for p in entries),default=None)
    except (OSError,ValueError,AttributeError,ET.ParseError,RecursionError):
        return None,None



def numbers(text, total=None):
    parts = re.split(r'[+＋,，\s]+', text.strip())
    if not all(re.fullmatch(r'[1-9]\d{0,3}', s) for s in parts):
        raise ValueError('counts')
    counts = list(map(int, parts))
    if total is not None and sum(counts) != total:
        raise ValueError('counts')
    return counts


def reading(refs, column=False):
    axis, other = ('x_mm','y_mm') if column else ('y_mm','x_mm')
    bands = []
    for r in sorted(refs, key=lambda x:getattr(x,axis)):
        if not bands or getattr(r,axis)-getattr(bands[-1][0],axis)>1.5:
            bands.append([])
        bands[-1].append(r)
    return [r for band in bands for r in sorted(band,key=lambda x:getattr(x,other))]


def ordered(fig, cfg):
    refs = {r.ref_uid:r for r in fig.panel_refs if r.visible and not r.locked}
    rank = {key:i for i,key in enumerate(cfg.get('order', []))}
    return sorted(reading(refs.values()),key=lambda r:rank.get(r.ref_uid,len(rank)))


def chunks(seq, rows):
    if sum(rows)!=len(seq) or not rows or min(rows)<1:
        raise ValueError('counts')
    i=0
    for n in rows:
        yield seq[i:i+n]
        i+=n


def bounds(refs):
    x,y=min(r.x_mm for r in refs),min(r.y_mm for r in refs)
    return x,y,max(r.x_mm+r.width_mm for r in refs)-x,max(r.y_mm+r.height_mm for r in refs)-y


def intersects(a,b):
    x,y,w,h=a
    u,v,s,t=b
    return x<u+s-.001 and u<x+w-.001 and y<v+t-.001 and v<y+h-.001


def region(fig, refs, local, cfg):
    a=layout_area(fig.canvas)
    box=bounds(refs) if local else (a.x,a.y,a.width,a.height)
    obstacles=[bounds([r]) for r in fig.panel_refs if r.visible and r.locked]
    if not local and obstacles:
        if not cfg.get('protect',True):
            raise ValueError('locked')
        # Largest rectangular free area bounded by the page and locked panels.
        x,y,w,h=box
        obstacles=[r for r in obstacles if intersects(r,box)]
        xs=sorted({x,x+w}|{v for u,_,s,_ in obstacles for v in (u-1,u+s+1) if x<v<x+w})
        choices=[]
        for i,l in enumerate(xs):
            for right in xs[i+1:]:
                top=y
                for u,v,s,t in sorted(obstacles,key=lambda b:b[1]):
                    if u>=right or u+s<=l:
                        continue
                    if v-5>top:
                        choices.append((l,top,right-l,v-5-top))
                    top=max(top,v+t+5)
                if top<y+h:
                    choices.append((l,top,right-l,y+h-top))
        if not choices:
            raise ValueError('space')
        box=max(choices,key=lambda b:b[2]*b[3])
    return box,a.column_gap,a.row_gap+(5 if fig.canvas.get('label_preset','outside-top')=='outside-top' else 0)


@dataclass
class Unit:
    lines: list
    a: float
    b: float

    def place(self,x,y,h,gx,gy,out):
        w=(h-self.b)/self.a
        for line in self.lines:
            height=(w-(len(line)-1)*gx)/sum(map(aspect,line))
            left=x
            for ref in line:
                width=height*aspect(ref)
                if min(width,height)<1 or not isfinite(width+height):
                    raise ValueError('space')
                out[ref.ref_uid]=(left,y,width,height)
                left+=width+gx
            y+=height+gy
        return w


def units(refs, cfg, gx, gy):
    lookup={r.ref_uid:r for r in refs}
    groups={}
    for g in cfg.get('groups',[]):
        if set(g['ids'])<=lookup.keys():
            groups.update(dict.fromkeys(g['ids'],g))
    result=[]
    for r in refs:
        g=groups.get(r.ref_uid)
        if g and r.ref_uid!=g['ids'][0]:
            continue
        lines=list(chunks([lookup[i] for i in g['ids']],g['rows'])) if g else [[r]]
        inv=[1/sum(map(aspect,line)) for line in lines]
        b=(len(lines)-1)*gy-sum((len(line)-1)*gx*k for line,k in zip(lines,inv))
        result.append(Unit(lines,sum(inv),b))
    return result


def row_plan(items, counts, box, gx, gy, weights=()):
    x,y,w,h=box
    lines=list(chunks(items,counts))
    def width(line, height):
        return sum((height-u.b)/u.a for u in line)+(len(line)-1)*gx
    caps=[(w-width(line,0))/sum(1/u.a for u in line) for line in lines]
    available=h-(len(lines)-1)*gy
    if min(caps+[available])<=0:
        raise ValueError('space')
    factor=min(1,available/sum(caps))
    heights=[c*factor for c in caps]
    if len(weights)==len(lines):
        heights=[min(c,t*k) for c,t,k in zip(caps,heights,weights)]
        scale=min(1,available/sum(heights))
        heights=[t*scale for t in heights]
    out,cuts={},[]
    for line,height in zip(lines,heights):
        left=x+(w-width(line,height))/2
        for u in line:
            left+=u.place(left,y,height,gx,gy,out)+gx
        y+=height+gy
        cuts.append(y-gy/2)
    return dict(rects=out,cuts=cuts[:-1],heights=heights,caps=caps,box=box)


def slots(rows,cols,spans):
    used=set()
    starts={}
    for x,y,w,h in spans:
        area={(i,j) for i in range(x,x+w) for j in range(y,y+h)}
        if used & area or min(x,y)<0 or x+w>cols or y+h>rows or min(w,h)<1:
            raise ValueError('grid')
        starts[x,y]=(w,h)
        used.update(area)
    return [(x,y,*starts.get((x,y),(1,1))) for y in range(rows) for x in range(cols)
            if (x,y) in starts or (x,y) not in used]


def grid_plan(items,cfg,box,gx,gy):
    x,y,w,h=box
    rows,cols=cfg['grid']
    ratios=cfg.get('ratios') or [1]*cols
    cells=slots(rows,cols,cfg.get('spans',[]))
    if len(cells)<len(items) or len(ratios)!=cols or min(ratios)<=0 or not isfinite(sum(ratios)):
        raise ValueError('grid')

    widths=[(w-(cols-1)*gx)*r/sum(ratios) for r in ratios]
    dy=(h+gy)/rows
    planned=[]
    col_w=[0.0]*cols
    row_h=[0.0]*rows
    for u,(i,j,s,t) in zip(items,cells):
        cw=sum(widths[i:i+s])+(s-1)*gx
        ch=t*dy-gy
        uh=min(ch,cw*u.a+u.b)
        uw=(uh-u.b)/u.a
        planned.append((u,i,j,s,t,uw,uh))
        if s==1:
            col_w[i]=max(col_w[i],uw)
        if t==1:
            row_h[j]=max(row_h[j],uh)
    for _u,i,j,s,t,uw,uh in planned:
        if s>1:
            span_w=sum(col_w[i:i+s])+(s-1)*gx
            if span_w<uw:
                deficit=uw-span_w
                r_sum=sum(ratios[i:i+s])
                for c in range(i,i+s):
                    col_w[c]+=deficit*ratios[c]/r_sum
        if t>1:
            span_h=sum(row_h[j:j+t])+(t-1)*gy
            if span_h<uh:
                deficit=(uh-span_h)/t
                for r in range(j,j+t):
                    row_h[r]+=deficit
    col_x=[0.0]*cols
    cur_x=0.0
    active_cols=0
    for c in range(cols):
        col_x[c]=cur_x
        if col_w[c]>0:
            cur_x+=col_w[c]+gx
            active_cols+=1
    total_w=max(0.0,cur_x-gx) if active_cols else 0.0
    row_y=[0.0]*rows
    cur_y=0.0
    for r in range(rows):
        row_y[r]=cur_y
        if row_h[r]>0:
            cur_y+=row_h[r]+gy
    ox=x+max(0.0,(w-total_w)/2)
    out={}
    for u,i,j,s,t,uw,uh in planned:
        slot_w=sum(col_w[i:i+s])+max(0,sum(1 for c in range(i,i+s) if col_w[c]>0)-1)*gx
        slot_h=sum(row_h[j:j+t])+max(0,sum(1 for r in range(j,j+t) if row_h[r]>0)-1)*gy
        left=ox+col_x[i]+max(0.0,(slot_w-uw)/2)
        top=y+row_y[j]+max(0.0,(slot_h-uh)/2)
        u.place(left,top,uh,gx,gy,out)

    return dict(rects=out,cuts=[],box=box)


def plan(fig,cfg,local=None):
    refs=ordered(fig,cfg) if local is None else reading(local)
    if not refs or any(r.locked for r in refs):
        raise ValueError('locked')
    box,gx,gy=region(fig,refs,local is not None,cfg)
    items=units(refs,cfg,gx,gy)
    result=(grid_plan(items,cfg,box,gx,gy) if cfg.get('kind')=='grid' else
            row_plan(items,cfg['rows'],box,gx,gy,cfg.get('weights',[])))
    if local is not None:
        for r in fig.panel_refs:
            if r.visible and r.ref_uid not in result['rects'] and any(intersects(bounds([r]),b) for b in result['rects'].values()):
                raise ValueError('collision')
    return result


def balanced(n,c):
    return [min(c,n-i) for i in range(0,n,c)]


def suggest(fig,config,mode):
    cfg=deepcopy(config)
    refs=ordered(fig,cfg)
    if not refs:
        raise ValueError('locked')
    cfg.update(kind='rows',weights=[],order=[r.ref_uid for r in refs])
    first=[]
    if mode==0:
        if len(refs)<3:
            raise ValueError('counts')
        tall=min(refs,key=aspect)
        refs.remove(tall)
        stack=refs[:5]
        cfg.update(order=[tall.ref_uid]+[r.ref_uid for r in refs],
                   groups=[dict(ids=[r.ref_uid for r in stack],rows=balanced(len(stack),ceil(len(stack)/2)))])
        first=[2]
    items=units(ordered(fig,cfg),cfg,0,0)
    n=len(items)-sum(first)
    candidates=[]
    splits=set()
    for c in range(1,min(10,n)+1) if n else [1]:
        count=ceil(n/c) or 1
        rows=first+([n//count+int(i<n%count) for i in range(count)] if n else [])
        splits.add(tuple(rows))
        # Moving one break preserves order and lets a wide strip occupy more room.
        for j in range(len(first),len(rows)-1):
            for d in (-1,1):
                alt=rows.copy()
                alt[j]+=d
                alt[j+1]-=d
                if min(alt)>0:
                    splits.add(tuple(alt))
    for variant in sorted(splits):
        rows=list(variant)
        cfg['rows']=rows
        try:
            p=plan(fig,cfg)
        except ValueError:
            continue
        sizes=list(p['rects'].values())
        fill=sum(w*h for _,_,w,h in sizes)
        narrow=sum(max(0,23-w)**2 for _,_,w,h in sizes)
        height=max(y+h for _,y,w,h in sizes)-p['box'][1]
        heights=p['heights'][len(first):]
        mean=sum(heights)/max(len(heights),1)
        variance=sum((h-mean)**2 for h in heights)
        candidates.append((fill-2*narrow-variance,height,rows))
    if not candidates:
        raise ValueError('space')
    score,height,rows=max(candidates)
    if mode==2:
        # Prefer saving height with a modest loss of usable image area.
        alternatives=[p for p in candidates if p[1]<height-.01]
        shorter=[p for p in alternatives if p[1]<=height*.96]
        if shorter:
            alternatives=shorter
        if alternatives:
            _,_,rows=max(alternatives,key=lambda p:p[0]-p[1]*75)
    cfg['rows']=rows
    return cfg

