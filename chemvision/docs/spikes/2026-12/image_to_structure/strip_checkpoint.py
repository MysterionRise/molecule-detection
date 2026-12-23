import sys, argparse, torch, os; W=sys.argv[1]
with torch.serialization.safe_globals([argparse.Namespace]): st=torch.load(W+"/weights/molscribe.pth",map_location="cpu",weights_only=True,mmap=True)
sz=lambda o: sum(sz(v) for v in o.values()) if isinstance(o,dict) else sum(map(sz,o)) if isinstance(o,(list,tuple)) else o.nbytes if torch.is_tensor(o) else 0
print({k:round(sz(v)/1e6,1) for k,v in st.items()}); print("params M", {k:round(sum(t.numel() for t in st[k].values())/1e6,1) for k in ("encoder","decoder")})
a=st["args"]; print(type(a), {k:v for k,v in (a if isinstance(a,dict) else vars(a)).items() if k in ("formats","encoder","input_size","vocab_file","coord_bins","sep_xy","dynamic_indigo","num_layers","dec_num_layers","epochs","batch_size","augment","mol_augment","dataset","train_file","aux_file")})
torch.save({"args":(a if isinstance(a,dict) else vars(a)),"encoder":{k:v.clone() for k,v in st["encoder"].items()},"decoder":{k:v.clone() for k,v in st["decoder"].items()}},W+"/weights/molscribe_infer.pth"); print("stripped MB",os.path.getsize(W+"/weights/molscribe_infer.pth")/1e6)
