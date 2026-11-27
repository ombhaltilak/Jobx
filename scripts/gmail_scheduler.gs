/**
 * Jobx Gmail scheduler: a free Google Apps Script that runs on Google's servers.
 * It sends Gmail drafts that Jobx labelled "Jobx-Scheduled/<date time>" once that time has come,
 * so scheduled emails go out even when your laptop is off.
 *
 * One-time setup (5 minutes, see README "Schedule with Gmail"):
 *   1. Open https://script.google.com and sign in with the same Gmail you use in Jobx.
 *   2. New project. Delete the sample code, paste this whole file, then save.
 *   3. Pick "setup" in the function menu at the top and press Run. Allow access when Google asks.
 * After that it checks every 5 minutes. To turn it off, run "stop".
 *
 * What it can do: read your Gmail labels and drafts, send a draft, remove the Jobx label.
 * It only touches drafts in threads labelled Jobx-Scheduled/..., nothing else.
 */
const PARENT = 'Jobx-Scheduled';

function setup() {
  if (!GmailApp.getUserLabelByName(PARENT)) GmailApp.createLabel(PARENT); // Jobx checks for this label
  stop();
  ScriptApp.newTrigger('sendDue').timeBased().everyMinutes(5).create();
  sendDue();
  console.log('Jobx scheduler is on. It checks every 5 minutes.');
}

function stop() {
  ScriptApp.getProjectTriggers()
    .filter((t) => t.getHandlerFunction() === 'sendDue')
    .forEach((t) => ScriptApp.deleteTrigger(t));
}

/** "2026-11-27 09.30 +0530" -> Date (exact moment, so time zones never matter) */
function parseWhen(s) {
  const m = s.match(/^(\d{4})-(\d{2})-(\d{2}) (\d{2})\.(\d{2}) ([+-])(\d{2})(\d{2})$/);
  if (!m) return null;
  return new Date(`${m[1]}-${m[2]}-${m[3]}T${m[4]}:${m[5]}:00${m[6]}${m[7]}:${m[8]}`);
}

function sendDue() {
  const now = new Date();
  const due = GmailApp.getUserLabels().filter((l) => {
    const name = l.getName();
    if (name.indexOf(PARENT + '/') !== 0) return false;
    const when = parseWhen(name.slice(PARENT.length + 1));
    return when && when <= now;
  });
  if (!due.length) return;
  const drafts = GmailApp.getDrafts();
  due.forEach((label) => {
    const threads = label.getThreads();
    const ids = threads.map((t) => t.getId());
    let ok = true;
    drafts
      .filter((d) => ids.indexOf(d.getMessage().getThread().getId()) >= 0)
      .forEach((d) => {
        try {
          d.send();
          console.log('Sent: ' + d.getMessage().getSubject());
        } catch (e) {
          ok = false; // keep the label: it tries again in 5 minutes
          console.error('Could not send "' + d.getMessage().getSubject() + '": ' + e);
        }
      });
    if (ok) {
      threads.forEach((t) => t.removeLabel(label));
      label.deleteLabel();
    }
  });
}
