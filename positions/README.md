# Positions

Make one folder per position title, for example:

    positions/Frontend Developer/
    positions/Data Analyst/
    positions/Python Backend Developer/

Inside each folder put:

- `resume.pdf`  : the resume that gets attached (any name ending .pdf is fine)
- `resume.md` (optional) : the editable source. The resume agent builds `resume.pdf` and `resume.docx` from it (see `resume/README.md`).
- `notes.md` (recommended) : which jobs this folder fits and what to stress (skills, projects). Jobx uses it to pick
  the right folder for a job. **You don't have to write it:** run `/notes <Folder name>` in OpenCode and it is written
  from the resume in the folder (you see it and approve it first).

Copy `_TEMPLATE` to start a new one, or just make the folder and put your resume PDF in it. Folders starting with `_` are ignored.
