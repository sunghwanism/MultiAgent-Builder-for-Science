export const meta = {
  name: 'review-hypothesis',
  description: 'Independent reviewers try to disprove one hypothesis, and each objection is checked. Usage: /review-hypothesis H001',
  phases: [{ title: 'Challenge' }, { title: 'Check objections' }],
}

const id = String(args ?? '').trim()
if (!/^H\d{3}$/.test(id)) {
  throw new Error('Pass one hypothesis id, for example /review-hypothesis H001')
}

const angles = [
  { name: 'confounders', question: 'Does anything besides the named variable differ from the baseline: training length, data order, config, code path?' },
  { name: 'leakage', question: 'Can information from validation or test reach training: shared samples or groups, preprocessing fitted on all data, checkpoint selection on test?' },
  { name: 'baseline', question: 'Is the baseline as well tuned and as long trained as the candidate, and measured the same way?' },
  { name: 'invariance', question: 'Does the output change when it should not: reordered batch, padding, future tokens behind a causal mask, another seed?' },
]
const objections = {
  type: 'object',
  required: ['objections'],
  properties: {
    objections: {
      type: 'array',
      items: {
        type: 'object',
        required: ['claim', 'evidence'],
        properties: { claim: { type: 'string' }, evidence: { type: 'string' } },
      },
    },
  },
}
const ruling = {
  type: 'object',
  required: ['holds', 'reason'],
  properties: { holds: { type: 'boolean' }, reason: { type: 'string' } },
}
const readOnly = 'Do not edit files, conclude the hypothesis or submit jobs.'

phase('Challenge')
const reviews = await pipeline(angles, angle =>
  agent(
    `Try to disprove hypothesis ${id}. Read its file in the hypotheses folder named in project.toml, its reports and the code it changed. ${angle.question} Report only objections you can support with a file, a line or a number. An empty list is a valid answer. ${readOnly}`,
    { label: angle.name, schema: objections },
  ),
)
const unfinished = angles.filter((_, index) => reviews[index] === null).map(angle => angle.name)
const raised = reviews.flatMap((review, index) =>
  (review?.objections ?? []).map(objection => ({ angle: angles[index].name, ...objection })),
)

phase('Check objections')
const rulings = await pipeline(raised, objection =>
  agent(
    `Someone objects to hypothesis ${id}: "${objection.claim}". Their evidence: "${objection.evidence}". Check it yourself against the files, running small commands if useful. Decide whether the objection holds and could change the verdict. ${readOnly}`,
    { label: objection.angle, schema: ruling },
  ),
)
const checked = raised.map((objection, index) => ({ ...objection, ruling: rulings[index] }))

return {
  hypothesis: id,
  standing: checked.filter(objection => objection.ruling?.holds),
  dismissed: checked.filter(objection => objection.ruling?.holds === false),
  unchecked: checked.filter(objection => !objection.ruling),
  unfinished,
}
