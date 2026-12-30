import { MoleculeDrawing } from '@/components/results/MoleculeDrawing'
import { ResultCard } from '@/components/results/ResultCard'
import type { NameResponse } from '@/lib/api'

interface NameResultProps {
  result: NameResponse
  /** What the user converted. Shown, because the form may hold something else by now. */
  input: string
}

/** The name of a molecule, with a drawing of what was entered: a typing mistake shows there. */
export function NameResult({ result, input }: NameResultProps) {
  return (
    <ResultCard
      title="Verified systematic name"
      description="Reading this name gives back exactly the molecule in the drawing. Other correct names can exist."
      result={result.name}
      source={result.source}
      type="name"
    >
      <p className="break-all text-sm text-green-900">
        You entered: <strong className="font-mono">{input}</strong>
      </p>

      <MoleculeDrawing svg={result.svg} alt={`Drawing of ${input}`} />

      {result.inchikey && (
        <p className="break-all text-sm text-green-900">
          InChIKey: <span className="font-mono">{result.inchikey}</span>
        </p>
      )}

      <p className="text-sm text-green-900">Name:</p>
    </ResultCard>
  )
}
