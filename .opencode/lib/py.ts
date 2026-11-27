import { spawn } from "node:child_process"
import path from "node:path"

/** Run a Python script from scripts/ and return stdout. Throws with stderr on failure. */
export function runPy(root: string, script: string, args: string[] = [], stdin?: string, timeoutMs = 180_000) {
  return new Promise<string>((resolve, reject) => {
    const p = spawn("python3", [path.join(root, "scripts", script), ...args], { cwd: root })
    let out = ""
    let err = ""
    const timer = setTimeout(() => {
      p.kill()
      reject(new Error(`${script} timed out`))
    }, timeoutMs)
    p.stdout.on("data", (d) => (out += d))
    p.stderr.on("data", (d) => (err += d))
    p.on("error", (e) => {
      clearTimeout(timer)
      reject(e)
    })
    p.on("close", (code) => {
      clearTimeout(timer)
      code === 0 ? resolve(out.trim()) : reject(new Error((err || out).trim() || `${script} exited ${code}`))
    })
    p.stdin.end(stdin ?? "")
  })
}

export function rootOf(ctx: { worktree?: string; directory: string }) {
  return ctx.worktree && ctx.worktree !== "/" ? ctx.worktree : ctx.directory
}

/** Make sure a path stays inside the project. Returns the absolute path. */
export function inside(root: string, p: string) {
  const abs = path.resolve(root, p)
  if (abs !== root && !abs.startsWith(root + path.sep)) throw new Error(`Path must be inside the project: ${p}`)
  return abs
}
