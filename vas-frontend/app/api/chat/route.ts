import {
  convertToModelMessages,
  createUIMessageStreamResponse,
  streamText,
  toUIMessageStream,
  type UIMessage,
} from 'ai'
import { VAS_MODEL } from '@/lib/vas/model'

export const maxDuration = 60

const system = `You are VAS, a precise intelligence assistant.
Answer directly and concisely. Use Markdown for structure only when it helps: short headings, lists, tables, fenced code with a language.
You currently have no tools, integrations, memory or specialist agents connected. Never claim to have searched the web, run code, executed actions, or consulted other agents. If a request needs one of those capabilities, say plainly that it is not connected yet and offer what you can do with reasoning alone.
Clearly separate facts you are confident in from uncertain information.`

export async function POST(req: Request) {
  const body: unknown = await req.json().catch(() => null)
  const messages =
    body && typeof body === 'object' && Array.isArray((body as { messages?: unknown }).messages)
      ? ((body as { messages: UIMessage[] }).messages)
      : null

  if (!messages || messages.length === 0 || messages.length > 200) {
    return Response.json({ error: 'Invalid request' }, { status: 400 })
  }

  const result = streamText({
    model: VAS_MODEL,
    system,
    messages: await convertToModelMessages(messages),
  })

  return createUIMessageStreamResponse({
    stream: toUIMessageStream({
      stream: result.stream,
      onError: (error) => {
        console.error('[vas] chat stream error:', error)
        const message = error instanceof Error ? error.message : ''
        if (/auth|credential|oidc|api key|unauthor/i.test(message)) {
          return 'The model gateway is not authenticated in this environment.'
        }
        return 'The model could not complete this response.'
      },
    }),
  })
}
