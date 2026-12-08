import type { LucideIcon } from 'lucide-react'
import {
  Activity,
  BarChart3,
  Bot,
  Boxes,
  Brain,
  CalendarClock,
  Code2,
  Cpu,
  FileSearch,
  ListChecks,
  MessagesSquare,
  Mic,
  Plug,
  Settings,
  ShieldCheck,
  Workflow,
} from 'lucide-react'

export type SectionGroup = 'primary' | 'workspace' | 'management'

export interface Section {
  slug: string
  label: string
  group: SectionGroup
  icon: LucideIcon
  summary: string
  capabilities: string[]
}

export const sections: Section[] = [
  {
    slug: 'conversations',
    label: 'Conversations',
    group: 'primary',
    icon: MessagesSquare,
    summary: 'Every conversation with VAS, searchable and resumable.',
    capabilities: ['Conversation history', 'Resume a thread', 'Export transcripts'],
  },
  {
    slug: 'tasks',
    label: 'Tasks',
    group: 'primary',
    icon: ListChecks,
    summary: 'Long-running goals VAS is planning, executing or verifying.',
    capabilities: ['Plans and steps', 'Execution timeline', 'Cancellation', 'Verification results'],
  },
  {
    slug: 'research',
    label: 'Research',
    group: 'workspace',
    icon: FileSearch,
    summary: 'Source-backed investigation with evidence and citations.',
    capabilities: ['Source collection', 'Evidence review', 'Cited reports'],
  },
  {
    slug: 'developer',
    label: 'Developer',
    group: 'workspace',
    icon: Code2,
    summary: 'Repository context, code changes and diffs VAS proposes.',
    capabilities: ['Repository browsing', 'Code diffs', 'Test results'],
  },
  {
    slug: 'automation',
    label: 'Automation',
    group: 'workspace',
    icon: Workflow,
    summary: 'Scheduled and event-driven workflows VAS runs on your behalf.',
    capabilities: ['Workflow definitions', 'Run history', 'Triggers'],
  },
  {
    slug: 'personal',
    label: 'Personal',
    group: 'workspace',
    icon: CalendarClock,
    summary: 'Calendar, reminders and personal assistance.',
    capabilities: ['Calendar', 'Reminders', 'Personal notes'],
  },
  {
    slug: 'analytics',
    label: 'Analytics',
    group: 'workspace',
    icon: BarChart3,
    summary: 'Queries and charts computed from your connected data.',
    capabilities: ['SQL queries', 'Computed charts', 'Data tables'],
  },
  {
    slug: 'agents',
    label: 'Agent Studio',
    group: 'management',
    icon: Bot,
    summary: 'Specialist agents VAS can coordinate, and their capabilities.',
    capabilities: ['Agent definitions', 'Tool permissions', 'Collaboration graph'],
  },
  {
    slug: 'integrations',
    label: 'Integrations',
    group: 'management',
    icon: Plug,
    summary: 'Connected services, permissions and connection health.',
    capabilities: ['Connected services', 'Permissions', 'Connection health'],
  },
  {
    slug: 'memory',
    label: 'Memory',
    group: 'management',
    icon: Brain,
    summary: 'What VAS remembers about you, with provenance and retention.',
    capabilities: ['Search memories', 'Edit or delete', 'Retention policy'],
  },
  {
    slug: 'approvals',
    label: 'Trust & Approvals',
    group: 'management',
    icon: ShieldCheck,
    summary: 'Sensitive actions waiting for your decision, and the audit trail.',
    capabilities: ['Pending approvals', 'Approve or reject', 'Audit log'],
  },
  {
    slug: 'multimodal',
    label: 'Multimodal',
    group: 'management',
    icon: Mic,
    summary: 'Voice, image and document input and output.',
    capabilities: ['Voice input', 'Document interpretation', 'Speech playback'],
  },
  {
    slug: 'system',
    label: 'System Monitor',
    group: 'management',
    icon: Activity,
    summary: 'Runtime health of this frontend and its connections.',
    capabilities: ['Frontend environment', 'Connection health'],
  },
  {
    slug: 'models',
    label: 'Models',
    group: 'management',
    icon: Cpu,
    summary: 'Models currently configured for VAS.',
    capabilities: ['Active model', 'Routing'],
  },
  {
    slug: 'settings',
    label: 'Settings',
    group: 'management',
    icon: Settings,
    summary: 'Preferences for this VAS workspace.',
    capabilities: ['Preferences'],
  },
]

export const workspaceIcon = Boxes

export function getSection(slug: string) {
  return sections.find((s) => s.slug === slug)
}
