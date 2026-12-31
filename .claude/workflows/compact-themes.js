export const meta = {
  name: 'compact-themes',
  description: 'Sorts a long conversation into themes, then compacts each theme with its own agent. Usage: /compact-themes [session id]',
  phases: [{ title: 'Sort' }, { title: 'Compact' }],
}

const session = String(args ?? 'latest').trim()
if (!/^[\w-]+$/.test(session)) {
  throw new Error('Pass a session id, or nothing for the latest session')
}

const script = 'python skills/compact-docs/scripts/transcript.py'
const plan = {
  type: 'object',
  required: ['session', 'themes'],
  properties: {
    session: { type: 'string' },
    themes: {
      type: 'array',
      items: {
        type: 'object',
        required: ['file', 'subject', 'turns'],
        properties: {
          file: { type: 'string', pattern: '^[a-z0-9-]+$' },
          subject: { type: 'string' },
          turns: { type: 'string', pattern: '^[0-9]+(-[0-9]+)?(,[0-9]+(-[0-9]+)?)*$' },
        },
      },
    },
  },
}

phase('Sort')
const sorted = await agent(
  `Run \`${script} outline --session ${session}\`. Follow steps 1 to 3 of the compact-docs skill: find the themes someone would look up later and the turns that belong to each. Reuse names of existing files in the themes folder. Give the session id the script printed, and each file name without extension. Write nothing.`,
  { label: 'themes', schema: plan },
)
if (sorted === null) {
  throw new Error('Sorting did not finish; nothing was written')
}

phase('Compact')
const written = await pipeline(sorted.themes, theme =>
  agent(
    `Compact one theme: ${theme.subject}. Read only its turns with \`${script} pick --session ${sorted.session} --turns ${theme.turns}\`. Follow steps 4 and 5 of the compact-docs skill for the file ${theme.file}.md in the themes folder. Touch no other file. Reply with one line on what you kept.`,
    { label: theme.file },
  ),
)

return {
  session: sorted.session,
  themes: sorted.themes.map((theme, index) => ({ ...theme, result: written[index] ?? 'not finished' })),
  next: 'Do step 6 of the compact-docs skill in the main session, where the human can answer.',
}
