# Feasibility spikes, December 2026

Throwaway code from the test runs behind [`docs/ROADMAP.md`](../../ROADMAP.md). It is kept because the
machine it ran on is gone. Nothing imports it, CI does not check it, and it does not meet the project's
code standards. Copy the ideas into properly written, tested modules, then delete this folder in session 7.

## name_to_structure

| File | What it is |
|---|---|
| `trivial.tsv` | 82 everyday names. Structures were written by hand; quinine, atorvastatin and similar stereo is unchecked |

Session 2 built the rest: the worker and its parent are now `backend/app/services/opsin_worker.py` and `opsin.py`, and
the samples are in [`backend/app/tests/data`](../../../backend/app/tests/data/README.md). For the 3,000 names, fixing the
spacing alone moved exact matches from 91.1% to 97.9%. The old `.lower()` cut them from 2,936 to 1,889.

The ESOL names (1,128, columns `Compound ID` and `smiles`) are in
<https://raw.githubusercontent.com/deepchem/deepchem/master/datasets/delaney-processed.csv>. Check that file's licence
before copying it into the repo.

## structure_to_name

| File | What it is |
|---|---|
| `prototype.py` | 450-line rule-based namer on RDKit: `name_smiles("CCO")`. Raises `Unsupported` when it cannot name something |
| `scoring.py` | The judge: name, back through OPSIN, compare molecules. Set `OPSIN_JAR` to the jar inside `py2opsin`, and put `java` on `PATH` (the copy at `jdk4py.JAVA` will do) |
| `textbook50.json` | 50 small textbook molecules |

This is the baseline that a third-party package has to beat in session 4, and the fallback if none does.

## image_to_structure

| File | What it is |
|---|---|
| `make_slim_molscribe.py` | Builds an inference-only MolScribe from upstream source. The stock package does not import on current Python and torch |
| `slim_local_changes.patch` | Applied by the script. Adds the guard against junk images (one chart took 143 s and about 10 GB without it) |
| `strip_checkpoint.py` | Drops training state from the weights: 1134 MB to 384 MB. Takes a folder containing `weights/molscribe.pth` |
| `image_sample.csv` | IDs of the 420 real images behind the numbers: 170 from familiar benchmarks, 250 from two newer sources |

Inputs to `make_slim_molscribe.py <molscribe> <opennmt> <outdir>`:

- MolScribe source: <https://github.com/thomas0809/MolScribe> at commit `7296a30413eb55436702011efdff78131f66d162`
- OpenNMT-py 2.2.0 source, for example from PyPI
- Weights: `swin_base_char_aux_1m680k.pth` from <https://huggingface.co/yujieq/MolScribe>,
  SHA-256 `32821fa4ba8d17f9a92e374601438c5e757947dbf1141e9ad0ef51cccfa1c501`

Ran on Python 3.12 with CPU torch 2.15.0 from conda-forge, plus `rdkit opencv-python-headless SmilesPE`.
Torch from plain PyPI pulls in several GB of GPU libraries.

Expected results on the two images in the repo root: the triol is read correctly (confidence 0.89). The
isopentane figure is wrong as a whole (`***(S)I.CCC(C)C`) and correct when cropped to the left-hand molecule
(`[0:215, 0:258]`, confidence 0.90).

Download the sample images when needed; do not commit them. `PatSnap/chemical-ocsr-bench` is CC BY-NC 4.0, JPO is
CC BY-NC-ND, and USPTO and CLEF state no licence.

MolScribe (Copyright (c) 2022 Yujie Qian) and OpenNMT-py (Copyright (c) 2017-Present OpenNMT) are both MIT
licensed. The patch and script quote short parts of them; ship both licence files with any built package.
