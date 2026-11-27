import { tool } from "@opencode-ai/plugin"
import fs from "node:fs"
import { inside, rootOf, runPy } from "../lib/py"

export default tool({
  description:
    "Build a resume as Word (.docx) and/or PDF from a resume Markdown file (format: resume/README.md). " +
    "Templates: classic, modern. Output goes to out_dir. Reports the PDF page count.",
  args: {
    source: tool.schema.string().describe("Resume Markdown file, e.g. positions/Data Analyst/resume.md"),
    out_dir: tool.schema.string().describe("Folder for the output files"),
    formats: tool.schema.array(tool.schema.enum(["pdf", "docx"])).min(1),
    template: tool.schema.enum(["classic", "modern"]).default("classic"),
    file_name: tool.schema.string().optional().describe("Without extension. Default: Firstname_Lastname_Resume"),
  },
  async execute(a, ctx) {
    const root = rootOf(ctx)
    if (!fs.existsSync(inside(root, a.source))) throw new Error(`Not found: ${a.source}`)
    inside(root, a.out_dir)
    await ctx.ask({ permission: "resume_build", patterns: [a.out_dir], always: [a.out_dir], metadata: a })
    const args = [a.source, "--out", a.out_dir, "--formats", a.formats.join(","), "--template", a.template ?? "classic"]
    if (a.file_name) args.push("--name", a.file_name)
    return runPy(root, "resume_build.py", args)
  },
})
