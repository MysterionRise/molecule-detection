# Test data

| File | What it is |
|---|---|
| `repo_cases.json` | The 9 names this repo used as examples before it had an engine, with their structures |
| `pubchem4000.tsv.gz` | 4,000 molecules from PubChem with name and SMILES. 106 have no name. Name to structure uses the first 3,000 that have one |

The PubChem sample comes from the Hugging Face dataset
[`hheiden/PubChem-124M-SMILES-SELFIES-InChI-IUPAC`](https://huggingface.co/datasets/hheiden/PubChem-124M-SMILES-SELFIES-InChI-IUPAC)
(CC0). Its names are computer-generated. They show how well we read well-formed names, and say little about the names
people type.
