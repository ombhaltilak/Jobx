# Resume section

`master.md` is your full resume: everything you have done. Fill it once.
For each position, the resume agent makes a shorter, focused copy in `positions/<Position>/resume.md`
and builds Word + PDF from it. Your master file is never changed unless you ask.

In OpenCode: press Tab to switch to the **resume** agent, or type `/resume`.
By hand:

    python3 scripts/resume_build.py resume/master.md --out resume --formats docx,pdf --template modern

## Format rules

    # Full Name                         <- first line, your name
    Data Analyst                        <- optional title line
    +91 98xxxxxx | you@mail.com | Pune | linkedin.com/in/you | github.com/you

    ## Section name                     <- any section: Summary, Skills, Experience, Projects, Education...
    A plain line becomes a paragraph.
    - A dash line becomes a bullet. Use **bold** for emphasis.

    ### Title | Organisation | Jan 2023 - Present | Location     <- an entry; the part with a year goes right-aligned
    - bullet under the entry

Templates: `classic` (black, centred header) and `modern` (blue accent, left header).
Both are single column with real text, so ATS software can read them.
