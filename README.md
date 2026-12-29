# molecule-detection

A web app that converts between a picture of a molecule, its structure ([SMILES](https://en.wikipedia.org/wiki/Simplified_Molecular_Input_Line_Entry_System)) and its IUPAC name. The app is called ChemVision and lives in [`chemvision/`](chemvision/README.md).

[![CI](https://github.com/MysterionRise/molecule-detection/actions/workflows/ci.yml/badge.svg)](https://github.com/MysterionRise/molecule-detection/actions/workflows/ci.yml)

## Status

An early version. **Name to structure works** for systematic (IUPAC) names, such as the example below, and for many everyday and trade names, such as aspirin. It shows a drawing of every result. The other two conversions answer "not available yet".

On 3,000 computer-generated names from PubChem, 97.9% gave exactly the right molecule. 1.6% gave a different one without a warning, so check the drawing. On 1,128 names that people really use, 85% gave the right atoms and bonds, and most of the rest gave no result.

The [roadmap](chemvision/docs/ROADMAP.md) explains what comes next, and why we plan to use existing open-source engines.

## Run it

You need Docker.

```bash
cd chemvision
make dev
```

Then open <http://localhost:3000>. The API is on <http://localhost:8000>, with its documentation at <http://localhost:8000/docs>. To run it without Docker, see the [ChemVision README](chemvision/README.md).

## Problems to solve

### Picture to structure

Read a drawing like this one and work out which molecule it shows:

![Isopentane drawn as a graph, next to its adjacency matrix](chemical-graph-and-adjacency-matrix-of-the-isopentane.png "Isopentane")

### Name to structure (works), and back

Turn a name like `3-Ethyl-2,4-dimethylpentane-2,3,4-triol` into its structure:

![Structure of 3-Ethyl-2,4-dimethylpentane-2,3,4-triol](3-Ethyl-2,4-dimethylpentane-2,3,4-triol.png "3-Ethyl-2,4-dimethylpentane-2,3,4-triol")

The reverse should work too: give it a structure and get the IUPAC name.

## What is where

| Folder | What it holds |
|---|---|
| [`chemvision/`](chemvision/README.md) | The app: FastAPI backend, Next.js frontend, Docker setup and docs |
| `structure2name/` | An unfinished Java attempt at naming structures from 2021. Its tests list useful example molecules |

## License

[MIT](LICENSE), except for the [table of everyday names](chemvision/backend/app/data/README.md), which comes from ChEBI and is under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
