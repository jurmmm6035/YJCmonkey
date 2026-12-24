#!/usr/bin/env python3
"""用新的藥冊 xlsx 更新 src/default-reagent-db.json。

用法（在 repo 根目錄執行）：
    python scripts/update_reagent_db.py 新藥冊.xlsx --label 2027YJC --replace 2026YJC

- --label    新藥冊的位置標籤（寫進 location，例如 "2027YJC-A1-1"）
- --replace  要被取代的舊標籤，可給多個（例如上一版的鄭家藥冊 2026YJC）
- --db       資料庫路徑，預設 src/default-reagent-db.json（直接覆寫）
- --report   報告輸出路徑，預設 reagent-update-report.json（不要 commit）

藥冊格式（第一個工作表、沒有標題列）：
    A 名稱 | B 位置 | C 分子式 | D 分子量 | E CAS | F 規格 | G 品牌 | H 純度/濃度 | I 廠商 | J 數量

規則（2026/12 跟使用者確認過）：
- 以 CAS 合併（沒有 CAS 用名稱）；同一個 CAS 多瓶時，位置用 "/" 串起來
- 沒填分子量：先用 CAS 從舊資料庫找，再用分子式算；都沒有就跳過（聚合物、矽膠、混合物）
- 新舊分子量差超過 0.5：用分子式判斷誰對；FIX_FORMULA / FIX_MW 是人工確認過的修正
- H 欄的純度「不匯入」：這欄意思不一致（例如 Pd(OAc)2 寫 0.475 是 Pd 含量），套用會算錯秤重
- H 欄的濃度（如 "2.5M"）只在同一個 CAS 每一瓶都是同濃度、且其他實驗室沒有這個 CAS 時才帶入
- 只存在被取代標籤、新藥冊已經沒有的試劑會被刪掉；其他實驗室的標籤不動

跑完之後記得：
1. 把 src/App.jsx 的 BUNDLED_DB_VERSION 改成新值（已安裝的手機才會自動合併新版）
2. 新標籤加進 App.jsx 的 MANAGED_LABELS，BUNDLED_DB_LABEL 改成新的顯示名稱
3. 看報告裡的 conflicts / skipped，有疑問的拿去問使用者
"""
import argparse
import openpyxl, json, re, sys, collections
AW={'H':1.008,'He':4.0026,'Li':6.94,'Be':9.0122,'B':10.81,'C':12.011,'N':14.007,'O':15.999,'F':18.998,'Na':22.990,'Mg':24.305,'Al':26.982,'Si':28.085,'P':30.974,'S':32.06,'Cl':35.45,'K':39.098,'Ca':40.078,'Ti':47.867,'V':50.942,'Cr':51.996,'Mn':54.938,'Fe':55.845,'Co':58.933,'Ni':58.693,'Cu':63.546,'Zn':65.38,'Ga':69.723,'Ge':72.630,'As':74.922,'Se':78.971,'Br':79.904,'Rb':85.468,'Sr':87.62,'Y':88.906,'Zr':91.224,'Mo':95.95,'Ru':101.07,'Rh':102.91,'Pd':106.42,'Ag':107.87,'Cd':112.41,'In':114.82,'Sn':118.71,'Sb':121.76,'Te':127.60,'I':126.90,'Cs':132.91,'Ba':137.33,'La':138.91,'Ce':140.12,'W':183.84,'Ir':192.22,'Pt':195.08,'Au':196.97,'Hg':200.59,'Pb':207.2,'Bi':208.98}
def fw(f):
    if not f: return None
    f=str(f).replace(' ','').replace('·','•').replace('.','•')
    total=0
    for part in f.split('•'):
        m=re.match(r'^(\d*)(.*)$',part); mult=int(m.group(1) or 1); s=m.group(2)
        if not s or not re.fullmatch(r'[A-Za-z0-9()\[\]]+',s): return None
        stack=[collections.Counter()]; i=0
        while i<len(s):
            c=s[i]
            if c in '([': stack.append(collections.Counter()); i+=1
            elif c in ')]':
                i+=1; n=re.match(r'\d*',s[i:]).group(); i+=len(n)
                top=stack.pop()
                for k,v in top.items(): stack[-1][k]+=v*int(n or 1)
            else:
                m2=re.match(r'([A-Z][a-z]?)(\d*)',s[i:])
                if not m2 or m2.group(1) not in AW: return None
                stack[-1][m2.group(1)]+=int(m2.group(2) or 1); i+=len(m2.group())
        if len(stack)!=1: return None
        total+=mult*sum(AW[k]*v for k,v in stack[0].items())
    return round(total,2)
FIX_FORMULA={ # 藥冊沒填 MW 或 MW 明顯打錯的常用小分子，用分子式重算
 '86318-61-8':'C8H16Si','1024-05-1':'MoCl5','14898-67-0':'RuCl3','1118-71-4':'C11H20O2','53159-92-5':'C8H8O8',
 '26023-84-7':'H2PtCl6','638-45-9':'C6H13I','1293-87-4':'C12H10FeO4','5731-13-5':'C15H14O2','610-92-4':'C8H6O6',
 '7778-18-9':'CaSO4','1313-82-2':'Na2S','2052-06-4':'C10H14BrN','4526-07-2':'C10H18Si2','67442-07-3':'C4H8ClNO2',
 '75-91-2':'C4H10O2','10486-61-0':'C4H3IS','4805-22-5':'C8H4Br2S2','2226-96-2':'C9H18NO2','527-18-4':'C10H14O2',
 '12354-85-7':'C20H30Cl4Rh2','768-32-1':'C9H14Si','100-43-6':'C7H7N','172975-69-8':'C8H11BO2','2633-66-1':'C9H11BrMg',
 '55552-70-0':'C4H5BO3','7652-46-2':'C6H11NO3S','898838-07-8':'C9H18ClMgN•LiCl',
 '7446-70-0':'AlCl3','333-27-7':'C2H3F3O3S','629-93-6':'C18H37I',
}
FIX_MW={'1693-74-9':80.16,'76-03-9':163.38}  # THF-d8、三氯乙酸（藥冊誤填成 TFA 的 114.02）
FIX_MW_NAME={('p-chloranil','分裝'):245.864}  # CAS 欄不是真的 CAS 時，用（名稱小寫, CAS 欄）指定；藥冊誤填成苯醌的 108.1
def clean(v): return re.sub(r'\s+',' ',str(v)).strip() if v is not None else ''
def molarity(v):
    if v is None or isinstance(v,(int,float)): return ''
    m=re.match(r'^\s*(\d+(?:\.\d+)?)\s*M\b',str(v))
    return m.group(1) if m else ''

ap=argparse.ArgumentParser()
ap.add_argument('xlsx'); ap.add_argument('--label',required=True)
ap.add_argument('--replace',nargs='*',default=[])
ap.add_argument('--db',default='src/default-reagent-db.json')
ap.add_argument('--report',default='reagent-update-report.json')
args=ap.parse_args()
NEW_LABEL=args.label; OLD_LABELS=set(args.replace)|{args.label}
wb=openpyxl.load_workbook(args.xlsx,read_only=True,data_only=True)
rows=[r for r in wb.worksheets[0].iter_rows(values_only=True) if clean(r[0])]
old=json.load(open(args.db,encoding='utf-8'))
oldcas={}
for d in old: oldcas.setdefault(clean(d['cas']),d)
book=collections.OrderedDict(); skipped=[]; conflicts=[]; fromformula=[]
for r in rows:
    name,loc,form,mw,cas=clean(r[0]),clean(r[1]),clean(r[2]),r[3],clean(r[4])
    if cas.upper() in ('N/A','NA','-'): cas=''
    calc=fw(form)
    if cas in FIX_FORMULA: mw=fw(FIX_FORMULA[cas]); calc=mw
    if cas in FIX_MW: mw=FIX_MW[cas]; calc=mw
    if (name.lower(),cas) in FIX_MW_NAME: mw=FIX_MW_NAME[(name.lower(),cas)]; calc=mw
    if isinstance(mw,(int,float)) and mw>0:
        mwv=float(mw)
        if cas in oldcas and abs(mwv-float(oldcas[cas]['mw']))>0.5:
            om=float(oldcas[cas]['mw'])
            pick = calc if calc and (abs(calc-mwv)<0.5 or abs(calc-om)<0.5) else mwv
            conflicts.append((name,form,mwv,round(om,2),calc,pick)); mwv=pick
    elif cas in oldcas: mwv=float(oldcas[cas]['mw'])
    elif calc: mwv=calc; fromformula.append((name,form,calc))
    else: skipped.append((name,loc,cas)); continue
    key=cas.lower() if cas else 'name:'+name.lower()
    e=book.get(key)
    if not e:
        e=book[key]={'name':name,'cas':cas,'mw':round(mwv,3),'locs':[], 'molarity':'', 'mols':[]}
    if loc and loc not in e['locs']: e['locs'].append(loc)
    e['mols'].append(molarity(r[7]))
# 只有同一個 CAS 的每一瓶都是同濃度的溶液，才帶入濃度（避免固體 KOtBu 被當成 1 M 溶液）
for b in book.values():
    ms=set(float(m) if m else None for m in b['mols'])
    b['molarity']=('%g'%ms.pop()) if len(ms)==1 and None not in ms else ''
# 合併進舊資料庫：拿掉被取代標籤的位置，加上新標籤
def parts(s): return [p.strip() for p in str(s or '').split('、') if p.strip()]
out=[]; seen=set(); casidx={}; nameidx={}
for d in old:
    keep=[p for p in parts(d.get('location')) if p.split('-')[0] not in OLD_LABELS]
    e={'name':d['name'],'cas':clean(d['cas']),'mw':d['mw'],'location':'、'.join(keep)}
    for f in ('density','molarity','purity'):
        if d.get(f): e[f]=d[f]
    if not keep and parts(d.get('location')):  # 只存在被取代的藥冊
        e['_onlyold']=True
    out.append(e)
    if e['cas']: casidx.setdefault(e['cas'].lower(),e)
    nameidx.setdefault(e['name'].lower(),e)
added=updated=0
for key,b in book.items():
    loc=(NEW_LABEL+'-'+'/'.join(b['locs'])) if b['locs'] else NEW_LABEL
    e=casidx.get(key) if b['cas'] else nameidx.get(b['name'].lower())
    if e:
        e.pop('_onlyold',None)
        if e['location'] and not e['location'].startswith(NEW_LABEL):
            e['location']=loc+'、'+e['location']
        else: e['location']=loc
        e['name']=b['name']; e['mw']=b['mw']
        if b['molarity'] and not e.get('molarity') and '、' not in e['location']: e['molarity']=b['molarity']  # 其他實驗室也有這個 CAS（可能是固體）就不帶濃度
        updated+=1
    else:
        e={'name':b['name'],'cas':b['cas'],'mw':b['mw'],'location':loc}
        if b['molarity']: e['molarity']=b['molarity']
        out.append(e); added+=1
        if b['cas']: casidx[b['cas'].lower()]=e
removed=[e for e in out if e.get('_onlyold')]
out=[e for e in out if not e.get('_onlyold')]
json.dump(out,open(args.db,'w',encoding='utf-8'),ensure_ascii=False,indent=2)
labels=collections.Counter(p.split('-')[0] for e in out for p in parts(e['location']))
print(f'book rows {len(rows)} -> unique {len(book)}; matched existing {updated}, new {added}, removed (only in replaced labels) {len(removed)}')
print('total entries',len(out),dict(labels))
print('skipped (no MW, no formula):',len(skipped))
print('MW from formula:',fromformula)
print('molarity imported:',sum(1 for e in out if e.get('molarity')))
print('conflicts:'); [print('  ',c) for c in conflicts]
json.dump({'skipped':skipped,'removed':[(e['name'],e['cas']) for e in removed],'conflicts':conflicts},open(args.report,'w',encoding='utf-8'),ensure_ascii=False,indent=1)
print(f'\n報告：{args.report}\n下一步：更新 App.jsx 的 BUNDLED_DB_VERSION / BUNDLED_DB_LABEL / MANAGED_LABELS')
