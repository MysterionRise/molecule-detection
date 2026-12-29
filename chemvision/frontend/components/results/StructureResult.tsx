import { ResultCard } from '@/components/results/ResultCard'
import type { StructureResponse } from '@/lib/api'
import { TriangleAlert } from 'lucide-react'

interface StructureResultProps {
  result: StructureResponse
  /** What the user converted. Shown, because the form may hold something else by now. */
  input: string
}

/**
 * A molecule with its drawing. An answer can be wrong without a warning, so the drawing comes first
 * and the text asks the user to check it.
 */
export function StructureResult({ result, input }: StructureResultProps) {
  return (
    <ResultCard
      title="Structure"
      description="Check that the drawing shows the molecule you meant."
      result={result.smiles}
      source={result.source}
      type="smiles"
    >
      <p className="break-words text-sm text-green-900">
        You entered: <strong>{input}</strong>
        {result.synonym && (
          <>
            {'. In the ChEBI database, this is '}
            <a
              href={result.synonym.url}
              target="_blank"
              rel="noopener noreferrer"
              className="underline underline-offset-2"
            >
              {result.synonym.name} ({result.synonym.id})
            </a>
            .
          </>
        )}
      </p>

      {result.warnings.length > 0 && (
        <div
          role="alert"
          className="flex gap-2 rounded border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900"
        >
          <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <div className="min-w-0 space-y-1 break-words">
            {result.warnings.map((warning) => (
              <p key={warning}>{warning}</p>
            ))}
          </div>
        </div>
      )}

      {/* As an image, the SVG cannot run scripts or load anything, whatever it contains. */}
      {/* eslint-disable-next-line @next/next/no-img-element -- a data URL has nothing to optimize */}
      <img
        src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(result.svg)}`}
        alt={`Drawing of ${input}, SMILES ${result.smiles}`}
        width={480}
        height={320}
        className="mx-auto h-auto max-w-full rounded border border-green-200 bg-white"
      />

      {result.inchikey && (
        <p className="break-all text-sm text-green-900">
          InChIKey: <span className="font-mono">{result.inchikey}</span>
        </p>
      )}

      <p className="text-sm text-green-900">SMILES:</p>
    </ResultCard>
  )
}
