import { tool } from "@opencode-ai/plugin"
import { rootOf, runPy } from "../lib/py"

export default tool({
  description:
    "Record what the user changed in a draft so future emails improve. Call after every 'Change something' request. " +
    "'lesson' must be a short general rule that will apply to future emails (e.g. 'Do not use the word passionate', " +
    "'Mention notice period in the last paragraph'), not a one-off fact about this job. Leave lesson empty if the change was job-specific.",
  args: {
    instruction: tool.schema.string().describe("What the user asked to change, in their words"),
    before: tool.schema.string().optional().describe("The part of the draft before the change"),
    after: tool.schema.string().optional().describe("The part after the change"),
    lesson: tool.schema.string().optional().describe("General rule for future emails, or empty"),
    style: tool.schema.string().optional(),
    company: tool.schema.string().optional(),
    position: tool.schema.string().optional(),
  },
  async execute(a, ctx) {
    await ctx.ask({ permission: "learn", patterns: ["lessons"], always: ["lessons"], metadata: { lesson: a.lesson } })
    return runPy(rootOf(ctx), "jobx.py", ["learn"], JSON.stringify(a))
  },
})
