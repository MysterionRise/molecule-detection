'use client'

import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import * as z from 'zod'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { StructureResult } from '@/components/results/StructureResult'
import { apiClient, ApiError, type StructureResponse } from '@/lib/api'
import { Loader2 } from 'lucide-react'

const formSchema = z.object({
  name: z.string().min(1, 'Please enter a chemical name').max(1000, 'Name is too long'),
})

type FormData = z.infer<typeof formSchema>

export function NameToStructureForm() {
  const [isLoading, setIsLoading] = useState(false)
  const [converted, setConverted] = useState<{ name: string; result: StructureResponse } | null>(
    null
  )
  const [error, setError] = useState<string | null>(null)

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<FormData>({
    resolver: zodResolver(formSchema),
  })

  const clearResult = () => {
    setError(null)
    setConverted(null)
  }

  const onSubmit = async (data: FormData) => {
    setIsLoading(true)
    clearResult()

    try {
      const response = await apiClient.nameToStructure(data.name)
      setConverted({ name: data.name, result: response })
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message)
      } else {
        setError('An unexpected error occurred')
      }
    } finally {
      setIsLoading(false)
    }
  }

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>Name to Structure</CardTitle>
          <CardDescription>
            Enter a systematic (IUPAC) name to see the molecule. Many everyday and trade names do
            not work yet.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit(onSubmit, clearResult)} className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="name">Chemical Name</Label>
              <Input
                id="name"
                placeholder="e.g., 3,4-dimethylhexane"
                {...register('name')}
                aria-invalid={errors.name ? 'true' : 'false'}
                aria-describedby={errors.name ? 'name-error' : undefined}
              />
              {errors.name && (
                <p id="name-error" className="text-sm text-destructive" role="alert">
                  {errors.name.message}
                </p>
              )}
            </div>

            <Button type="submit" disabled={isLoading} className="w-full">
              {isLoading && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              Show structure
            </Button>
          </form>
        </CardContent>
      </Card>

      {/* Always in the page, because screen readers miss a live region that arrives with its text. */}
      <p role="status" className="sr-only">
        {converted && `Found a structure for ${converted.name}: ${converted.result.smiles}`}
      </p>

      {converted && <StructureResult result={converted.result} input={converted.name} />}

      {error && (
        <Card className="border-destructive">
          <CardContent className="pt-6">
            <p className="text-sm text-destructive" role="alert">
              {error}
            </p>
          </CardContent>
        </Card>
      )}
    </div>
  )
}
