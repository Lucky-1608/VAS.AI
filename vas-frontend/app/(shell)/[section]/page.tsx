import type { Metadata } from 'next'
import { notFound } from 'next/navigation'
import { EnvironmentChecks } from '@/components/vas/environment-checks'
import { SectionView } from '@/components/vas/section-view'
import { VAS_MODEL } from '@/lib/vas/model'
import { getSection, sections } from '@/lib/vas/navigation'

export function generateStaticParams() {
  return sections.map((s) => ({ section: s.slug }))
}

export async function generateMetadata({
  params,
}: {
  params: Promise<{ section: string }>
}): Promise<Metadata> {
  const { section } = await params
  return { title: getSection(section)?.label ?? 'Not found' }
}

export default async function SectionPage({ params }: { params: Promise<{ section: string }> }) {
  const { section: slug } = await params
  const section = getSection(slug)
  if (!section) notFound()

  const backendConfigured = Boolean(process.env.VAS_API_URL)

  return (
    <SectionView section={section} backendConfigured={backendConfigured}>
      {slug === 'system' && <EnvironmentChecks />}
      {slug === 'models' && (
        <table className="w-full text-sm">
          <caption className="sr-only">Configured models</caption>
          <thead>
            <tr className="border-b border-border text-left text-xs text-subtle-foreground">
              <th scope="col" className="py-2 pr-4 font-normal">Surface</th>
              <th scope="col" className="py-2 pr-4 font-normal">Model</th>
              <th scope="col" className="py-2 font-normal">Route</th>
            </tr>
          </thead>
          <tbody>
            <tr className="border-b border-border">
              <td className="py-2.5 pr-4 text-foreground">Conversation</td>
              <td className="py-2.5 pr-4 font-mono text-xs text-muted-foreground">{VAS_MODEL}</td>
              <td className="py-2.5 font-mono text-xs text-muted-foreground">Vercel AI Gateway</td>
            </tr>
          </tbody>
        </table>
      )}
    </SectionView>
  )
}
