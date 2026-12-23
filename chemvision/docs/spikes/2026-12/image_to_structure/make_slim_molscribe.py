"""Build an inference-only MolScribe package from the upstream checkout.

Removes timm / OpenNMT-py / albumentations / matplotlib / indigo; keeps upstream
model, tokenizer and chemistry code byte-for-byte except for the import lines
rewritten below.  usage: make_slim_molscribe.py <upstream> <onmt_src> <outdir>
"""
import re, shutil, sys
from pathlib import Path

up, onmt, out = map(Path, sys.argv[1:4])
src, dst = up / "molscribe", out / "molscribe_slim"
if dst.exists():
    shutil.rmtree(dst)
dst.mkdir(parents=True)
for f in ("chemistry.py", "constants.py", "tokenizer.py", "utils.py", "model.py"):
    shutil.copy(src / f, dst / f)
for d in ("vocab", "inference", "transformer"):
    shutil.copytree(src / d, dst / d, ignore=shutil.ignore_patterns("__pycache__"))

# --- vendored OpenNMT-py 2.2.0 pieces (MIT) -------------------------------
mha = (onmt / "onmt/modules/multi_headed_attn.py").read_text()
mha = mha.replace("from onmt.utils.misc import generate_relative_positions_matrix,\\\n"
                  "                            relative_matmul\n",
                  "from .onmt_misc import generate_relative_positions_matrix, relative_matmul\n")
assert ".onmt_misc" in mha
(dst / "transformer/onmt_mha.py").write_text(mha)
shutil.copy(onmt / "onmt/modules/position_ffn.py", dst / "transformer/onmt_ffn.py")
shutil.copy(onmt / "onmt/modules/util_class.py", dst / "transformer/onmt_util.py")
misc = (onmt / "onmt/utils/misc.py").read_text()
(dst / "transformer/onmt_misc.py").write_text(misc)

p = dst / "transformer/decoder.py"; t = p.read_text()
t = t.replace("from onmt.decoders.decoder import DecoderBase\n",
              "class DecoderBase(nn.Module):\n    def __init__(self, attentional=True):\n"
              "        super().__init__()\n        self.attentional = attentional\n")
t = t.replace("from onmt.modules import MultiHeadedAttention, AverageAttention\n",
              "from .onmt_mha import MultiHeadedAttention\nclass AverageAttention: pass\n")
t = t.replace("from onmt.modules.position_ffn", "from .onmt_ffn")
t = t.replace("from onmt.utils.misc", "from .onmt_misc")
p.write_text(t)
p = dst / "transformer/embedding.py"
p.write_text(p.read_text().replace("from onmt.modules.util_class", "from .onmt_util"))

# --- timm helpers ---------------------------------------------------------
(dst / "transformer/timm_shim.py").write_text('''
import torch.nn as nn
IMAGENET_DEFAULT_MEAN = (0.485, 0.456, 0.406)
IMAGENET_DEFAULT_STD = (0.229, 0.224, 0.225)
def to_2tuple(x): return tuple(x) if isinstance(x, (tuple, list)) else (x, x)
def trunc_normal_(t, std=1.): return t            # weights are always loaded
def register_model(f): return f
def _init_vit_weights(*a, **k): return None       # weights are always loaded
checkpoint_filter_fn = None
def overlay_external_default_cfg(*a, **k): return None
class DropPath(nn.Identity):                      # inference only
    def __init__(self, p=None): super().__init__()
class Mlp(nn.Module):
    def __init__(self, in_features, hidden_features=None, out_features=None, act_layer=nn.GELU, drop=0.):
        super().__init__()
        out_features = out_features or in_features
        hidden_features = hidden_features or in_features
        self.fc1 = nn.Linear(in_features, hidden_features); self.act = act_layer()
        self.fc2 = nn.Linear(hidden_features, out_features); self.drop = nn.Dropout(drop)
    def forward(self, x): return self.drop(self.fc2(self.drop(self.act(self.fc1(x)))))
def build_model_with_cfg(cls, variant, pretrained, default_cfg=None, pretrained_filter_fn=None, **kw):
    kw.pop("pretrained_strict", None)
    return cls(**kw)
''')
p = dst / "transformer/swin_transformer.py"; t = p.read_text()
t = re.sub(r"from timm\S* import", "from .timm_shim import", t)
p.write_text(t)
p = dst / "model.py"; t = p.read_text()
t = t.replace("import timm\n", "from .transformer import swin_transformer as _swin\n")
t = t.replace("timm.create_model(model_name, pretrained=pretrained, pretrained_strict=False,\n"
              "                                                 use_checkpoint=args.use_checkpoint)",
              "getattr(_swin, model_name)(pretrained=False, use_checkpoint=False)")
assert "getattr(_swin" in t
p.write_text(t)

(dst / "interface.py").write_text('''
import argparse
import cv2, numpy as np, torch
from .model import Encoder, Decoder
from .chemistry import convert_graph_to_smiles
from .tokenizer import get_tokenizer

DEFAULTS = dict(encoder="swin_base", decoder="transformer", trunc_encoder=False, no_pretrained=False,
    use_checkpoint=False, dropout=0.5, embed_dim=256, enc_pos_emb=False, dec_num_layers=6, dec_hidden_size=256,
    dec_attn_heads=8, dec_num_queries=128, hidden_dropout=0.1, attn_dropout=0.1, max_relative_positions=0,
    continuous_coords=False, compute_confidence=False, input_size=384, vocab_file=None, coord_bins=64, sep_xy=True)
MEAN = np.array([0.485, 0.456, 0.406], np.float32) * 255.
STD = np.array([0.229, 0.224, 0.225], np.float32) * 255.

def preprocess(img, size, pad=5):
    """CropWhite(pad=5) -> Resize (bilinear) -> grey -> ImageNet normalise; same as get_transforms(augment=False)."""
    ink = (img != 255).any(axis=2)
    if ink.any():
        r, c = np.where(ink.any(1))[0], np.where(ink.any(0))[0]
        img = img[r[0]:r[-1] + 1, c[0]:c[-1] + 1]
    img = cv2.copyMakeBorder(img, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=(255, 255, 255))
    img = cv2.resize(img, (size, size), interpolation=cv2.INTER_LINEAR)
    img = cv2.cvtColor(cv2.cvtColor(img, cv2.COLOR_RGB2GRAY), cv2.COLOR_GRAY2RGB)
    return torch.from_numpy(((img.astype(np.float32) - MEAN) / STD).transpose(2, 0, 1).copy())

class MolScribe:
    def __init__(self, path):
        with torch.serialization.safe_globals([argparse.Namespace]):
            st = torch.load(path, map_location="cpu", weights_only=True, mmap=True)
        a = st["args"]; a = vars(a) if isinstance(a, argparse.Namespace) else dict(a)
        self.args = argparse.Namespace(**{**DEFAULTS, **a})
        self.tokenizer = get_tokenizer(self.args)
        self.encoder = Encoder(self.args, pretrained=False)
        self.args.encoder_dim = self.encoder.n_features
        self.decoder = Decoder(self.args, self.tokenizer)
        self.load_report = {}
        for n, m in (("encoder", self.encoder), ("decoder", self.decoder)):
            r = m.load_state_dict({k.replace("module.", ""): v for k, v in st[n].items()}, strict=False)
            self.load_report[n] = (list(r.missing_keys), list(r.unexpected_keys))
            m.eval()

    @torch.inference_mode()
    def predict_images(self, images, num_workers=1):
        self.decoder.compute_confidence = True
        x = torch.stack([preprocess(i, self.args.input_size) for i in images])
        f, h = self.encoder(x)
        preds = self.decoder.decode(f, h)
        cc = [p["chartok_coords"] for p in preds]
        smi, mb, _ = convert_graph_to_smiles([c["coords"] for c in cc], [c["symbols"] for c in cc],
                                             [p["edges"] for p in preds], images=images, num_workers=num_workers)
        return [dict(smiles=s, molfile=m, confidence=p["overall_score"], n_atoms=len(p["chartok_coords"]["symbols"]),
                     symbols=p["chartok_coords"]["symbols"],
                     min_atom=min(p["chartok_coords"]["atom_scores"], default=None))
                for s, m, p in zip(smi, mb, preds)]
''')
(dst / "__init__.py").write_text("from .interface import MolScribe\n")
print("lines:", sum(len(f.read_text().splitlines()) for f in dst.rglob("*.py")))
left = [(f.name, l) for f in dst.rglob("*.py") for l in f.read_text().splitlines()
        if re.match(r"\s*(import|from)\s+(timm|onmt|albumentations|matplotlib)", l)]
print("remaining heavy imports:", left)
# Local changes made after the first port (float() around softmax for bf16, pad option, junk-graph guard).
import subprocess
_p = Path(__file__).with_name("slim_local_changes.patch")
if _p.exists():
    subprocess.run(["patch", "-p1", "-s", "-d", str(dst), "-i", str(_p)], check=True); print("applied", _p.name)
