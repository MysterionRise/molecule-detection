"""Time-boxed prototype: rule-based SMILES -> IUPAC-style name on RDKit (substitutive nomenclature).
Scope: acyclic C skeletons, common characteristic groups, carbo/hetero monocycles, small table of fused bicycles,
R/S and E/Z on skeleton atoms. Everything else raises Unsupported. It never calls OPSIN itself."""
import re
from functools import lru_cache
from rdkit import Chem
from rdkit.Chem import rdCIPLabeler

class Unsupported(Exception): pass
MUL = ['', '', 'di', 'tri', 'tetra', 'penta', 'hexa', 'hepta', 'octa', 'nona', 'deca', 'undeca', 'dodeca']
MULC = ['', '', 'bis', 'tris'] + [m + 'kis' for m in MUL[4:]]
def mul(n, cx=False):
    if n >= len(MUL): raise Unsupported('multiplier')
    return (MULC if cx else MUL)[n]
def stem(n):
    small = {1:'meth',2:'eth',3:'prop',4:'but',5:'pent',6:'hex',7:'hept',8:'oct',9:'non',10:'dec',11:'undec',20:'icos',21:'henicos'}
    if n in small: return small[n]
    un = ['', 'hen', 'do', 'tri', 'tetra', 'penta', 'hexa', 'hepta', 'octa', 'nona']
    tens = {1:'dec',2:'cos',3:'triacont',4:'tetracont',5:'pentacont',6:'hexacont',7:'heptacont',8:'octacont',9:'nonacont'}
    if n > 99: raise Unsupported('chain>99')
    return un[n % 10] + tens[n // 10]
def lkey(l):
    m = re.match(r'(\d+)([a-z]?)', l); return (int(m[1]), m[2]) if m else (0, l)

# mancude hetero rings: size -> {heteroatom tuple (locant, element)} : name ; the rest comes from Hantzsch-Widman
RET = {(5,'O1'):'furan',(5,'S1'):'thiophene',(5,'N1'):'pyrrole',(5,'N1N3'):'imidazole',(5,'N1N2'):'pyrazole',(6,'N1'):'pyridine',
       (6,'N1N2'):'pyridazine',(6,'N1N3'):'pyrimidine',(6,'N1N4'):'pyrazine',(6,'O1'):'pyran',(6,'S1'):'thiopyran',(5,'N1N2N3N4'):'tetrazole'}
SAT = {(5,'N1'):'pyrrolidine',(6,'N1'):'piperidine',(6,'N1N4'):'piperazine',(6,'O1N4'):'morpholine',(6,'S1N4'):'thiomorpholine',
       (5,'N1N3'):'imidazolidine',(5,'N1N2'):'pyrazolidine'}
def hw(size, het, sat):
    k = (size, ''.join(e + str(l) for l, e in het))
    if sat and k in SAT: return SAT[k]
    if not sat and k in RET: return RET[k]
    pre = {'O':'oxa','S':'thia','N':'aza','Se':'selena'}
    order = sorted(het, key=lambda x: ('O','S','Se','N').index(x[1]))
    locs, parts = [], ''
    for e in ('O','S','Se','N'):
        c = [l for l, x in order if x == e]
        if c: locs += c; parts += (MUL[len(c)] if len(c) > 1 else '') + pre[e]
    N = any(e == 'N' for _, e in het); last = order[-1][1]
    if sat: st = {3:'iridine' if N else 'irane',4:'etidine' if N else 'etane',5:'olidine' if N else 'olane',6:'inane' if last=='N' else 'ane',7:'epane',8:'ocane',9:'onane',10:'ecane'}
    else:   st = {3:'irine' if N and len(het)==1 else 'irene',4:'ete',5:'ole',6:'ine',7:'epine',8:'ocine',9:'onine',10:'ecine'}
    if size not in st: raise Unsupported('hetero ring size')
    nm = re.sub(r'a(?=[aeiou])', '', parts + st[size])
    return (','.join(map(str, locs)) + '-' if len(het) > 1 else '') + nm

# fused bicycles: name, SMILES written in locant order, locants
B9 = '1 2 3 3a 4 5 6 7 7a'.split(); B10 = '1 2 3 4 4a 5 6 7 8 8a'.split()
FUSED = [('naphthalene','C1CCCC2CCCCC12',B10),('quinoline','N1CCCC2CCCCC12',B10),('isoquinoline','C1NCCC2CCCCC12',B10),
 ('quinazoline','N1CNCC2CCCCC12',B10),('quinoxaline','N1CCNC2CCCCC12',B10),('cinnoline','N1NCCC2CCCCC12',B10),('phthalazine','C1NNCC2CCCCC12',B10),
 ('1,8-naphthyridine','N1CCCC2CCCNC12',B10),('1-benzopyran','O1CCCC2CCCCC12',B10),('2-benzopyran','C1OCCC2CCCCC12',B10),('1,4-benzoxazine','O1CCNC2CCCCC12',B10),
 ('1,4-benzodioxine','O1CCOC2CCCCC12',B10),('1,4-benzothiazine','S1CCNC2CCCCC12',B10),('pteridine','N1CNCC2NCCNC12',B10),
 ('indole','N1CCC2CCCCC12',B9),('isoindole','C1NCC2CCCCC12',B9),('indazole','N1NCC2CCCCC12',B9),('benzimidazole','N1CNC2CCCCC12',B9),('indene','C1CCC2CCCCC12',B9),
 ('1-benzofuran','O1CCC2CCCCC12',B9),('2-benzofuran','C1OCC2CCCCC12',B9),('1-benzothiophene','S1CCC2CCCCC12',B9),('1,3-benzothiazole','S1CNC2CCCCC12',B9),
 ('1,3-benzoxazole','O1CNC2CCCCC12',B9),('1,2-benzoxazole','O1NCC2CCCCC12',B9),('1,3-benzodioxole','O1COC2CCCCC12',B9),('benzotriazole','N1NNC2CCCCC12',B9),
 ('purine','N1CNCC2C1NCN2','1 2 3 4 5 6 7 8 9'.split())]
def _pattern(smi):
    m = Chem.MolFromSmiles(smi); q = Chem.RWMol()
    for a in m.GetAtoms(): q.AddAtom(Chem.AtomFromSmarts(f'[#{a.GetAtomicNum()}]'))
    for b in m.GetBonds(): q.AddBond(b.GetBeginAtomIdx(), b.GetEndAtomIdx()); q.ReplaceBond(q.GetNumBonds()-1, Chem.BondFromSmarts('~'))
    return q.GetMol()
FUSED = [(n, _pattern(s if n != 'purine' else 'N1CNC2C(C1)NCN2'), l if n != 'purine' else '1 2 3 4 5 6 7 8 9'.split()) for n, s, l in FUSED]

HAL = {'F':'fluoro','Cl':'chloro','Br':'bromo','I':'iodo'}
CLASSES = ['acid','ester','amide','sulfonamide','nitrile','aldehyde','ketone','alcohol','thiol','amine']
# suffix when the group carbon is a chain end / when the group hangs on a skeleton atom
SUF_IN = {'acid':'oic acid','ester':'oate','amide':'amide','nitrile':'nitrile','aldehyde':'al'}
SUF_ON = {'acid':'carboxylic acid','ester':'carboxylate','amide':'carboxamide','nitrile':'carbonitrile','aldehyde':'carbaldehyde',
          'sulfonamide':'sulfonamide','ketone':'one','alcohol':'ol','thiol':'thiol','amine':'amine'}
CONTR = {'methanoic acid':'formic acid','ethanoic acid':'acetic acid','methanoate':'formate','ethanoate':'acetate','methanamide':'formamide','ethanamide':'acetamide',
         'ethanenitrile':'acetonitrile','methanal':'formaldehyde','ethanal':'acetaldehyde','methanoyl':'formyl','ethanoyl':'acetyl',
         'benzenecarboxylic acid':'benzoic acid','benzenecarboxylate':'benzoate','benzenecarboxamide':'benzamide','benzenecarbonitrile':'benzonitrile',
         'benzenecarbaldehyde':'benzaldehyde','benzenol':'phenol','benzenamine':'aniline','benzenecarbonyl':'benzoyl','benzenyl':'phenyl'}

class Skel:
    """ordered skeleton: atoms, locants and hydride state"""
    def __init__(s, atoms, locs, kind, base='', indic=(), hydro=(), enes=(), ynes=(), carbo=True):
        s.atoms, s.locs, s.kind, s.base, s.indic, s.hydro, s.enes, s.ynes, s.carbo = atoms, locs, kind, base, list(indic), list(hydro), list(enes), list(ynes), carbo
        s.loc = dict(zip(atoms, locs)); s.n = len(atoms)
    def render(s, suf='', nsuf=0, slocs=(), omit=False, terminal=False):
        if s.kind in ('chain','cyclo','vb'):
            b = ('cyclo' if s.kind == 'cyclo' else s.base if s.kind == 'vb' else '') + stem(s.n)
            parts = [(s.enes,'en'),(s.ynes,'yn')]; parts = [(l, x) for l, x in parts if l]
            if not parts: b += 'an'
            elif len(parts) == 1 and len(parts[0][0]) == 1 and (omit or s.n == 2): b += parts[0][1]
            else:
                if len(parts[0][0]) > 1: b += 'a'
                b += ''.join('-' + ','.join(l) + '-' + (mul(len(l)) if len(l) > 1 else '') + x for l, x in parts)
            b += 'e'
        else: b = s.base
        if not suf: return b
        full = (mul(nsuf) if nsuf > 1 else '') + suf
        if b.endswith('e') and full[0] in 'aeiouy': b = b[:-1]
        if suf in ('yl','ylidene','ylidyne') and s.kind in ('chain','cyclo') and not parts and slocs[0] == '1' and nsuf == 1: return b[:-2] + suf
        if omit or terminal: return b + full
        return f"{b}-{','.join(slocs)}-{full}"
    def front(s):
        if s.kind == 'vb': return s.het
        r = ''
        if s.hydro: r += ','.join(s.hydro) + '-' + mul(len(s.hydro)) + 'hydro'
        if s.indic: r += ('-' if r else '') + ','.join(x + 'H' for x in s.indic) + '-'
        elif r and s.base[:1].isdigit(): r += '-'
        return r

class Namer:
    def __init__(s, smiles):
        m = Chem.MolFromSmiles(smiles)
        if m is None: raise Unsupported('bad smiles')
        if len(Chem.GetMolFrags(m)) > 1: raise Unsupported('mixture')
        rdCIPLabeler.AssignCIPLabels(m)
        s.cip = {a.GetIdx(): a.GetProp('_CIPCode') for a in m.GetAtoms() if a.HasProp('_CIPCode')}
        s.bcip = {frozenset((b.GetBeginAtomIdx(), b.GetEndAtomIdx())): b.GetProp('_CIPCode') for b in m.GetBonds() if b.HasProp('_CIPCode')}
        s.need = {('a', k) for k in s.cip} | {('b', k) for k in s.bcip}
        for c in Chem.FindMolChiralCenters(m, includeUnassigned=False, useLegacyImplementation=False):
            if c[0] not in s.cip: raise Unsupported('stereo without CIP label')
        s.arom = {a.GetIdx() for a in m.GetAtoms() if a.GetIsAromatic()}
        Chem.Kekulize(m, clearAromaticFlags=True); s.m = m
        s.el = [a.GetSymbol() for a in m.GetAtoms()]; s.h = [a.GetTotalNumHs() for a in m.GetAtoms()]; s.q = [a.GetFormalCharge() for a in m.GetAtoms()]
        for a in m.GetAtoms():
            if a.GetNumRadicalElectrons() or a.GetIsotope(): raise Unsupported('radical/isotope')
            if a.GetSymbol() not in ('C','N','O','S','F','Cl','Br','I','B','Si'): raise Unsupported('element ' + a.GetSymbol())
        s.nb = [{b.GetOtherAtomIdx(a.GetIdx()): int(b.GetBondTypeAsDouble()) for b in a.GetBonds()} for a in m.GetAtoms()]
        for a in m.GetAtoms():
            i = a.GetIdx()
            if s.q[i] and not any(s.q[j] == -s.q[i] for j in s.nb[i]): raise Unsupported('charge')
        ri = m.GetRingInfo(); s.inring = [ri.NumAtomRings(i) > 0 for i in range(m.GetNumAtoms())]
        sysl = []
        for r in ri.AtomRings():
            r = set(r); hit = [x for x in sysl if x[0] & r]
            for x in hit: sysl.remove(x)
            sysl.append((r.union(*[x[0] for x in hit]), 1 + sum(x[1] for x in hit)))
        s.sys = {i: k for k, (S, _) in enumerate(sysl) for i in S}; s.sysl = sysl; s._rs = {}; s._px = {}
        s.groups()
    # ---------- characteristic groups
    def groups(s):
        s.g = {c: [] for c in CLASSES}; nb, el, h = s.nb, s.el, s.h
        for c in range(len(el)):
            if el[c] == 'S' and not s.inring[c] and len(nb[c]) == 4:
                o = [j for j, b in nb[c].items() if el[j] == 'O' and b == 2]; n = [j for j, b in nb[c].items() if el[j] == 'N' and b == 1]; r = [j for j in nb[c] if el[j] == 'C']
                if len(o) == 2 and len(n) == 1 and len(r) == 1 and not s.inring[n[0]]: s.g['sulfonamide'].append(dict(c=c, on=r, eat={c, *o, n[0]}, N=n[0]))
            if el[c] == 'N' and not s.inring[c] and not s.q[c] and all(b == 1 for b in nb[c].values()) and nb[c]:
                if all(el[j] == 'C' and not any(b == 2 and el[k] in 'OSN' for k, b in nb[j].items() if not s.inring[j]) for j in nb[c]):
                    s.g['amine'].append(dict(c=c, on=list(nb[c]), eat={c}, N=c))
            if el[c] != 'C': continue
            dbl = [j for j, b in nb[c].items() if b == 2 and el[j] == 'O']; rest = [j for j in nb[c] if j not in dbl]
            if dbl:
                if s.inring[c]: s.g['ketone'].append(dict(c=dbl[0], on=[c], eat={dbl[0]})); continue
                het = [j for j in rest if el[j] != 'C']; car = [j for j in rest if el[j] == 'C']
                if len(het) == 0 and h[c]: s.g['aldehyde'].append(dict(c=c, on=car, eat={c, dbl[0]}))
                elif len(het) == 0: s.g['ketone'].append(dict(c=dbl[0], on=[c], eat={dbl[0]}))
                elif len(het) == 1 and len(rest) <= 2:
                    x = het[0]
                    if el[x] == 'O' and h[x]: s.g['acid'].append(dict(c=c, on=car, eat={c, dbl[0], x}))
                    elif el[x] == 'O':
                        r = [k for k in nb[x] if k != c][0]
                        if el[r] == 'C' and not any(b == 2 and el[k] in 'OS' and not s.inring[r] for k, b in nb[r].items()): s.g['ester'].append(dict(c=c, on=car, eat={c, dbl[0], x}, O=(r, x)))
                    elif el[x] == 'N' and not s.inring[x] and not s.q[x] and all(b == 1 for b in nb[x].values()): s.g['amide'].append(dict(c=c, on=car, eat={c, dbl[0], x}, N=x))
            for j, b in nb[c].items():
                if b == 3 and el[j] == 'N' and len(nb[j]) == 1: s.g['nitrile'].append(dict(c=c, on=[k for k in rest if k != j], eat={c, j}))
                if b == 1 and h[j] and len(nb[j]) == 1 and el[j] in 'OS' and not dbl: s.g['alcohol' if el[j] == 'O' else 'thiol'].append(dict(c=j, on=[c], eat={j}))
    # ---------- skeletons
    def chain(s, P):
        L = [str(i + 1) for i in range(len(P))]
        e = [L[i] for i in range(len(P) - 1) if s.nb[P[i]][P[i+1]] == 2]; y = [L[i] for i in range(len(P) - 1) if s.nb[P[i]][P[i+1]] == 3]
        return Skel(P, L, 'chain', enes=e, ynes=y)
    def paths(s, root=None, block=None):
        """all directed paths of acyclic carbons (containing root if given)"""
        ok = lambda i: s.el[i] == 'C' and not s.inring[i] and i != block
        start = [i for i in range(len(s.el)) if ok(i)]
        if root is not None:
            seen, st = {root}, [root]
            while st:
                for j in s.nb[st.pop()]:
                    if ok(j) and j not in seen: seen.add(j); st.append(j)
            start = list(seen)
        for a in start:
            st = [[a]]
            while st:
                p = st.pop()
                if root is None or root in p: yield p
                st += [p + [j] for j in s.nb[p[-1]] if ok(j) and j not in p]
    def ring(s, k):
        if k in s._rs: return s._rs[k]
        S, nr = s.sysl[k]; nb, el = s.nb, s.el; out = []
        if any(s.q[i] for i in S): raise Unsupported('charged ring')
        sat = lambda i: not any(b == 2 and j in S for j, b in nb[i].items())
        def hyd(atoms, locs):
            s3 = sorted([l for a, l in zip(atoms, locs) if sat(a) and el[a] not in ('O','S')], key=lkey)
            return (s3[:1], s3[1:]) if len(s3) % 2 else ([], s3)
        if nr == 1:
            a = min(S); order = [a]
            while len(order) < len(S): order.append([j for j in nb[order[-1]] if j in S and j not in order][0 if len(order) > 1 else 0])
            n = len(order); L = [str(i + 1) for i in range(n)]; cand = []
            for d in (order, order[::-1]):
                for i in range(n): cand.append(d[i:] + d[:i])
            if all(el[i] == 'C' for i in S):
                if S <= s.arom and n == 6: out = [Skel(c, L, 'ring', 'benzene') for c in cand]
                else:
                    for c in cand:
                        e = [L[i] for i in range(n) if nb[c[i]][c[(i+1) % n]] == 2]
                        if any(nb[c[i]][c[(i+1) % n]] == 3 for i in range(n)): raise Unsupported('cycloalkyne')
                        out.append(Skel(c, L, 'cyclo', enes=e))
            else:
                rk = {'O':0,'S':1,'N':2}
                if any(el[i] not in ('C','O','S','N') for i in S): raise Unsupported('ring element')
                f = lambda c: (min([rk[el[x]] for x in S if el[x] in rk]) != rk.get(el[c[0]], 9), [i for i, x in enumerate(c) if el[x] != 'C'], [rk[el[x]] for x in c if el[x] != 'C'])
                best = min(map(f, cand)); cand = [c for c in cand if f(c) == best]; allsat = all(sat(i) for i in S)
                for c in cand:
                    nm = hw(n, [(i + 1, el[x]) for i, x in enumerate(c) if el[x] != 'C'], allsat); ih = ([], []) if allsat else hyd(c, L)
                    out.append(Skel(c, L, 'ring', nm, *ih, carbo=False))
        elif nr == 2:
            for nm, pat, locs in FUSED:
                if pat.GetNumAtoms() != len(S): continue
                for mt in s.m.GetSubstructMatches(pat, uniquify=False, maxMatches=64):
                    if set(mt) == S and sum(1 for i in S for j in nb[i] if j in S) // 2 == pat.GetNumBonds():
                        out.append(Skel(list(mt), locs, 'ring', nm, *hyd(mt, locs), carbo=False))
                if out: break
        if not out and nr == 2: out = s.vonbaeyer(S)
        if not out: raise Unsupported('ring system')
        s._rs[k] = out; return out
    def vonbaeyer(s, S):
        """bicyclo[a.b.c] and spiro[a.b] skeletons with replacement prefixes, for any two-ring system"""
        nb = {i: [j for j in s.nb[i] if j in S] for i in S}; hub = [i for i in S if len(nb[i]) > 2]; cand = []
        def walk(a, b, ends):
            p = [a, b]
            while p[-1] not in ends: p.append([j for j in nb[p[-1]] if j != p[-2]][0])
            return p[1:-1]
        if len(hub) == 1:
            h = hub[0]; loops = [walk(h, j, hub) for j in nb[h]]; short = min(map(len, loops))
            for a in loops:
                for b in loops:
                    if len(a) == short and not set(a) & set(b): cand.append((a + [h] + b, f'spiro[{len(a)}.{len(b)}]'))
        elif len(hub) == 2:
            for x, y in (hub, hub[::-1]):
                ps = [walk(x, j, hub) for j in nb[x]]
                for i in range(3):
                    for j in range(3):
                        if i != j:
                            a, b, c = ps[i], ps[j], ps[3 - i - j]
                            if len(a) >= len(b) >= len(c): cand.append(([x] + a + [y] + b[::-1] + c, f'bicyclo[{len(a)}.{len(b)}.{len(c)}]'))
        if any(s.el[i] not in ('C','O','S','N') for i in S): raise Unsupported('ring element')
        if len(S) > 99 or not cand: raise Unsupported('ring system')
        rk = {'O':0,'S':1,'N':2}
        f = lambda c: ([i for i, x in enumerate(c[0]) if s.el[x] != 'C'], [rk[s.el[x]] for x in c[0] if s.el[x] != 'C'])
        best = min(map(f, cand)); out = []
        for c, base in (c for c in cand if f(c) == best):
            L = [str(i + 1) for i in range(len(c))]; loc = dict(zip(c, L)); e = []
            for i in c:
                for j in nb[i]:
                    if int(loc[i]) < int(loc[j]) and s.nb[i][j] > 1:
                        if s.nb[i][j] == 3: raise Unsupported('ring yne')
                        e.append(loc[i] if int(loc[j]) == int(loc[i]) + 1 else f'{loc[i]}({loc[j]})')
            k = Skel(c, L, 'vb', base, enes=sorted(e, key=lkey), carbo=False); H = []
            for el, pf in (('O','oxa'),('S','thia'),('N','aza')):
                q = [loc[i] for i in c if s.el[i] == el]
                if q: H.append(','.join(q) + '-' + (mul(len(q)) if len(q) > 1 else '') + pf)
            k.het = '-'.join(H); out.append(k)
        return out
    # ---------- prefixes: returns (name, complex?)
    def prefix(s, a, frm):
        k = (a, frm)
        if k not in s._px: s._px[k] = s._prefix(a, frm)
        return s._px[k]
    def _join(s, items, tail):
        """items [(name,cx)] -> 'ethyl(methyl)amino' style"""
        d = {}
        for n, c in items: d.setdefault((n, c), 0); d[(n, c)] += 1
        out = ''
        for i, ((n, c), k) in enumerate(sorted(d.items(), key=lambda t: alpha(t[0][0]))):
            if k > 1: out += mul(k, c) + (br(n) if c else n)
            else: out += br(n) if c or i else n
        return out + tail
    def _prefix(s, a, frm):
        el, nb = s.el, s.nb; e = el[a]; bo = nb[a][frm]; oth = {j: b for j, b in nb[a].items() if j != frm}
        if s.inring[a]: return s.sub(a, frm, bo)
        if e in HAL and not oth: return HAL[e], False
        if e == 'O':
            if bo == 2: return 'oxo', False
            if not oth: return 'hydroxy', False
            r = next(iter(oth))
            if el[r] not in 'CSiB': raise Unsupported('O-hetero')
            n, c = s.prefix(r, a)
            if n in ('methyl','ethyl','propyl','butyl','phenyl'): return n[:-2] + 'oxy', False
            return (br(n) if c else n) + 'oxy', True
        if e == 'S':
            o = [j for j, b in oth.items() if el[j] == 'O' and b == 2 and len(nb[j]) == 1]; r = [j for j in oth if j not in o]
            if bo == 2 and not oth: return 'sulfanylidene', False
            if bo != 1 or len(r) > 1 or any(oth[j] != 1 for j in r): raise Unsupported('S')
            t = ('sulfanyl','sulfinyl','sulfonyl')[len(o)]
            if not r: return (t, False) if not o else (_ for _ in ()).throw(Unsupported('S acid'))
            if len(o) == 2 and el[r[0]] == 'O' and s.h[r[0]]: return 'sulfo', False
            if len(o) == 2 and el[r[0]] == 'N' and not s.inring[r[0]]:
                return s._join([s.prefix(j, r[0]) for j in nb[r[0]] if j != a], 'sulfamoyl'), s.h[r[0]] < 2
            n, c = s.prefix(r[0], a); return (br(n) if c else n) + t, True
        if e == 'N':
            if bo == 3: raise Unsupported('N#')
            if s.q[a] == 1:
                if sorted(el[j] for j in oth) == ['O', 'O'] and all(len(nb[j]) == 1 and not s.h[j] for j in oth) and not s.h[a]: return 'nitro', False
                raise Unsupported('N+')
            if bo == 1 and len(oth) == 1:
                j = next(iter(oth))
                if s.q[j] == 1 and el[j] == 'N': return 'azido', False
                if oth[j] == 2 and el[j] == 'O': return 'nitroso', False
                if oth[j] == 2 and el[j] == 'N' and s.q[j] == 0 and not s.inring[j]:
                    x = [k for k in nb[j] if k != a]
                    if x and el[x[0]] == 'C': n, c = s.prefix(x[0], j); s.miss(a, j); return (br(n) if c else n) + 'diazenyl', True
                    raise Unsupported('N=N')
                if oth[j] == 2 and el[j] == 'C' and not s.inring[j] and any(b == 2 and el[k] in 'OS' for k, b in nb[j].items()): return {'O':'isocyanato','S':'isothiocyanato'}[[el[k] for k in nb[j] if k != a][0]], False
            if any(el[j] in 'N' and not s.inring[j] for j in oth) : raise Unsupported('N-N')
            t = 'amino' if bo == 1 else 'imino'
            if not oth: return t, False
            return s._join([s.prefix(j, a) for j in oth], t), True
        if e == 'C':
            if bo == 1 and len(oth) == 1 and 3 in oth.values():
                j = next(iter(oth))
                if el[j] == 'N' and len(nb[j]) == 1: return 'cyano', False
            o = [j for j, b in oth.items() if el[j] == 'O' and b == 2]
            if o and bo == 1:
                r = [j for j in oth if j not in o]
                if not r: return 'formyl', False
                r = r[0]
                if el[r] == 'O' and s.h[r]: return 'carboxy', False
                if el[r] == 'N' and not s.inring[r]: return s._join([s.prefix(j, r) for j in nb[r] if j != a], 'carbamoyl'), s.h[r] < 2
                if el[r] != 'C': n, c = s.prefix(r, a); return (br(n) if c else n) + 'carbonyl', True
                if s.inring[r]: n = s.best([s.asm(k, free=(r, 1), acyl='carbonyl', skip={a}) for k in s.ring(s.sys[r])]); return n, n != 'benzoyl'
                n = s.best([s.asm(s.chain(p), free=(a, 1), acyl='oyl', skip={o[0], frm}) for p in s.paths(a, frm) if p[0] == a]); return n, not simple(n)
            return s.sub(a, frm, bo)
        if e == 'Si' and bo == 1 and all(b == 1 for b in oth.values()): return s._join([s.prefix(j, a) for j in oth], 'silyl'), True
        if e == 'B' and bo == 1 and len(oth) == 2 and all(el[j] == 'O' and s.h[j] for j in oth): return 'borono', False
        raise Unsupported('atom ' + e)
    def sub(s, a, frm, bo):
        sk = s.ring(s.sys[a]) if s.inring[a] else [s.chain(p) for p in s.paths(a, frm)]
        n = s.best([s.asm(k, free=(a, bo), skip={frm}) for k in sk if s.inring[a] or not any(s.el[j] == 'N' and b == 3 for i in k.atoms for j, b in s.nb[i].items())])
        return n, not simple(n)
    def miss(s, a, b): pass   # stereo that is not rendered stays in s.need -> Unsupported at the end
    # ---------- assembly: returns lazily (key, builder)
    def asm(s, k, free=None, acyl=None, cls=None, skip=frozenset()):
        S = set(k.atoms); hits = []; eaten = set(skip); inn = False
        if cls:
            G = s.g[cls]
            if cls in SUF_IN and k.kind == 'chain':
                hits = [(k.loc[g['c']], g) for g in G if g['c'] in (k.atoms[0], k.atoms[-1])]; inn = bool(hits)
                if inn and (k.n == 1 and any(j in S for j in ())): hits = []
            if not hits: hits = [(k.loc[j], g) for g in G for j in g['on'] if j in S and not (g['eat'] & S)]
            seen = set(); hits = [(l, g) for l, g in hits if not (g['c'] in seen or seen.add(g['c']))]
            for _, g in hits: eaten |= g['eat']
        subs = [(k.loc[a], j, a) for a in k.atoms for j in s.nb[a] if j not in S and j not in eaten]
        uns = sorted(k.enes + k.ynes, key=lkey); sl = sorted([l for l, _ in hits], key=lkey) if cls else ([k.loc[free[0]]] if free else [])
        K = lambda L: [lkey(x) for x in L]
        rk = (0 if k.kind != 'chain' else 1, -any(s.el[a] == 'N' for a in S), -any(s.el[a] != 'C' for a in S), -k.n) if k.kind != 'chain' else (1, 0, 0, -k.n)
        key = (-len(hits), *rk, -len(uns), -len(k.enes), K(k.indic), K(sl), K(sorted([*k.hydro, *uns], key=lkey)), K(k.enes), -len(subs), sorted(K([l for l, _, _ in subs])))
        def build():
            pre = [(l, s.prefix(j, a)) for l, j, a in subs]
            gem = len({l for l, _ in hits}) < len(hits)
            for gi, (l, g) in enumerate(hits):
                if 'N' in g:
                    nl = 'N' if len(hits) == 1 else ('N' + "'" * gi if gem else 'N' + l)
                    at = {g['c']} if cls != 'amine' else {next(j for j in g['on'] if k.loc.get(j) == l)}
                    pre += [(nl, s.prefix(j, g['N'])) for j in s.nb[g['N']] if j not in at]
            d = {}
            for l, (n, c) in pre: d.setdefault(n, [c, []])[1].append(l)
            ndec = len(pre) + len(hits) + len(uns) + (1 if free else 0)
            noN = len([1 for l, _ in pre if l[0] != 'N']) + len(hits) + len(uns) + (1 if free else 0)
            omit = k.n == 1 or (noN == 1 and (k.kind == 'cyclo' or k.base == 'benzene' or (k.kind == 'chain' and k.n == 2)))
            txt = ''
            order = sorted(d.items(), key=lambda t: alpha(t[0]))
            for n, (c, L) in order:
                L = sorted(L, key=lkey); w = br(n) if c else n
                if len(L) > 1: w = mul(len(L), c or n.startswith(('dec','undec','dodec','tri','tetr'))) + (w if c or not n.startswith(('dec','undec','dodec','tri','tetr')) else br(n))
                loc = [] if omit and L[0][0] != 'N' else L
                if txt and not loc and not c: w = br(w)   # bromo(chloro)methyl
                txt += ('-' if txt and loc else '') + (','.join(loc) + '-' if loc else '') + w
            if cls: suf, ns, term = (SUF_IN if inn else SUF_ON)[cls], len(hits), inn
            elif acyl: suf, ns, term = acyl, 1, acyl == 'oyl'
            elif free: suf, ns, term = {1:'yl',2:'ylidene',3:'ylidyne'}[free[1]], 1, False
            else: suf, ns, term = '', 0, False
            tail = k.render(suf, ns, sl, omit, term)
            tail = CONTR.get(tail, tail)
            m = re.match(r'(.*?)(benzen|benzene)(-1-|-)?(carboxylic acid|carboxylate|carboxamide|carbonitrile|carbaldehyde|ol|amine|carbonyl|yl)$', tail)
            if m and ns == 1 and sl == ['1']: tail = CONTR.get('benzen' + ('e' if m[4][0] == 'c' else '') + m[4], tail)
            fr = k.front()
            if fr: txt += ('-' if txt else '') + fr
            elif txt and tail[0].isdigit(): txt += '-'
            st = []
            for a in k.atoms:
                if a in s.cip: st.append((lkey(k.loc[a]), ('' if k.n == 1 else k.loc[a]) + s.cip[a])); s.need.discard(('a', a))
                for j in s.nb[a]:
                    b = frozenset((a, j))
                    if b in s.bcip and j not in skip and not (j in S and lkey(k.loc[j]) < lkey(k.loc[a])):
                        if k.kind != 'chain' and j in S and k.n < 8: s.need.discard(('b', b)); continue
                        st.append((lkey(k.loc[a]), ('' if k.n == 1 else k.loc[a]) + s.bcip[b])); s.need.discard(('b', b))
            res = txt + tail
            if st: res = '(' + ','.join(x for _, x in sorted(st)) + ')-' + res
            if cls == 'ester':
                R = {}
                for _, g in hits: n, c = s.prefix(*g['O']); R.setdefault(n, [c, 0])[1] += 1
                if len(R) > 1 and len({l for l, _ in hits}) == len(hits):
                    Q = [(l, *s.prefix(*g['O'])) for l, g in sorted(hits, key=lambda t: lkey(t[0]))]
                    H = {}
                    for l, n, c in Q: H.setdefault((n, c), []).append(l)
                    tie = ([lkey(l) for n, (c, L) in order for l in sorted(L, key=lkey)], [x[-1] not in 'RZ' for _, x in sorted(st)])
                    return tie, ' '.join(','.join(L) + '-O-' + (mul(len(L), c) if len(L) > 1 else '') + (br(n) if c else n) for (n, c), L in sorted(H.items(), key=lambda t: alpha(t[0][0]))) + ' ' + res
                res = ' '.join((mul(c, cx) + (br(n) if cx else n) if c > 1 else n) for n, (cx, c) in sorted(R.items(), key=lambda t: alpha(t[0]))) + ' ' + res
            tie = ([lkey(l) for n, (c, L) in order for l in sorted(L, key=lkey)], [x[-1] not in 'RZ' for _, x in sorted(st)])
            return tie, res
        return key, build
    def best(s, c):
        if not c: raise Unsupported('no parent')
        mk = min(x[0] for x in c); r = [x[1]() for x in c if x[0] == mk][:]
        return min(r)[1]
    def name(s):
        c = []; el = s.el
        cls = next((x for x in CLASSES if any(g['on'] or x in SUF_IN for g in s.g[x])), None)
        own = {g['c'] for x in ('acid','ester','amide','nitrile') for g in s.g[x]}
        ch = [s.chain(p) for p in s.paths() if not any(i in own for i in p[1:-1]) and all(p[e] not in own or (cls in SUF_IN and any(g['c'] == p[e] for g in s.g[cls])) for e in (0, -1))]
        if len(ch) > 20000: raise Unsupported('too many chains')
        rings = [k for i in range(len(s.sysl)) for k in s.ring(i)]
        for k in ch + rings:
            x = s.asm(k, cls=cls)
            if cls is None or x[0][0] < 0: c.append(x)
        if cls in SUF_IN:   # 'propane-1,2,3-tricarboxylic acid' only when three or more groups would be cited
            pass
        n = s.best(c)
        if s.need: raise Unsupported('stereo not expressible')
        return n

SIMPLE = {'phenyl','formyl','acetyl','benzoyl'} | {c + stem(i) + x for i in range(1, 41) for c in ('', 'cyclo') for x in ('yl','ylidene','ylidyne','anoyl')}
def simple(n): return n in SIMPLE
def alpha(n): return re.sub(r'[^a-z]', '', re.sub(r'\([\dRSEZrs,a-z]*\d?[RSEZrs]\)|\bN\d*\b|\d+H', '', n))
def br(n):
    d = 0; mx = 0
    for ch in n:
        if ch in '([{': d += 1; mx = max(mx, d)
        elif ch in ')]}': d -= 1
    # brackets are rebuilt by nesting depth: ( ) -> [ ] -> { }
    o, c = [('(',')'),('[',']'),('{','}')][mx % 3]
    return o + n + c
INORG = {'Cl':'hydrogen chloride','Br':'hydrogen bromide','O':'water','I':'hydrogen iodide','F':'hydrogen fluoride'}
def name_smiles(smi):
    """mixtures: 'name; name; ...', one name per component, so that each can be verified on its own"""
    m = Chem.MolFromSmiles(smi)
    if m is None: raise Unsupported('bad smiles')
    c = Chem.MolToSmiles(m)
    return '; '.join(INORG.get(x) or Namer(x).name() for x in (c.split('.') if '.' in c else [smi]))

if __name__ == '__main__':
    import sys
    for x in sys.argv[1:]:
        try: print(x, '->', name_smiles(x))
        except Unsupported as e: print(x, '-> UNSUPPORTED', e)
