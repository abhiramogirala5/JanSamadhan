'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const sharp = require('sharp');

// These tests never use credentials, send notifications or touch a real database.
process.env.TEXT_INTELLIGENCE_URL = '';
process.env.ENABLE_GEMINI_LAYER = 'false';
process.env.USE_ENHANCED_CLASSIFICATION = 'false';
process.env.ENABLE_IMAGE_LAYER = 'true';
const supabase = {};
const clip = {};
for (const [path, exports] of Object.entries({
  'config/supabase': { supabase },
  'services/clipImageService': clip,
  'services/notificationService': {},
  'services/whatsappService': {}
})) require.cache[require.resolve('../src/' + path)] = { loaded: true, exports };

const controller = require('../src/controllers/complaintsController');
const nlp = require('../src/services/nlpService');
const photos = require('../src/services/complaintPhotos');
const { matchHierarchy } = require('../src/services/locationMatch');

function response() {
  return { code: 200, status(code) { this.code = code; return this; }, json(value) { this.body = value; return this; } };
}

test('water and power route by issue across the supported languages', () => {
  for (const text of ['വെള്ളം വരുന്നില്ല', 'ہمارے گھر پانی نہیں آ رہا', 'No water supply', 'हमारी गली में पानी नहीं आता', 'மூன்று நாட்களாக குடிநீர் வரவில்லை',
    'ಮೂರು ದಿನಗಳಿಂದ ನೀರು ಇಲ್ಲ', 'અમારા વિસ્તારમાં પાણી નથી']) {
    assert.equal(nlp.classify(text).deptCode, 'HMWSSB', text);
  }
  for (const text of ['വൈദ്യുതി ഇല്ല', 'بجلی نہیں آ رہی', 'మా ప్రాంతంలో విద్యుత్ సరఫరా లేదు', 'আমাদের এলাকায় বিদ্যুৎ নেই',
    'दोन दिवस वीज नाही', 'ਬਿਜਲੀ ਨਹੀਂ ਆ ਰਹੀ']) {
    assert.equal(nlp.classify(text).deptCode, 'TSSPDCL', text);
  }
});

test('an unknown issue prompts for a category and cannot be silently submitted to GHMC', async () => {
  const text = 'దయచేసి సహాయం చేయండి';
  const preview = await controller.previewClassification({ body: { text } }, response());
  assert.equal(preview.body.manual_selection, true);
  assert.equal(preview.body.departmentCode, null);
  const manual = await controller.previewClassification({ body: { text, manual_category: 'electricity' } }, response());
  assert.equal(manual.body.departmentCode, 'TSSPDCL');
  const filing = await controller.fileComplaint({ body: { description: text } }, response());
  assert.equal(filing.code, 422);
});

test('an ambiguous local name cannot select an arbitrary district', () => {
  const areas = [
    [{ id: 1, name: 'Ranga Reddy' }, { id: 2, name: 'Hyderabad' }],
    [{ id: 3, district_id: 1, name: 'East' }, { id: 4, district_id: 2, name: 'West' }],
    [{ id: 5, taluka_id: 3, name: 'Park' }, { id: 6, taluka_id: 4, name: 'Park' }]
  ];
  assert.deepEqual(matchHierarchy({ suburb: 'Park' }, ...areas), { district_id: '', taluka_id: '', mandal_id: '' });
  assert.deepEqual(matchHierarchy({ district: 'Rangareddi District', suburb: 'Park' }, ...areas),
    { district_id: 1, taluka_id: 3, mandal_id: 5 });
  assert.deepEqual(matchHierarchy({ city: 'Hyderabad' }, ...areas), { district_id: 2, taluka_id: '', mandal_id: '' });
});

const png = background => sharp({ create: { width: 40, height: 32, channels: 3, background } }).png().toBuffer();
test('decode actual photo bytes, reject corrupt, mislabelled, excessive or oversized uploads', async () => {
  const image = await png('red');
  assert.ok(await photos.decode(image, 'image/png'));
  assert.equal(await photos.decode(image, 'image/jpeg'), null);
  assert.equal(await photos.decode(image.subarray(0, 40), 'image/png'), null);
  assert.equal(await photos.decode(Buffer.alloc(photos.maxBytes + 1), 'image/webp'), null);
  assert.equal(await photos.decodeAll(Array(6).fill('data:image/png;base64,' + image.toString('base64'))), null);
});

test('submission checks the second attachment and blocks a mismatch before insert', async () => {
  const images = await Promise.all(['red', 'blue'].map(async color => 'data:image/png;base64,' + (await png(color)).toString('base64')));
  const second = await photos.decode(images[1]);
  clip.imageTextRelevance = async image => image.equals(second.preview)
    ? { topCategory: 'unrelated', topScore: 0.97, scores: { water_supply: 0.01 } } : null;
  supabase.from = () => ({
    select() { return this; }, eq() { return this; },
    maybeSingle: () => ({ data: { id: 1 } }), limit: () => ({ data: [] })
  });
  const body = { description: 'No water supply for three days', images };
  const res = await controller.fileComplaint({ body }, response());
  assert.equal(res.code, 422);
  assert.match(res.body.error, /Photo 2/);
  clip.imageTextRelevance = async () => null;
  const unavailable = await photos.analyze(second, 'electricity', 'Power outage');
  assert.equal(unavailable.consolidated.status, 'ATTACHED');
});

test('ticket lookup uses the deployed columns and distinguishes missing, private, out-of-scope and unavailable', async () => {
  const params = { id: 'CMP-example' };
  let result;
  supabase.from = () => ({
    select(fields) { assert.doesNotMatch(fields, /contact_email/); return this; },
    eq(key, value) { assert.equal(key, 'ticket_number'); assert.equal(value, params.id); return this; },
    maybeSingle: () => result
  });
  const lookup = async user => (await controller.getComplaintById({ params, user }, response())).code;
  result = { error: { code: '42703' } };
  assert.equal(await lookup(), 503);
  result = { data: null };
  assert.equal(await lookup(), 404);
  result = { data: { citizen_id: 'owner', is_public: false, department_id: 1, state_id: 1 } };
  assert.equal(await lookup({ id: 'other', role: 'citizen' }), 403);
  assert.equal(await lookup({ role: 'officer', department_id: 2, state_id: 1 }), 403);
  assert.equal(await lookup({ role: 'officer', department_id: 1, state_id: 2 }), 403);
});

test('load departments for a whole user page without a users-to-departments join', async () => {
  const withDepartments = require('../src/services/userDepartments');
  let requests = 0;
  supabase.from = table => {
    assert.equal(table, 'departments');
    return {
      select() { return this; },
      in(key, ids) {
        requests++;
        assert.equal(key, 'id');
        assert.deepEqual(ids, [1, 2]);
        return { data: [{ id: 1, name: 'Water' }] };
      }
    };
  };
  const users = await withDepartments([{ department_id: 1 }, {}, { department_id: 2 }, { department_id: 1 }]);
  assert.equal(requests, 1);
  assert.deepEqual(users.map(u => u.departments?.name), ['Water', undefined, undefined, 'Water']);
});

test('read legacy proof, comments and timeline without exposing an anonymous reporter', async () => {
  const data = {
    complaints: { id: 'c', is_public: true, is_anonymous: true, citizen_id: 'owner',
      users: { full_name: 'Private' }, images: ['original', { kind: 'resolution', photos: ['proof'], notes: 'Fixed' }] },
    complaint_timeline: [{ actor_id: 'owner', users: { full_name: 'Private' } }],
    comments: [{ text: 'Reply', users: { role: 'officer' } }]
  };
  supabase.from = table => ({
    select() { return this; }, eq() { return this; }, update() { return this; },
    maybeSingle: () => ({ data: data[table] }), order: () => ({ data: data[table] }), limit: () => ({ data: [] })
  });
  const res = await controller.getComplaintById({ params: { id: 'c' } }, response());
  assert.equal(res.code, 200);
  const { complaint, timeline, comments } = res.body;
  assert.deepEqual(complaint.images, ['original']);
  assert.deepEqual(complaint.proof_images, ['proof']);
  assert.equal(complaint.resolution_notes, 'Fixed');
  assert.equal(complaint.citizen_id, null);
  assert.equal(complaint.users, null);
  assert.equal(timeline[0].users, null);
  assert.equal(comments[0].content, 'Reply');
  assert.equal(comments[0].is_official, true);
});

test('English-only model stays out of Indic routing even when configured at startup', async () => {
  const id = require.resolve('../src/services/huggingfaceService');
  let calls = 0;
  require.cache[id] = { loaded: true, exports: {
    isAvailable: true,
    classifyComplaint: async () => { calls++; return null; }
  } };
  const enhanced = require('../src/services/enhancedClassificationOrchestrator');
  const result = await enhanced.classifyComplaint({ description: 'మా ప్రాంతంలో విద్యుత్ సరఫరా లేదు' });
  assert.equal(calls, 0);
  assert.equal(result.department_code, 'TSSPDCL');
  await enhanced.classifyComplaint({ description: 'Water supply interrupted' });
  assert.equal(calls, 1);
});

test('manual assignment rejects officers unable to open the notification in their state', async () => {
  supabase.from = table => ({
    select() { return this; }, eq() { return this; },
    maybeSingle: () => ({ data: table === 'complaints'
      ? { id: 'c', state_id: 'one', department_id: 'd' }
      : { id: 'o', state_id: 'two' } })
  });
  const res = await controller.assignComplaint({ params: { id: 'c' }, body: { officer_id: 'o' } }, response());
  assert.equal(res.code, 400);
});
