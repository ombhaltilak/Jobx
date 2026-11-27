import { tool } from "@opencode-ai/plugin"
import fs from "node:fs"
import { inside } from "./py"

const S = tool.schema
const EMAIL = /^[^\s@,;]+@[^\s@,;]+\.[^\s@,;]+$/

/** The email fields shared by send_email, save_draft and schedule_email. */
export const emailArgs = {
  to: S.string().optional().describe("Recipient email (not needed for follow-ups)"),
  cc: S.string().optional(),
  subject: S.string(),
  body: S.string().describe("Plain text body, exactly as approved"),
  attachments: S.array(S.string()).optional().describe("Paths relative to the project root, e.g. the resume PDF"),
  company: S.string().optional(),
  position: S.string().optional(),
  folder: S.string().optional().describe("positions/<folder> used, e.g. 'AI Engineer'"),
  style: S.enum(["short", "descriptive", "customized"]).optional(),
  options: S.array(S.string()).optional().describe("Items the user ticked to include"),
  jd_url: S.string().optional(),
  application_dir: S.string().optional().describe("applications/<folder> for this job"),
  followup_of: S.number().optional().describe("Tracker id of the application this follows up"),
  retry_of: S.number().optional().describe("Tracker id of a failed application to resend"),
}

/** Same checks for every way of sending. Returns the attachment list. */
export function checkEmail(args: any, root: string): string[] {
  if (!args.followup_of) {
    if (!args.to || !EMAIL.test(args.to)) throw new Error(`Missing or invalid 'to' address: ${args.to}`)
    if (!args.retry_of && (!args.company || !args.position))
      throw new Error("company and position are required for a new application (the tracker needs them)")
  }
  if (args.cc && !EMAIL.test(args.cc)) throw new Error(`Invalid cc address: ${args.cc}`)
  const attachments: string[] = args.attachments ?? []
  for (const a of attachments) if (!fs.existsSync(inside(root, a))) throw new Error(`Attachment not found: ${a}`)
  return attachments
}

export const kindOf = (a: any) => (a.followup_of ? "follow-up" : a.retry_of ? "retry" : "application")
