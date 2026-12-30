interface MoleculeDrawingProps {
  /** An SVG document from the server. */
  svg: string
  alt: string
}

/** Shows the drawing as an image: that way it cannot run scripts or load anything. */
export function MoleculeDrawing({ svg, alt }: MoleculeDrawingProps) {
  return (
    // eslint-disable-next-line @next/next/no-img-element -- a data URL has nothing to optimize
    <img
      src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`}
      alt={alt}
      width={480}
      height={320}
      className="mx-auto h-auto max-w-full rounded border border-green-200 bg-white"
    />
  )
}
