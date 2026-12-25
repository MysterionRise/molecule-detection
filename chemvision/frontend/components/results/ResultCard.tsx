'use client'

import { useState, type ReactNode } from 'react'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import type { ResultSource } from '@/lib/api'
import { Copy, Check, Download } from 'lucide-react'

interface ResultCardProps {
  title: string
  description?: string
  result: string
  source: ResultSource
  type: 'smiles' | 'name'
  /** Shown above the result. */
  children?: ReactNode
}

export function ResultCard({
  title,
  description = 'Successfully converted',
  result,
  source,
  type,
  children,
}: ResultCardProps) {
  const [copied, setCopied] = useState(false)

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(result)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      // Clipboard API unavailable (non-HTTPS, iframe, or permission denied)
    }
  }

  const handleDownload = () => {
    const blob = new Blob([result], { type: 'text/plain' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = type === 'smiles' ? 'molecule.smi' : 'molecule.txt'
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    URL.revokeObjectURL(url)
  }

  const sourceLabels = {
    ml: 'ML Model',
    tool: 'Chemical Tool',
    synonym: 'Matched as a synonym',
  }

  const sourceColors = {
    ml: 'bg-blue-100 text-blue-800',
    tool: 'bg-green-100 text-green-800',
    synonym: 'bg-violet-100 text-violet-800',
  }

  return (
    <Card className="border-green-200 bg-green-50/50">
      <CardHeader>
        <div className="flex items-center justify-between">
          <CardTitle className="text-green-900">{title}</CardTitle>
          <span className={`px-2 py-1 rounded text-xs font-medium ${sourceColors[source]}`}>
            {sourceLabels[source]}
          </span>
        </div>
        <CardDescription>{description}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {children}

        <div
          className="bg-white p-4 rounded border border-green-200 font-mono text-sm break-all"
          aria-live="polite"
        >
          {result}
        </div>

        <div className="flex gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={handleCopy}
            className="flex-1"
            aria-label={copied ? 'Copied to clipboard' : 'Copy to clipboard'}
          >
            {copied ? (
              <>
                <Check className="mr-2 h-4 w-4" />
                Copied!
              </>
            ) : (
              <>
                <Copy className="mr-2 h-4 w-4" />
                Copy
              </>
            )}
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={handleDownload}
            className="flex-1"
            aria-label="Download result"
          >
            <Download className="mr-2 h-4 w-4" />
            Download
          </Button>
        </div>
      </CardContent>
    </Card>
  )
}
