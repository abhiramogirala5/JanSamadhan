'use strict';

// Compare complete administrative names and tolerate common spelling differences.
function normalize(value) {
  return String(value || '').toLowerCase()
    .replace(/\b(district|mandal|taluka|tehsil|zone|division)\b/g, '')
    .replace(/[^\p{L}\p{M}\p{N}]/gu, '')
    .replace('rangareddy', 'rangareddi')
    .replace('medchalmalkajgiri', 'medchal')
    .replace('bangalore', 'bengaluru');
}

function findArea(rows, names) {
  for (const name of names.filter(Boolean)) {
    const key = normalize(name);
    if (!key) continue;
    const matches = rows.filter(row => normalize(row.name) === key);
    if (matches.length === 1) return matches[0];
  }
}

function matchHierarchy(addr, districts, talukas, mandals) {
  const district = findArea(districts, [addr.state_district, addr.district, addr.county, addr.city]);
  const local = [addr.suburb, addr.neighbourhood, addr.quarter, addr.village, addr.town, addr.hamlet, addr.city_district];
  const candidates = talukas.filter(t => !district || t.district_id === district.id);
  const taluka = findArea(candidates, [addr.subdistrict, addr.county, ...local]);
  const ids = new Set(taluka ? [taluka.id] : candidates.map(t => t.id));
  const mandal = findArea(mandals.filter(m => ids.has(m.taluka_id)), local);
  const parent = taluka || candidates.find(t => t.id === mandal?.taluka_id);
  return {
    district_id: district?.id || parent?.district_id || '',
    taluka_id: parent?.id || '',
    mandal_id: mandal?.id || ''
  };
}

module.exports = { matchHierarchy, findArea };
