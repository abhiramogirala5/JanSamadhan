import { tr, categoryLabel } from '../translate';

// Notifications are persisted as English sentences. Localize the known templates
// while retaining the original complaint title, ticket number and officer notes.
const statusMessages = [
  'has been assigned to a department and is under review.',
  'is now being actively worked on by our officers.',
  'has been rejected.',
  'has been escalated for priority attention.',
  'has been submitted and routed to the concerned department.',
  'has been resolved.',
  'has been directly assigned to you.'
];

export function notificationTitle(title) {
  const match = /^New (LOW|MEDIUM|HIGH|CRITICAL) Complaint$/.exec(title);
  return match ? tr('New Complaint') + ' · ' + categoryLabel(match[1].toLowerCase()) : tr(title);
}

export function notificationMessage(message) {
  if (!message) return '';
  const parts = /^(?:Your complaint )?(".*"(?: \(CMP-[^)]+\))?) (.*)$/s.exec(message);
  if (!parts) {
    const incoming = /^([a-z ]+): (".*")$/s.exec(message);
    return incoming ? categoryLabel(incoming[1]) + ': ' + incoming[2] : tr(message);
  }
  const [, subject, tail] = parts;
  const status = statusMessages.find(text => tail.startsWith(text));
  if (!status) return message;
  const notes = tail.slice(status.length).trim().replace(/^(Notes|Reason): /, (_, key) => tr(key) + ': ');
  return [subject, tr(status), notes].filter(Boolean).join(' ');
}

export function timelineText(event) {
  const notes = event.notes || '';
  if (event.action === 'created' && notes.startsWith('Auto-classified:')) {
    const parts = /^Auto-classified: (\w+)\. Routed to (.+?)\. SLA: (\d+)h/.exec(notes);
    if (!parts) return notes;
    return [
      categoryLabel(parts[1]), tr('Routed to') + ' ' + tr(parts[2]),
      tr('SLA:') + ' ' + parts[3] + ' ' + tr('hours'),
      notes.includes('[REQUIRES_REVIEW]') && tr('Requires review'),
      notes.includes('[PHOTO_REVIEW_REQUIRED]') && tr('Photo requires officer review'),
      notes.includes('[GPS_AUTO_LOCATED]') && tr('Location captured'),
      notes.includes('[GPS_LOOKUP_FAILED]') && tr('Location lookup failed')
    ].filter(Boolean).join(' · ');
  }
  if (event.action === 'status_changed' && notes === 'Status updated to ' + event.new_value) {
    return categoryLabel(event.new_value);
  }
  return event.action === 'assigned' ? tr(notes) : notes;
}
