"""Shared oracle: SMILES canonicalisation, OPSIN batch runner, round-trip classifier."""
import subprocess, tempfile, os, re
from rdkit import Chem, RDLogger
RDLogger.DisableLog('rdApp.*')
JAR=os.environ.get('OPSIN_JAR','opsin.jar')   # OPSIN 2.10.0 jar-with-dependencies (py2opsin 1.3.0 ships it)

def canon(s, iso=True):
    m=Chem.MolFromSmiles(s) if s else None
    if m is None: return None
    if not iso: Chem.RemoveStereochemistry(m)
    for a in m.GetAtoms(): a.SetAtomMapNum(0)
    c=Chem.MolToSmiles(m)
    m2=Chem.MolFromSmiles(c)          # second pass: fixes rare non-idempotent output
    return Chem.MolToSmiles(m2) if m2 else c

def inchikey(s):
    m=Chem.MolFromSmiles(s) if s else None
    try: return Chem.MolToInchiKey(m) if m else None
    except Exception: return None

def opsin(names, extra=()):
    """names -> list of SMILES ('' = OPSIN could not interpret). One JVM for the batch."""
    clean=[re.sub(r'[\r\n\t]+',' ',n or '').strip() or '???' for n in names]
    with tempfile.TemporaryDirectory() as d:
        i,o=os.path.join(d,'i.txt'),os.path.join(d,'o.txt')
        open(i,'w',encoding='utf-8').write('\n'.join(clean)+'\n')
        r=subprocess.run(['java','-Xmx1500m','-jar',JAR,'-osmi',*extra,i,o],capture_output=True,text=True)
        out=open(o,encoding='utf-8').read().split('\n')
    out=out[:len(clean)]
    assert len(out)==len(clean),(len(out),len(clean),r.stderr[-500:])
    return [x.strip() for x in out]

def classify(smiles, name, back):
    """no_name | unparseable | exact | tautomer_or_form (InChIKey equal) | stereo_only | wrong"""
    if not name: return 'no_name'
    if not back: return 'unparseable'
    a,b=canon(smiles),canon(back)
    if a is None or b is None: return 'unparseable'
    if a==b: return 'exact'
    ka,kb=inchikey(smiles),inchikey(back)
    if ka and ka==kb: return 'tautomer_or_form'
    if canon(smiles,False)==canon(back,False) or (ka and kb and ka[:14]==kb[:14] and ka[-1]==kb[-1]): return 'stereo_only'
    return 'wrong'
