"""Recompute HE_M2806 point matching from the supplied coordinates."""
from pathlib import Path
import csv,json
from collections import Counter
from scipy.spatial.distance import cdist
from scipy.optimize import linear_sum_assignment
import numpy as np

def main():
    sd=Path(__file__).resolve().parents[1]/'release_repro_pack'/'source_data'
    def read(name):
        with (sd/f'he01_{name}_points.csv').open(encoding='utf-8') as stream:
            rows=[r for r in csv.DictReader(stream) if r['类别代码']!='excluded']
        return rows,[(float(r['中心X(px)']),float(r['中心Y(px)'])) for r in rows]
    h,x=read('manual')
    s,y=read('sciefig')
    d=cdist(x,y)
    a,b=linear_sum_assignment(np.where(d<=15,d,1e6))
    pairs=[(i,j) for i,j in zip(a,b) if d[i,j]<=15]
    cm=Counter(h[i]['类别']+'->'+s[j]['类别'] for i,j in pairs)
    ref=json.loads((sd/'he01_human_vs_sciefig_summary.json').read_text(encoding='utf8'))['point_matching_15px']
    tp=cm['中心核->中心核']
    na=sum(r['类别']=='中心核' for r in h+s)
    nm=sum((h[i]['类别']=='中心核')+(s[j]['类别']=='中心核') for i,j in pairs if s[j]['类别']!='待确认')
    print(len(h),len(s),len(pairs),tp,2*tp/nm,2*tp/na, np.median([d[i,j] for i,j in pairs]))
    if cm!=Counter(ref['confusion_matrix']):
        raise ValueError(str(cm))
if __name__=='__main__':
    main()
