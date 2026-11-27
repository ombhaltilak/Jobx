import { tool } from "@opencode-ai/plugin"
import { inside, rootOf, runPy } from "../lib/py"

const S = tool.schema

export const sync = tool({
  description:
    "Download the user's GitHub repos and READMEs (public; private too if GITHUB_TOKEN is in .env) into github/projects.json. " +
    "Free. Run it when github_rank says it was never synced or the sync is over 7 days old. The user approves first.",
  args: {},
  async execute(_a, ctx) {
    await ctx.ask({ permission: "github_sync", patterns: ["github.com"], always: ["*"], metadata: {} })
    return runPy(rootOf(ctx), "github_projects.py", ["sync"], undefined, 120_000)
  },
})

export const rank = tool({
  description:
    "Rank the user's projects (GitHub repos + the projects and jobs in resume/master.md) by fit with a JD. " +
    "Returns fit 0-100, where each project is (in the resume, or GitHub only), the skills it shares with the JD, " +
    "copies of resume projects and portfolio repos that were left out. Local, no network.",
  args: {
    jd_file: S.string().optional().describe("JD file inside the project, e.g. applications/<dir>/jd.md"),
    jd_text: S.string().optional().describe("Or the JD text itself"),
    top: S.number().default(8),
  },
  async execute(a, ctx) {
    const root = rootOf(ctx)
    if (a.jd_file) {
      inside(root, a.jd_file)
      return runPy(root, "github_projects.py", ["rank", "--jd", a.jd_file, "--top", String(a.top ?? 8)])
    }
    if (!a.jd_text) throw new Error("Give jd_file or jd_text")
    return runPy(root, "github_projects.py", ["rank", "--jd", "-", "--top", String(a.top ?? 8)], a.jd_text)
  },
})

export const project = tool({
  description:
    "Facts about one GitHub repo (description, language, stars, dates, cleaned README) from github/projects.json. " +
    "Use these facts, and only these, when writing about a project that is not in the resume.",
  args: { name: S.string().describe("Repo name, e.g. my-project") },
  async execute(a, ctx) {
    return runPy(rootOf(ctx), "github_projects.py", ["show", a.name])
  },
})
