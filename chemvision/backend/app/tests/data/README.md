# Test data

| File | What it is |
|---|---|
| `repo_cases.json` | The 9 names this repo used as examples before it had an engine, with their structures |
| `pubchem4000.tsv.gz` | 4,000 molecules from PubChem with name and SMILES. 106 have no name. Name to structure uses the first 3,000 that have one, structure to name every eighth molecule |
| `textbook50.json` | 50 small molecules from a first course in organic chemistry, as SMILES |
| `esol.tsv` | The 1,128 names and SMILES of ESOL, a set of measured solubilities. Everyday, trade and systematic names mixed |

The PubChem sample comes from the Hugging Face dataset
[`hheiden/PubChem-124M-SMILES-SELFIES-InChI-IUPAC`](https://huggingface.co/datasets/hheiden/PubChem-124M-SMILES-SELFIES-InChI-IUPAC)
(CC0). Its names are computer-generated. They show how well we read well-formed names, and say little about the names
people type.

ESOL was published by J. S. Delaney (2004, [doi:10.1021/ci034243x](https://doi.org/10.1021/ci034243x)). Our copy is the
`Compound ID` and `smiles` columns of `delaney-processed.csv` from [DeepChem](https://github.com/deepchem/deepchem) (MIT
licence, see [`esol.LICENSE`](esol.LICENSE)). It has typing mistakes in the names, and at least 15 SMILES that do not fit their name.
We left them as they are.
