# -*- coding: utf-8 -*-
import os,sys,importlib.util
D=os.path.join('港剧工作区','悠10'); sys.path.insert(0,D)
for f in sorted(x for x in os.listdir(D) if x.startswith('fix') and x.endswith('.py')):
    spec=importlib.util.spec_from_file_location(f[:-3],os.path.join(D,f)); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    for i,v in m.MAP.items():
        if len(v)<3 or not isinstance(v[2],dict): continue
        e=v[2]
        for kind in ('gloss','key'):
            if kind in e:
                val=e[kind]
                if kind=='gloss':
                    if not isinstance(val,list) or any(not isinstance(g,dict) for g in val):
                        print(f,i,'BAD gloss',repr(val)[:200])
                else:
                    if isinstance(val,list):
                        for g in val:
                            if not isinstance(g,dict): print(f,i,'BAD key-list',repr(val)[:200])
                    elif not isinstance(val,dict): print(f,i,'BAD key',repr(val)[:200])
