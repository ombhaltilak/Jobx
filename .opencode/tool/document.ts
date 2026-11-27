import { tool } from "@opencode-ai/plugin"
import { inside, rootOf, runPy } from "../lib/py"

export default tool({
  description:
    "Make a PDF and/or Word file from a Markdown file, to attach to an application: prompt engineering examples, " +
    "answers to the JD's questions, a short case study. Supports headings, bullets, numbered lists, ``` code blocks and links. " +
    "Not for resumes (use the resume tool). The user approves first.",
  args: {
    source: tool.schema.string().describe("Markdown file inside the project, e.g. applications/<dir>/prompt_examples.md"),
    out_dir: tool.schema.string().describe("Output folder, usually the application folder"),
    formats: tool.schema.array(tool.schema.enum(["pdf", "docx"])).default(["pdf"]),
    file_name: tool.schema.string().optional().describe("Without extension, e.g. Firstname_Lastname_Prompt_Examples"),
  },
  async execute(a, ctx) {
    const root = rootOf(ctx)
    inside(root, a.source)
    inside(root, a.out_dir)
    await ctx.ask({ permission: "doc_build", patterns: [a.out_dir], always: ["*"], metadata: a })
    const args = [a.source, "--out", a.out_dir, "--formats", a.formats.join(",")]
    if (a.file_name) args.push("--name", a.file_name)
    return runPy(root, "doc_build.py", args)
  },
})
