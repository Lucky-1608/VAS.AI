import { AppShell } from '@/components/vas/app-sidebar'

export default function ShellLayout({ children }: { children: React.ReactNode }) {
  return <AppShell>{children}</AppShell>
}
